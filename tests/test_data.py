"""Tests for saving and loading analysis results."""

import warnings
from dataclasses import fields, replace
from pathlib import Path

import openpyxl
import polars as pl
import pytest

from ophelia._files import zip_folder
from ophelia.analysis import analyse
from ophelia.data import CellData, load
from ophelia.readers import metadata

EXAMPLE = Path(__file__).parent / "data" / "example1" / "input"


def test_zip_round_trip(tmp_path: Path) -> None:
    """A zipped experiment saved as a zip loads back unchanged, with every input file recorded."""
    zip_input = zip_folder(EXAMPLE, tmp_path / "experiment.zip")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        data = analyse(zip_input, save="zip")[0]
    loaded = load(tmp_path / "experiment-output.zip")[0]

    assert len([f for f in data.inputs if f.endswith(".mpr")]) == 20
    assert {"collection-U2-flow.csv", "CatINFO_electrolysis_v0.2.1.xlsx"} <= set(data.inputs)
    assert "20250617_AvCarb1-CuNP-2minGC-I-01-pressurelog.txt" in data.inputs
    for field in fields(CellData):
        original, result = getattr(data, field.name), getattr(loaded, field.name)
        if isinstance(original, pl.DataFrame):
            assert original.equals(result), field.name
        else:
            assert original == result, field.name


def test_summary_sheets(tmp_path: Path) -> None:
    """The summary xlsx has a sheet for each table and leaves out LC and EIS if they weren't measured."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        data = analyse(EXAMPLE)[0]
    replace(data, lc=data.gc).save(tmp_path / "all")
    replace(data, resistance=None).save(tmp_path / "gc")

    wb = openpyxl.load_workbook(tmp_path / "all" / "summary.xlsx")
    assert wb.sheetnames == ["GC", "LC", "EIS", "Metadata"]
    eis = list(wb["EIS"].iter_rows(values_only=True))
    assert data.resistance is not None
    assert eis[0] == ("Unix Time / s", "Resistance / ohm")
    assert [row[1] for row in eis[1:]] == pytest.approx(data.resistance["Resistance / ohm"].to_list())
    assert openpyxl.load_workbook(tmp_path / "gc" / "summary.xlsx").sheetnames == ["GC", "Metadata"]


def test_saved_metadata_reads_as_input(tmp_path: Path) -> None:
    """A saved ophelia_metadata.json gives the same values, and values that were defaults stay defaults."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        data = analyse(EXAMPLE)[0]
    data.save(tmp_path)

    with pytest.warns(UserWarning, match="Reference electrode potential"):
        meta = metadata.read(tmp_path / "ophelia_metadata.json")

    assert meta.values == data.meta.values
    assert meta.sources["Reference electrode potential / V"] == "default"
    assert meta.sources["pH"] == "ophelia metadata"
