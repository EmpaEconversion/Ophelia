"""Tests for the electrochemistry reader."""

import json
from pathlib import Path

import polars as pl
import pytest
import xarray

from ophelia.readers import ec

EXAMPLE = Path(__file__).parent / "data" / "example1" / "input"
OCV = Path(__file__).parent / "data" / "ocv" / "test_OCV_C01.mpr"


def test_ocv_without_current_is_zero() -> None:
    """OCV files record no current, so current and charge are 0."""
    df = ec.read([OCV])

    assert len(df) == 20
    assert df["Step Type"].unique().to_list() == ["OCV"]
    assert df["Current / A"].to_list() == [0.0] * 20
    assert df["dQ / C"].to_list() == [0.0] * 20
    assert df["Voltage / V"].is_not_null().all()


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


def _looped(times: list[float], charge: list[float], loops: list[int]) -> xarray.DataTree:
    """Make a CP file with the given loop starts, in the format returned by yadg."""
    ds = xarray.Dataset(
        {
            "time": ("uts", times),
            "Ewe": ("uts", [-1.0] * len(times)),
            "I": ("uts", [-1000.0] * len(times)),
            "(Q-Qo)": ("uts", charge, {"units": "C"}),
        },
        coords={"uts": times},
        attrs={"original_metadata": json.dumps({"settings": {"technique": "CP"}, "loops": loops})},
    )
    return xarray.DataTree(ds)


def test_charge_of_overlapping_looped_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two techniques in the same loop, charge accumulates in time order and through Q resets."""
    files = {
        "01_CP.mpr": _looped([0.0, 1.0, 2.0, 10.0, 11.0, 12.0], [0.0, -1.0, -2.0] * 2, [0, 3, 6]),
        "02_CP.mpr": _looped([5.0, 6.0, 15.0, 16.0], [0.0, -10.0] * 2, [0, 2, 4]),
    }
    monkeypatch.setattr(ec, "extract", lambda _filetype, file, **_kwargs: files[file.name])

    df = ec.calc_charge(ec.read([Path(name) for name in files]))

    assert df["Unix Time / s"].to_list() == [0, 1, 2, 5, 6, 10, 11, 12, 15, 16]
    assert df["Charge / C"].to_list() == [0, -1, -2, -2, -12, -12, -13, -14, -14, -24]
