"""Tests for finding each cell's input files."""

from pathlib import Path

import pytest

from ophelia.plan import plan


def _make_files(root: Path, *names: str) -> None:
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).touch()


def test_single_cell_at_root(tmp_path: Path) -> None:
    """Without U<n> folders the root folder is the only cell."""
    _make_files(tmp_path, "x-GC.zip", "x-flow.csv", "x-pressure.csv", "a.mpr", "x-metadata.xlsx")

    (cell,) = plan(tmp_path)

    assert cell.reactor is None
    assert cell.folder == tmp_path
    assert cell.gc == tmp_path / "x-GC.zip"
    assert cell.flow == (tmp_path / "x-flow.csv",)
    assert cell.pressure == tmp_path / "x-pressure.csv"
    assert cell.temperature is None
    assert cell.ec == (tmp_path / "a.mpr",)
    assert cell.metadata == tmp_path / "x-metadata.xlsx"


def test_single_cell_reactor_from_gc_name(tmp_path: Path) -> None:
    """A GC file naming one reactor sets the reactor of a root cell."""
    _make_files(tmp_path, "x-U3-GC.zip", "x-flow.csv")

    assert [cell.reactor for cell in plan(tmp_path)] == [3]


def test_shared_gc_at_root(tmp_path: Path) -> None:
    """A multiplexed GC and flow at the root are used by every U<n> cell."""
    _make_files(tmp_path, "x-U1-U2-GC.zip", "x-flow.csv", "U1/a.mpr", "U2/b.mpr")

    cells = plan(tmp_path)

    assert [cell.reactor for cell in cells] == [1, 2]
    assert {cell.gc for cell in cells} == {tmp_path / "x-U1-U2-GC.zip"}
    assert [cell.ec for cell in cells] == [(tmp_path / "U1" / "a.mpr",), (tmp_path / "U2" / "b.mpr",)]


def test_gc_in_cell_folders(tmp_path: Path) -> None:
    """A GC file per U<n> folder, with flow and pressure shared at the root."""
    _make_files(
        tmp_path, "x-flow.csv", "x-pressure.csv", "U9/x-U9-GC.zip", "U10/x-U10-GC.zip", "Run_U10/ignored-GC.zip"
    )

    cells = plan(tmp_path)

    assert [(cell.reactor, cell.gc.name) for cell in cells] == [(9, "x-U9-GC.zip"), (10, "x-U10-GC.zip")]
    assert {cell.flow for cell in cells} == {(tmp_path / "x-flow.csv",)}
    assert {cell.pressure for cell in cells} == {tmp_path / "x-pressure.csv"}


def test_cell_file_preferred_over_root(tmp_path: Path) -> None:
    """A file in the cell folder is used instead of one at the root."""
    _make_files(tmp_path, "x-U1-U2-GC.zip", "x-flow.csv", "x-pressure.csv", "U1/u1-pressure.csv", "U2/b.mpr")

    pressures = {cell.reactor: cell.pressure for cell in plan(tmp_path)}

    assert pressures == {1: tmp_path / "U1" / "u1-pressure.csv", 2: tmp_path / "x-pressure.csv"}


def test_multiplexed_gc_without_cell_folders(tmp_path: Path) -> None:
    """A GC file for several reactors needs U<n> folders."""
    _make_files(tmp_path, "x-U1-U2-GC.zip", "x-flow.csv")

    with pytest.raises(FileNotFoundError, match="no U<n> folders"):
        plan(tmp_path)


def test_gc_for_other_reactor(tmp_path: Path) -> None:
    """A GC file naming other reactors has no injections for the cell."""
    _make_files(tmp_path, "x-flow.csv", "U1/x-U2-GC.zip")

    with pytest.raises(ValueError, match="no injections for U1"):
        plan(tmp_path)


@pytest.mark.parametrize(("files", "missing"), [(["x-flow.csv"], "GC"), (["x-GC.zip"], "flow")])
def test_missing_required_file(tmp_path: Path, files: list[str], missing: str) -> None:
    """GC and flow files are required, in the cell folder or the root."""
    _make_files(tmp_path, *files)

    with pytest.raises(FileNotFoundError, match=f"No file matching .*{missing}"):
        plan(tmp_path)


def test_flow_reactor_and_paths(tmp_path: Path) -> None:
    """The flow filenames give the reactor, and paths lists the pressure log only with the pressure file."""
    _make_files(tmp_path, "x-GC.zip", "collection-U5-flow.csv", "x-pressure.csv", "a.mpr")

    (cell,) = plan(tmp_path)

    assert cell.flow_reactor == 5
    assert [p.name for p in cell.paths()] == [
        "x-GC.zip",
        "collection-U5-flow.csv",
        "x-pressure.csv",
        "x-pressurelog.txt",
        "a.mpr",
    ]
    assert [p.name for p in cell.paths(with_pressure=False)] == ["x-GC.zip", "collection-U5-flow.csv", "a.mpr"]


def test_flow_reactor_disagreeing_files(tmp_path: Path) -> None:
    """Flow files naming different reactors give no reactor."""
    _make_files(tmp_path, "x-GC.zip", "a-U1-flow.csv", "b-U2-flow.csv")

    (cell,) = plan(tmp_path)

    assert cell.flow_reactor is None
