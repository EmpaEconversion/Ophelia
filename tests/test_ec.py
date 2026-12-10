"""Tests for the electrochemistry reader."""

from pathlib import Path

import polars as pl
import pytest

from ophelia.readers import ec

EXAMPLE = Path(__file__).parent / "data" / "example1" / "input"


def test_reads_example_in_time_order() -> None:
    """Files given in reverse order come out sorted, with EIS columns only on PEIS rows."""
    df = ec.read(sorted(EXAMPLE.glob("*.mpr"), reverse=True))

    assert df["Unix Time / s"].is_sorted()
    assert len(df) == 54640
    assert df.row(0)[:3] == pytest.approx((1750160713.264, -0.03001876, -1.2072991))

    eis = df.filter(pl.col("Frequency / Hz").is_not_null())
    assert len(eis) == 217
    assert eis.select("Frequency / Hz", "Real Impedance / ohm", "Imaginary Impedance / ohm").row(0) == pytest.approx(
        (100003.71, 7.731349, 4.452374)
    )
