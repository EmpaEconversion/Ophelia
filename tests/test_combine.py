"""Tests for combining dataframes."""

import warnings

import polars as pl
import pytest

from ophelia import OpheliaWarning
from ophelia.combine import add_resistance

GC = pl.DataFrame({"Unix Time / s": [5.0, 15.0, 25.0], "Current / A": [-0.1, -0.1, -0.1]})
EIS = pl.DataFrame({"Unix Time / s": [10.0, 20.0], "Resistance / ohm": [1.0, 2.0]})


def test_resistance_constant_outside_eis() -> None:
    """Resistance is interpolated between EIS, constant and warns outside."""
    with pytest.warns(OpheliaWarning, match="2 of 3 injections"):
        df = add_resistance(GC, EIS)

    assert df["Resistance / ohm"].to_list() == [1.0, 1.5, 2.0]


def test_resistance_single_eis() -> None:
    """One EIS is used for every injection."""
    with pytest.warns(OpheliaWarning, match="3 of 3 injections"):
        df = add_resistance(GC, EIS.head(1))

    assert df["Resistance / ohm"].to_list() == [1.0, 1.0, 1.0]


@pytest.mark.parametrize("currents", [[None, -0.1, None], [None, None, None]])
def test_no_warning_without_current(currents: list[float | None]) -> None:
    """Injections outside the EIS that have no current do not warn."""
    df = GC.with_columns(pl.Series("Current / A", currents, dtype=pl.Float64))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        add_resistance(df, EIS)


def test_no_eis() -> None:
    """No EIS leaves the dataframe unchanged."""
    assert add_resistance(GC, None).equals(GC)
