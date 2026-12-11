"""Tests for the calculations."""

import polars as pl
import pytest

from ophelia import calculate
from ophelia.dicts import COMPOSITION
from ophelia.readers.metadata import Metadata


@pytest.mark.parametrize(
    ("oxidation_state", "without_fe"),
    [
        (4, {"NH3", "CO2", "H2O", "N2", "N2O", "O2"}),
        (2, {"NH3", "CO", "CO2", "H2O", "HCOOH", "N2", "N2O", "O2"}),
    ],
)
def test_fe_only_for_products(oxidation_state: int, without_fe: set[str]) -> None:
    """Nitrogen products shouldn't appear in the Faradaic efficiency."""
    df = pl.DataFrame({"Current / A": [-0.1]} | {f"Outlet Molar Flow {s} / mol/s": [1e-8] for s in COMPOSITION})
    meta = Metadata(name=None, values={"Carbon oxidation state": oxidation_state}, sources={}, jsonld=None)

    result = calculate.faradaic_efficiency(df, meta)

    assert {s for s in COMPOSITION if f"Faradaic Efficiency {s} / 1" not in result.columns} == without_fe
