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
