"""Tests for the gas chromatography reader."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from ophelia.readers import gc

EXAMPLE = Path(__file__).parent / "data" / "example1" / "input" / "20250617_AvCarb1-CuNP-2minGC-I-01-GC.zip"


def test_reads_example() -> None:
    """The first run has runTimeStamp 2025-06-17T11:47:27.762Z and CO concentration 0.469 % in its JSON."""
    df = gc.read(EXAMPLE)

    assert len(df) == 40
    assert df["Unix Time / s"].is_sorted()
    assert df["Unix Time / s"][0] == pytest.approx(datetime(2025, 6, 17, 11, 47, 27, 762000, tzinfo=UTC).timestamp())
    assert df["Outlet Mole Fraction CO / 1"][0] == pytest.approx(0.0046928229385610354)
