"""Tests for the gas chromatography reader."""

from datetime import UTC, datetime
from pathlib import Path

import polars as pl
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


@pytest.mark.parametrize(
    ("name", "reactor", "expected"),
    [
        ("x-U1-U2-GC.zip", 1, [0, 2, 4]),
        ("x-U1-U2-GC.zip", 2, [1, 3]),
        ("x-U2-GC.zip", 2, [0, 1, 2, 3, 4]),
        ("x-GC.zip", None, [0, 1, 2, 3, 4]),
    ],
)
def test_select_reactor(name: str, reactor: int | None, expected: list[int]) -> None:
    """A GC file naming several reactors cycles through them, otherwise every injection is kept."""
    df = pl.DataFrame({"injection": range(5)})

    assert gc.select_reactor(df, Path(name), reactor)["injection"].to_list() == expected
