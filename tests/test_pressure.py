"""Tests for the pressure reader."""

import warnings
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from ophelia import OpheliaWarning
from ophelia._files import name_reactor
from ophelia.readers import pressure

EXAMPLE = Path(__file__).parent / "data" / "example1" / "input" / "20250617_AvCarb1-CuNP-2minGC-I-01-pressure.csv"


@pytest.mark.parametrize(("tz", "utc_hour"), [("Europe/Zurich", 11), ("UTC", 13)])
def test_times_start_at_log_time(tz: str, utc_hour: int) -> None:
    """The example log starts at 13:41:27.826 local time on 17 June 2025."""
    df = pressure.read(EXAMPLE, tz=tz)

    start = datetime(2025, 6, 17, utc_hour, 41, 27, 826000, tzinfo=UTC).timestamp()
    assert (df["Unix Time / s"] - df["Time [s]"]).to_list() == pytest.approx([start] * len(df))


def test_log_without_start_time(tmp_path: Path) -> None:
    """Logs without 'Start Graph' line gives a clear error."""
    data = tmp_path / "run-pressure.csv"
    data.write_text("")
    pressure.log_path(data).write_text("Time [s]\tU9Gas(Read)[mbar]\t\n0.0000\t12.3356\t\n")

    with pytest.raises(ValueError, match="Could not get start time from pressure log file"):
        pressure.read(data)


def _write_run(folder: Path, start: str, rows: list[tuple[str, float]]) -> Path:
    """Write a pressure file with TimeStamp and P-prefixed columns, and its log."""
    data = folder / "run-pressure.csv"
    lines = [f"{stamp},{t},{60 + i},{13 + i}," for i, (stamp, t) in enumerate(rows)]
    header = "TimeStamp [DD/MM/YYYY_HH:MM:SS],Time [s],PGas(Read)[mbar],PLiquid(Read)[mbar],"
    data.write_text("\n".join([header, *lines]) + "\n")
    pressure.log_path(data).write_text(f"{start} Start Graph C:\\run-pressure.csv\n")
    return data


def test_unnumbered_columns_and_time_reset(tmp_path: Path) -> None:
    """Newer files have dd.mm.yyyy start times, P-prefixed columns, and Time [s] that restarts once."""
    rows = [
        ("28.08.2026 10:21:59", 0.0),
        ("28.08.2026 10:22:09", 10.0),
        ("28.08.2026 10:22:09", 0.0),
        ("28.08.2026 10:22:14", 5.0),
    ]
    data = _write_run(tmp_path, "28.08.2026 10:21:59.000", rows)

    with pytest.warns(OpheliaWarning, match=r"restarts 1 time\(s\)"):
        raw = pressure.read(data, tz="UTC")
    df = pressure.select_reactor(raw, None, name_reactor(Path("collection-U9-flow.csv")))

    assert df is not None
    start = datetime(2026, 8, 28, 10, 21, 59, tzinfo=UTC).timestamp()
    assert (df["Unix Time / s"] - start).to_list() == [0.0, 10.0, 10.0, 15.0]
    assert df["Gas Pressure / mbar"].to_list() == [60.0, 61.0, 62.0, 63.0]
    assert df["Liquid Pressure / mbar"].to_list() == [13.0, 14.0, 15.0, 16.0]


