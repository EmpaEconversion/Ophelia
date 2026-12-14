"""Tests for the metadata reader."""

import json
import warnings
from pathlib import Path

import openpyxl
import pytest

from ophelia.readers import metadata

EXAMPLE = Path(__file__).parent / "data" / "example1" / "input"


def test_old_excel() -> None:
    """Every value is read from the old metadata sheet."""
    result = metadata.read(EXAMPLE / "20250617_AvCarb1-CuNP-2minGC-I-01-metadata.xlsx")

    assert result.values == {
        "Name": "20250617_AvCarb1-CuNP-2minGC-I-01",
        "Feed": "CO2",
        "pH": 3.8,
        "Reference electrode potential / V": 0.199,
        "Temperature / degC": 25,
        "Catholyte volume / mL": 100,
        "Inlet flow / mL/min": 20,
        "Inlet feed fraction": 1.0,
    }


def test_battinfo_excel_with_missing_value_uses_default() -> None:
    """The template has no reference potential, so it falls back to the default with a warning."""
    with pytest.warns(UserWarning, match="Reference electrode potential"):
        result = metadata.read(EXAMPLE / "CatINFO_electrolysis_v0.2.1.xlsx")

    assert result.sources["Reference electrode potential / V"] == "default"
    assert result.values == {
        "Name": "20250617_AvCarb1-CuNP-2minGC-I-01",
        "Feed": "CO2",
        "pH": 4.5,
        "Reference electrode potential / V": 0.197,
        "Temperature / degC": 25,
        "Catholyte volume / mL": 100,
        "Inlet flow / mL/min": 20,
        "Inlet feed fraction": 1.0,
    }


@pytest.mark.parametrize("ph", ["nan", float("nan"), "neutral"])
def test_non_numeric_values(tmp_path: Path, ph: object) -> None:
    """A file with bad numeric values falls back to the default with a warning."""
    file = tmp_path / "ophelia_metadata.json"
    meta = {"name": None, "values": {"pH": ph}, "sources": {"pH": "old metadata xlsx"}}
    file.write_text(json.dumps({"ophelia_version": "0.2.0", "meta": meta}))

    with pytest.warns(UserWarning, match="pH: 7.0 .* is not a number"):
        result = metadata.read(file)

    assert result.values["pH"] == 7.0
    assert result.sources["pH"] == "default"


def _old_excel(path: Path, reaction: str, gas: str) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Metadata"
    ws.append(["OpenBis code", "Metadata", "Value"])
    ws.append([None, "Cathode reaction", reaction])
    ws.append([None, "Cathode gas mixture and concentration [chemical formula, mol fraction]", gas])
    wb.save(path)
    return path


def test_old_excel_feed_and_fraction(tmp_path: Path) -> None:
    """The feed comes from the reaction and its fraction from the gas mixture."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = metadata.read(
            _old_excel(tmp_path / "metadata.xlsx", "Carbon monoxide reduction", "[CO, 0.5], [Ar, 0.5]")
        )

    assert result.values["Feed"] == "CO"
    assert result.values["Inlet feed fraction"] == 0.5


def test_old_excel_gas_contradicts_reaction(tmp_path: Path) -> None:
    """Reaction takes priority over gas mixture and warns on conflict."""
    file = _old_excel(tmp_path / "metadata.xlsx", "Carbon monoxide reduction", "[CO2, 1]")

    with pytest.warns(UserWarning, match="Cathode reaction is Carbon monoxide reduction but the gas mixture is"):
        result = metadata.read(file)

    assert result.values["Feed"] == "CO"
    assert result.sources["Inlet feed fraction"] == "default"


def test_old_excel_mixed_feed_raises(tmp_path: Path) -> None:
    """You cannot have more than one feed gas (FE would be undefined)."""
    file = _old_excel(tmp_path / "metadata.xlsx", "Carbon dioxide reduction", "[CO2, 0.5], [CO, 0.5]")

    with pytest.raises(ValueError, match="Mixed feed"):
        metadata.read(file)


def _catinfo(path: Path, gases: dict[str, float]) -> Path:
    constituents = [
        {
            "@type": ["Gas", gas],
            "hasMeasuredProperty": {
                "@type": "VolumeFraction",
                "hasNumericalPart": {"hasNumberValue": percent},
                "hasMeasurementUnit": "unit:PERCENT",
            },
        }
        for gas, percent in gases.items()
    ]
    doc = {"@type": "NegativeElectrodeGasCompartment", "hasActiveMaterial": {"hasConstituent": constituents}}
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def test_catinfo_co_feed(tmp_path: Path) -> None:
    """A CarbonMonoxide gas in CatInfo sets the feed and its volume fraction."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = metadata.read(_catinfo(tmp_path / "CatINFO.json", {"CarbonMonoxide": 40}))

    assert result.values["Feed"] == "CO"
    assert result.values["Inlet feed fraction"] == 0.4


def test_catinfo_mixed_feed_raises(tmp_path: Path) -> None:
    """Faradaic efficiencies can't be split between two carbon feeds."""
    with pytest.raises(ValueError, match="Mixed feed of CO2 and CO"):
        metadata.read(_catinfo(tmp_path / "CatINFO.json", {"CarbonDioxide": 50, "CarbonMonoxide": 50}))


def test_no_metadata_defaults_to_co2() -> None:
    """Without metadata the feed is set to CO2 and warns."""
    with pytest.warns(UserWarning, match="Feed: CO2"):
        result = metadata.read(None)

    assert result.values["Feed"] == "CO2"
