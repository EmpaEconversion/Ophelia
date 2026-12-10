"""Tests for the pressure reader."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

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
