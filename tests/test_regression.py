"""Run the full pipeline on stored inputs and compare with stored expected outputs."""

import shutil
import warnings
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")

import numpy as np
import pandas as pd
import pytest

from ophelia import autoanalyze as aa
from ophelia import autoplot as ap
from ophelia import auxiliary as aux

TESTS_DIR = Path(__file__).parent
REPO_DIR = TESTS_DIR.parent
DATA_DIR = TESTS_DIR / "data"


def _read_table(xlsx_path: Path) -> pd.DataFrame:
    """Read a dgpost xlsx table with two header rows into flat, numeric columns."""
    df = pd.read_excel(xlsx_path, header=[0, 1], index_col=0)
    df.columns = [a if str(b).startswith("Unnamed") else f"{a}|{b}" for a, b in df.columns]
    df.index.name = "uts"
    return df.apply(pd.to_numeric, errors="coerce").astype(float)


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Folder laid out like the repo root, set as the working directory."""
    for name in ["Data", "Output", "Graph_Export", "Recipe/data_for_dgbowl"]:
        (tmp_path / name).mkdir(parents=True)
    for name in ["Recipe/yadg", "Recipe/dgpost"]:
        shutil.copytree(REPO_DIR / name, tmp_path / name)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("experiment", ["example1"])
def test_pipeline(experiment: str, workspace: Path) -> None:
    """Run pipeline steps on example data in a temp dir, compare output to expected."""
    input_dir = DATA_DIR / experiment / "input"
    expected_dir = DATA_DIR / experiment / "expected"
    shutil.copytree(input_dir, workspace / "Data" / experiment)

    warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")
    aux.unzip_and_organize()
    aux.data_slicer()
    aa.auto_dgbowl(multi_processing=False, show_log=True, manual_recipe=False, clean_temp_dir=True)
    ap.dir_make_graph(type="GC", format="png", save_fig=True, path_output="Graph_Export")

    out = workspace / "Output" / experiment
    for suffix in [".nc", ".electro.xlsx", ".electro.json", ".peis.json", ".GCdata.xlsx"]:
        assert (out / f"datagram_{experiment}{suffix}").is_file(), f"missing {suffix}"
    assert list((workspace / "Graph_Export").glob("*.png")), "no GC plot written"

    actual = _read_table(out / f"datagram_{experiment}.GCdata.xlsx")
    expected = pd.read_csv(expected_dir / "GCdata.csv", index_col="uts")
    assert list(actual.columns) == list(expected.columns)
    np.testing.assert_allclose(actual.index, expected.index, rtol=1e-12)
    for col in expected.columns:
        np.testing.assert_allclose(actual[col], expected[col], rtol=1e-9, equal_nan=True, err_msg=col)
