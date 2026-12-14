"""Tests for the pressure reader."""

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
