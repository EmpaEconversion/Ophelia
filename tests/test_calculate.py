"""Tests for the calculations."""

import warnings

import polars as pl
import pytest

from ophelia import OpheliaWarning, calculate
from ophelia.dicts import COMPOSITION
from ophelia.readers.metadata import DEFAULTS, Metadata


@pytest.mark.parametrize(
    ("feed", "without_fe"),
    [
        ("CO2", {"NH3", "CO2", "H2O", "N2", "N2O", "O2"}),
        ("CO", {"NH3", "CO", "CO2", "H2O", "HCOOH", "N2", "N2O", "O2"}),
    ],
)
def test_fe_only_for_products(feed: str, without_fe: set[str]) -> None:
    """Nitrogen products shouldn't appear in the Faradaic efficiency."""
    df = pl.DataFrame({"Current / A": [-0.1]} | {f"Outlet Molar Flow {s} / mol/s": [1e-8] for s in COMPOSITION})
    meta = Metadata(values=DEFAULTS | {"Feed": feed}, sources={}, jsonld=None)

    result = calculate.faradaic_efficiency(df, meta)

    assert {s for s in COMPOSITION if f"Faradaic Efficiency {s} / 1" not in result.columns} == without_fe


def _meta(feed: str, fraction: float = 1.0) -> Metadata:
    values = DEFAULTS | {"Feed": feed, "Inlet flow / mL/min": 20.0, "Inlet feed fraction": fraction}
    return Metadata(values=values, sources={}, jsonld=None)


def test_inlet_rate_named_after_feed() -> None:
    """The inlet column is named after the feed and scales by its fraction."""
    result = calculate.inlet_rate(pl.DataFrame({"x": [0]}), _meta("CO", 0.5))

    assert result["Inlet CO / mol/s"][0] == pytest.approx(20 / 60 / calculate.MOLAR_VOLUME * 0.5)


@pytest.mark.parametrize(
    ("feed", "fraction", "outlet", "message"),
    [
        ("CO2", 1.0, {"CO": 0.9, "CO2": 0.0}, "GC outlet is 90% CO but the feed is CO2"),
        ("CO", 1.0, {"CO": 0.0, "CO2": 0.8}, "GC outlet is 80% CO2 but the feed is CO"),
        ("CO2", 1.0, {"CO": 0.0, "CO2": 0.4}, "GC outlet CO2 is 0.40 but the inlet CO2 fraction is 1.0"),
    ],
)
def test_check_feed_warns(feed: str, fraction: float, outlet: dict[str, float], message: str) -> None:
    """A GC outlet that doesn't fit the metadata feed warns."""
    df = pl.DataFrame({f"Outlet Mole Fraction {s} / 1": [x] for s, x in outlet.items()})

    with pytest.warns(OpheliaWarning, match=message):
        calculate.check_feed(df, _meta(feed, fraction))


@pytest.mark.parametrize(
    ("feed", "fraction", "outlet"),
    [
        ("CO2", 1.0, {"CO": 0.02, "CO2": 0.0}),
        ("CO2", 0.5, {"CO": 0.02, "CO2": 0.43}),
        ("CO", 1.0, {"CO": 0.85, "CO2": 0.0}),
    ],
)
def test_check_feed_quiet(feed: str, fraction: float, outlet: dict[str, float]) -> None:
    """A GC outlet that fits or doesn't quantify the feed doesn't warn."""
    df = pl.DataFrame({f"Outlet Mole Fraction {s} / 1": [x] for s, x in outlet.items()})

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        calculate.check_feed(df, _meta(feed, fraction))
