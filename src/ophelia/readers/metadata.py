"""Reads the experiment metadata the analysis needs into a dictionary."""

import json
import math
import re
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple, TypedDict, cast

import openpyxl
from battinfoconverter_backend import convert_excel_to_jsonld

from ophelia.dicts import FEEDS
from ophelia.errors import OpheliaWarning

# openpyxl warns that it ignores drop-down lists in the metadata xlsx
warnings.filterwarnings("ignore", message="Data Validation extension", module="openpyxl")

MetadataValues = TypedDict(
    "MetadataValues",
    {
        "Name": str | None,
        "Feed": str,
        "pH": float,
        "Reference electrode potential / V": float,
        "Temperature / degC": float,
        "Catholyte volume / mL": float,
        "Inlet flow / mL/min": float,
        "Inlet feed fraction": float,
    },
)

DEFAULTS: MetadataValues = {
    "Name": None,
    "Feed": "CO2",
    "pH": 7.0,
    "Reference electrode potential / V": 0.197,
    "Temperature / degC": 20.0,
    "Catholyte volume / mL": 100.0,
    "Inlet flow / mL/min": 22.5,
    "Inlet feed fraction": 1.0,
}

# Feed -> CatINFO gas class
FEED_CLASSES = {"CO2": "CarbonDioxide", "CO": "CarbonMonoxide"}

# Old metadata 'Cathode reaction' -> feed
REACTIONS = {"Carbon dioxide reduction": "CO2", "Carbon monoxide reduction": "CO"}


class Metadata(NamedTuple):
    """Wrapper for metadata."""

    values: MetadataValues
    sources: dict[str, str]
    jsonld: dict | None


def read(file: Path | None) -> Metadata:
    """Read a CatINFO xlsx or JSON-LD, an old-style metadata xlsx, or a saved ophelia_metadata.json.

    Missing values use defaults.
    """
    if file is None:
        jsonld = None
        found = {}
        source = "default"
    elif file.suffix == ".json":
        doc = json.loads(file.read_text(encoding="utf-8"))
        if "ophelia_version" in doc:
            jsonld = None
            found = _from_ophelia(doc)
            source = "ophelia metadata"
        else:
            jsonld = doc
            found = _from_jsonld(jsonld)
            source = "CatINFO"
    elif (rows := _old_excel_rows(file)) is not None:
        jsonld = None
        found = _from_old_excel(rows)
        source = "old metadata xlsx"
    else:
        jsonld = convert_excel_to_jsonld(file)
        found = _from_jsonld(jsonld)
        source = "CatINFO"

    values: dict[str, object] = {}
    sources: dict[str, str] = {}
    for key, default in DEFAULTS.items():
        raw = found.get(key)
        parse, expected = PARSERS.get(key, (_number, "a number"))
        value = parse(raw)
        if value is None:
            values[key], sources[key] = default, "default"
            if default is not None:
                reason = "not found in metadata" if raw is None else f"{raw!r} in metadata is not {expected}"
                warnings.warn(
                    f"{key}: {default} ({reason}, using default value)", category=OpheliaWarning, stacklevel=2
                )
        else:
            values[key], sources[key] = value, source
            print(f"{key}: {value} (from {source})")
    return Metadata(values=cast("MetadataValues", values), sources=sources, jsonld=jsonld)


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _feed(value: object) -> str | None:
    return value if isinstance(value, str) and value in FEEDS else None


def _number(value: object) -> float | None:
    """Value as a number, None if missing, NaN or not numeric."""
    if isinstance(value, bool) or value is None:
        return None
    if not isinstance(value, int | float):
        try:
            value = float(str(value))
        except ValueError:
            return None
    return None if math.isnan(value) else value


# Key -> (parser returning None if invalid, what a valid value is); other keys are numbers
PARSERS: dict[str, tuple[Callable[[object], object], str]] = {
    "Name": (_text, "text"),
    "Feed": (_feed, f"one of {', '.join(FEEDS)}"),
}


def _from_ophelia(doc: dict) -> dict[str, str | float | None]:
    """Values from a saved ophelia_metadata.json, leaving out those that were defaults."""
    meta = doc["meta"]
    return {key: value for key, value in meta["values"].items() if meta["sources"].get(key) != "default"}