def _read_warnings(data: Path) -> list[str]:
    """Read a pressure file and return the warning messages."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        pressure.read(data, tz="UTC")
    return [str(w.message) for w in caught]


@pytest.mark.parametrize(
    ("start", "stamps"),
    [
        ("28.08.2026 10:21:59.300", ["28.08.2026 10:21:59", "28.08.2026 10:22:09", "28.08.2026 10:22:09"]),
        ("2/26/2026 13:41:27.800", ["2/26/2026 1:41:27 PM", "2/26/2026 1:41:37 PM", "2/26/2026 1:41:37 PM"]),
        ("2/26/2026 09:28:50.000", ["2/26/2026 9:28", "2/26/2026 9:29", "2/26/2026 9:29"]),
    ],
)
def test_wall_clock_agrees(tmp_path: Path, start: str, stamps: list[str]) -> None:
    """Every TimeStamp format seen in the data confirms a restart with only the restart warning."""
    data = _write_run(tmp_path, start, list(zip(stamps, [0.0, 10.0, 0.0], strict=True)))

    messages = _read_warnings(data)

    assert len(messages) == 1
    assert "restarts 1 time(s)" in messages[0]


def test_wall_clock_disagrees(tmp_path: Path) -> None:
    """A pause in logging at a restart is caught by the TimeStamp column."""
    rows = [("28.08.2026 10:21:59", 0.0), ("28.08.2026 10:22:09", 10.0), ("28.08.2026 10:22:39", 0.0)]
    data = _write_run(tmp_path, "28.08.2026 10:21:59.000", rows)

    messages = _read_warnings(data)

    assert any("differ from its TimeStamp column by up to 30 s" in m for m in messages)


def test_wall_clock_only_checked_on_restart(tmp_path: Path) -> None:
    """Without a restart the TimeStamp column is not compared."""
    rows = [("28.08.2026 10:21:59", 0.0), ("28.08.2026 10:22:39", 10.0)]
    data = _write_run(tmp_path, "28.08.2026 10:21:59.000", rows)

    assert _read_warnings(data) == []


def test_restart_without_timestamp_column(tmp_path: Path) -> None:
    """A restart with nothing to check it against warns."""
    data = tmp_path / "run-pressure.csv"
    data.write_text("Time [s],U9Gas(Read)[mbar],U9Liquid(Read)[mbar]\n0,1,2\n10,1,2\n0,1,2\n")
    pressure.log_path(data).write_text("11/13/2025 15:17:36.885 Start Graph C:\\run-pressure.csv\n")

    messages = _read_warnings(data)

    assert any("has no TimeStamp column" in m for m in messages)


def test_unknown_timestamp_format(tmp_path: Path) -> None:
    """An unparseable TimeStamp column warns that the continued times are not checked."""
    rows = [("2026-08-28T10:21:59", 0.0), ("2026-08-28T10:22:09", 10.0), ("2026-08-28T10:22:09", 0.0)]
    data = _write_run(tmp_path, "28.08.2026 10:21:59.000", rows)

    messages = _read_warnings(data)

    assert any("Unknown TimeStamp format" in m for m in messages)


def test_unnumbered_column_for_numbered_reactor_warns() -> None:
    """A multi-reactor cell falls back to an unnumbered column with a warning."""
    df = pl.DataFrame({"Unix Time / s": [0.0], "PGas(Read)[mbar]": [1.0], "PLiquid(Read)[mbar]": [2.0]})
    with pytest.warns(OpheliaWarning, match=r"No column for reactor 9, using PGas"):
        selected = pressure.select_reactor(df, 9)

    assert selected is not None
    assert selected.row(0) == (0.0, 1.0, 2.0)


TWO_REACTORS = pl.DataFrame(
    {
        "Unix Time / s": [0.0],
        "U5Gas(Read)[mbar]": [5.0],
        "U5Liquid(Read)[mbar]": [50.0],
        "U2Gas(Read)[mbar]": [2.0],
        "U2Liquid(Read)[mbar]": [20.0],
    }
)


def test_single_reactor_picked_from_flow_name() -> None:
    """Use -U<n>- from the flow filename when there are several reactors in the file."""
    with pytest.warns(OpheliaWarning, match="using U5Gas"):
        df = pressure.select_reactor(TWO_REACTORS, None, name_reactor(Path("collection-U5-flow.csv")))

    assert df is not None
    assert df.row(0) == (0.0, 5.0, 50.0)


def test_single_reactor_name_mismatch_warns() -> None:
    """Only one column in file which mismatches filename, use the column and warn."""
    df = TWO_REACTORS.drop("U2Gas(Read)[mbar]", "U2Liquid(Read)[mbar]")
    with pytest.warns(OpheliaWarning, match="Flow filename says U2 but the only column is U5Gas"):
        selected = pressure.select_reactor(df, None, name_reactor(Path("collection-U2-flow.csv")))

    assert selected is not None
    assert selected.row(0) == (0.0, 5.0, 50.0)


@pytest.mark.parametrize("flow", ["flow.csv", "collection-U5-U2-flow.csv", "collection-U7-flow.csv"])
def test_single_reactor_without_usable_name(flow: str) -> None:
    """No single -U<n>- tag matching a column gives an error."""
    with pytest.raises(ValueError, match="Cannot pick a column"):
        pressure.select_reactor(TWO_REACTORS, None, name_reactor(Path(flow)))
