"""Tests for the temperature reader."""

from pathlib import Path

from ophelia.readers import temperature

EXAMPLE = Path(__file__).parent / "data" / "example1" / "input" / "20250617_AvCarb1-CuNP-2minGC-I-01-temperature.csv"


def test_reads_example() -> None:
    """The first row of the example file is 1750160102, 22.57, 22.78."""
    df = temperature.read(EXAMPLE)

    assert df.columns == ["Unix Time / s", "Unit 2 Last (C)", "RT-external Last (C)"]
    assert df.row(0) == (1750160102, 22.57, 22.78)
