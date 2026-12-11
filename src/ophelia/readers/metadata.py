"""Reads the experiment metadata the analysis needs into a dictionary."""

import json
import math
import re
import warnings
from pathlib import Path
from typing import NamedTuple

import openpyxl
from battinfoconverter_backend import convert_excel_to_jsonld

# openpyxl warns that it ignores drop-down lists in the metadata xlsx
warnings.filterwarnings("ignore", message="Data Validation extension", module="openpyxl")

DEFAULTS = {
    "pH": 7.0,
    "Reference electrode potential / V": 0.197,
    "Carbon oxidation state": 4,
    "Temperature / degC": 20.0,
    "Catholyte volume / mL": 100.0,
    "Inlet flow / mL/min": 22.5,
    "Inlet CO2 fraction": 1.0,
}


class Metadata(NamedTuple):
    """Wrapper for metadata."""

    name: str | None
    values: dict[str, float]
    sources: dict[str, str]
    jsonld: dict | None


def read(file: Path | None) -> Metadata:
    """Read a CatINFO xlsx or JSON-LD, an old-style metadata xlsx, or a saved ophelia_metadata.json.

    Missing values use defaults.
    """
    if file is None:
        jsonld = None
        found = {}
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

    values: dict[str, float] = {}
    sources: dict[str, str] = {}
    for key, default in DEFAULTS.items():
        raw = found.get(key)
        value = _number(raw)
        if value is None:
            values[key] = default
            sources[key] = "default"
            reason = "not found in metadata" if raw is None else f"{raw!r} in metadata is not a number"
            warnings.warn(f"{key}: {default} ({reason}, using default value)", stacklevel=2)
        else:
            values[key] = value
            sources[key] = source
            print(f"{key}: {value} (from {source})")
    return Metadata(
        name=found.get("Name"),
        values=values,
        sources=sources,
        jsonld=jsonld,
    )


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


def _from_ophelia(doc: dict) -> dict[str, str | float | None]:
    """Values from a saved ophelia_metadata.json, leaving out those that were defaults."""
    meta = doc["meta"]
    found = {key: value for key, value in meta["values"].items() if meta["sources"].get(key) != "default"}
    return found | {"Name": meta["name"]}


def _from_jsonld(doc: dict) -> dict[str, str | float | None]:
    catholyte = _find(doc, "Catholyte")
    gas_compartment = _find(doc, "NegativeElectrodeGasCompartment")
    gas = gas_compartment.get("hasActiveMaterial", {}) if gas_compartment else {}
    co2 = next((c for c in _as_list(gas.get("hasConstituent")) if "CarbonDioxide" in _as_list(c.get("@type"))), None)
    co = next((c for c in _as_list(gas.get("hasConstituent")) if "CarbonMonoxide" in _as_list(c.get("@type"))), None)
    co2_percent = _property(co2, "VolumeFraction", "unit:PERCENT")
    cell = _find(doc, "ElectrolyticCell")
    name = cell.get("schema:name") if cell else None
    return {
        "Name": name,
        "pH": _property(catholyte, "PH", "UnitOne"),
        "Carbon oxidation state": 4 if co2 else 2 if co else None,
        "Temperature / degC": _property(catholyte, "CelsiusTemperature", "DegreeCelsius"),
        "Catholyte volume / mL": _property(catholyte, "Volume", "unit:MilliL"),
        "Inlet flow / mL/min": _property(gas, "VolumeFlowRate", "unit:MilliL-PER-MIN"),
        "Inlet CO2 fraction": co2_percent / 100 if co2_percent is not None else None,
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

    reaction = {"Carbon dioxide reduction": 4, "Carbon monoxide reduction": 2}
    gas = re.search(
        r"CO2\s*,\s*([\d.]+)", str(values.get("Cathode gas mixture and concentration [chemical formula, mol fraction]"))
    )
    return {
        "Name": values.get("Experiment name"),
        "pH": values.get("Cathode compartment electrolyte pH - SET"),
        "Reference electrode potential / V": values.get("Reference electrode voltage shift"),
        "Carbon oxidation state": reaction.get(values.get("Cathode reaction")),
        "Temperature / degC": values.get("Temperature SET"),
        "Catholyte volume / mL": values.get("Cathode compartment electrolyte volume"),
        "Inlet flow / mL/min": values.get("Cathode gas flow - SET"),
        "Inlet CO2 fraction": float(gas.group(1)) if gas else None,
    }
