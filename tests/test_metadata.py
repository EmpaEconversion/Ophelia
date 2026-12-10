"""Tests for the metadata reader."""

import json
from pathlib import Path

import pytest

from ophelia.readers import metadata

EXAMPLE = Path(__file__).parent / "data" / "example1" / "input"


def test_old_excel() -> None:
    """Every value is read from the old metadata sheet."""
    assert metadata.read(EXAMPLE / "20250617_AvCarb1-CuNP-2minGC-I-01-metadata.xlsx").values == {
        "pH": 3.8,
        "Reference electrode potential / V": 0.199,
        "Carbon oxidation state": 4,
        "Temperature / degC": 25,
        "Catholyte volume / mL": 100,
        "Inlet flow / mL/min": 20,
        "Inlet CO2 fraction": 1.0,
    }


def test_battinfo_excel_with_missing_value_uses_default() -> None:
    """The template has no reference potential, so it falls back to the default with a warning."""
    with pytest.warns(UserWarning, match="Reference electrode potential"):
        result = metadata.read(EXAMPLE / "CatINFO_electrolysis_v0.2.1.xlsx")

    assert result.sources["Reference electrode potential / V"] == "default"
    assert result.values == {
        "pH": 4.5,
        "Reference electrode potential / V": 0.197,
        "Carbon oxidation state": 4,
        "Temperature / degC": 25,
        "Catholyte volume / mL": 100,
        "Inlet flow / mL/min": 20,
        "Inlet CO2 fraction": 1.0,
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