def _from_jsonld(doc: dict) -> dict[str, str | float | None]:
    catholyte = _find(doc, "Catholyte")
    gas_compartment = _find(doc, "NegativeElectrodeGasCompartment")
    gas = gas_compartment.get("hasActiveMaterial", {}) if gas_compartment else {}
    feeds = {
        feed: constituent
        for feed, class_ in FEED_CLASSES.items()
        for constituent in _as_list(gas.get("hasConstituent"))
        if class_ in _as_list(constituent.get("@type"))
    }
    if len(feeds) > 1:
        msg = f"Mixed feed of {' and '.join(feeds)}: Faradaic efficiencies need a single CO2 or CO feed"
        raise ValueError(msg)
    feed = next(iter(feeds), None)
    percent = _property(feeds[feed], "VolumeFraction", "unit:PERCENT") if feed else None
    cell = _find(doc, "ElectrolyticCell")
    name = cell.get("schema:name") if cell else None
    return {
        "Name": name,
        "pH": _property(catholyte, "PH", "UnitOne"),
        "Feed": feed,
        "Temperature / degC": _property(catholyte, "CelsiusTemperature", "DegreeCelsius"),
        "Catholyte volume / mL": _property(catholyte, "Volume", "unit:MilliL"),
        "Inlet flow / mL/min": _property(gas, "VolumeFlowRate", "unit:MilliL-PER-MIN"),
        "Inlet feed fraction": percent / 100 if percent is not None else None,
    }


def _as_list(value: object) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _find(node: object, type_: str) -> dict | None:
    """Depth-first search for the first object whose @type includes type_."""
    if isinstance(node, dict):
        if type_ in _as_list(node.get("@type")):
            return node
        children = node.values()
    elif isinstance(node, list):
        children = node
    else:
        return None
    return next((found for child in children if (found := _find(child, type_)) is not None), None)


def _property(node: dict | None, type_: str, unit: str) -> float | None:
    """Return the value of node's measured property of type_, raising if its unit is not unit."""
    if node is None:
        return None
    for prop in _as_list(node.get("hasMeasuredProperty")):
        if type_ in _as_list(prop.get("@type")):
            if prop.get("hasMeasurementUnit") != unit:
                msg = f"{type_} is in {prop.get('hasMeasurementUnit')}, expected {unit}"
                raise ValueError(msg)
            return prop["hasNumericalPart"]["hasNumberValue"]
    return None


def _old_excel_rows(file: Path) -> list[tuple] | None:
    """Rows of the 'Metadata' sheet if its header has an 'OpenBis code' column, else None."""
    wb = openpyxl.load_workbook(file, read_only=True)
    try:
        if "Metadata" not in wb.sheetnames:
            return None
        rows = list(wb["Metadata"].iter_rows(values_only=True))
    finally:
        wb.close()
    return rows if rows and "OpenBis code" in rows[0] else None


def _from_old_excel(rows: list[tuple]) -> dict[str, str | float | None]:
    header = rows[0]
    name_col, value_col = header.index("Metadata"), header.index("Value")
    values = {str(row[name_col]).strip(): row[value_col] for row in rows[1:] if row[name_col] is not None}

    reaction = values.get("Cathode reaction")
    gas = values.get("Cathode gas mixture and concentration [chemical formula, mol fraction]")
    fractions = {name: float(x) for name, x in re.findall(r"([A-Za-z]\w*)\s*,\s*([\d.]+)", str(gas))}
    gas_feeds = [f for f in FEEDS if fractions.get(f)]
    if len(gas_feeds) > 1:
        msg = f"Mixed feed {gas}: Faradaic efficiencies need a single CO2 or CO feed"
        raise ValueError(msg)
    feed = REACTIONS.get(str(reaction)) or next(iter(gas_feeds), None)
    if gas_feeds and gas_feeds != [feed]:
        warnings.warn(
            f"Cathode reaction is {reaction} but the gas mixture is {gas}, using {feed} as feed",
            category=OpheliaWarning,
            stacklevel=3,
        )
    return {
        "Name": values.get("Experiment name"),
        "pH": values.get("Cathode compartment electrolyte pH - SET"),
        "Reference electrode potential / V": values.get("Reference electrode voltage shift"),
        "Feed": feed,
        "Temperature / degC": values.get("Temperature SET"),
        "Catholyte volume / mL": values.get("Cathode compartment electrolyte volume"),
        "Inlet flow / mL/min": values.get("Cathode gas flow - SET"),
        "Inlet feed fraction": fractions.get(feed) if feed else None,
    }
