"""Compare the pipeline with the stored output of ophelia 0.1.0 (yadg + dgpost)."""

import json
import shutil
import warnings
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from ophelia import analyse
from ophelia.dicts import PREF_NAMES

EXAMPLE = Path(__file__).parent / "data" / "example1"

# Values ophelia 0.1.0 used
OLD_METADATA = {
    "pH": 3.8,
    "Reference electrode potential / V": 0.197,
    "Carbon oxidation state": 4,
    "Temperature / degC": 20.0,
    "Catholyte volume / mL": 100.0,
    "Inlet flow / mL/min": 22.5,
    "Inlet CO2 fraction": 1.0,
}

# Old column: (new column, factor)
COLUMNS = {
    "Ewe [V]": ("Voltage / V", 1),
    "I [mA]": ("Current / A", 1e3),
    "T [°C]": ("Temperature / degC", 1),
    "T_ambient [°C]": ("Ambient Temperature / degC", 1),
    "fout [smL/min]": ("Outlet Flow Rate / smL/min", 1),
    "nin [mol/s]|CO2": ("Inlet CO2 / mol/s", 1),
}
# Species that are not reduced from CO2, or contain nitrogen, have no Faradaic efficiency
NO_FE = {"Ammonia", "CO2", "H2O", "N2", "N2O", "O2"}
# New chemical names
for old, new in PREF_NAMES.items():
    if old not in NO_FE:
        COLUMNS[f"fe|{old}"] = (f"Faradaic Efficiency {new} / 1", 1)
    COLUMNS[f"nout [mol/s]|{old}"] = (f"Outlet Molar Flow {new} / mol/s", 1)
    COLUMNS[f"xout [%]|{old}"] = (f"Outlet Mole Fraction {new} / 1", 100)


def test_matches_old_pipeline(tmp_path: Path) -> None:
    """With the old metadata values, results should be the same.

    Excludes resistance and E vs RHE (0.1.0 has a bug)
    Excludes pressure (0.1.0 dropped milliseconds of start time)
    Excludes first/last GC rows (no data to interpolate)
    """
    folder = tmp_path / "example1"
    shutil.copytree(EXAMPLE / "input", folder, ignore=shutil.ignore_patterns("*metadata.xlsx", "CatINFO*"))
    sources = dict.fromkeys(OLD_METADATA, "ophelia 0.1.0")
    info = {"ophelia_version": "0.1.0", "meta": {"name": None, "values": OLD_METADATA, "sources": sources}}
    (folder / "ophelia_metadata.json").write_text(json.dumps(info), encoding="utf-8")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        gc = analyse(folder)[0].gc
    expected = pl.read_csv(EXAMPLE / "expected" / "GCdata.csv", infer_schema_length=None)

    np.testing.assert_allclose(gc["Unix Time / s"], expected["uts"], rtol=0, atol=1e-6)
    for old, (new, factor) in COLUMNS.items():
        if old not in expected.columns:
            continue
        actual = gc[new].to_numpy()[1:-1] * factor
        desired = expected[old].cast(pl.Float64, strict=False).to_numpy()[1:-1]
        np.testing.assert_allclose(actual, desired, rtol=1e-6, atol=1e-15, equal_nan=True, err_msg=old)


def test_broken_pressure_is_left_out(tmp_path: Path) -> None:
    """Broken pressure data warns, pipeline continues without pressure data."""
    folder = tmp_path / "example1"
    shutil.copytree(EXAMPLE / "input", folder, ignore=shutil.ignore_patterns("*-pressurelog.txt"))

    with pytest.warns(UserWarning, match="PRESSURE DATA LEFT OUT"):
        data = analyse(folder)[0]

    assert data.pressure is None
    assert "Gas Pressure / mbar" not in data.gc.columns
    assert not any("pressure" in p for p in data.inputs)
