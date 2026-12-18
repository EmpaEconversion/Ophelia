"""Tests for the electrochemistry reader."""

import json
from pathlib import Path

import polars as pl
import pytest
import xarray

from ophelia import OpheliaWarning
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


FREQS = [1e5 / 2**i for i in range(10)]
CP = ("cp", [0.0, 0.0], 0.0, 0.0)


def _eis_table(*blocks: tuple[str, list[float], float, float]) -> pl.DataFrame:
    """Rows of non-EIS ("cp") or EIS blocks, one second apart, where only "loop" blocks mark a loop start.

    The point at the k-th highest frequency of an EIS block has Re(Z) = re0 + k and Im(Z) = im0 - k.
    """
    rows: list[tuple[float, float | None, float | None, float | None, bool | None]] = []
    for kind, freqs, re0, im0 in blocks:
        rank = {j: k for k, j in enumerate(sorted(range(len(freqs)), key=lambda j: -freqs[j]))}
        for i, f in enumerate(freqs):
            point: tuple[float | None, float | None, float | None, bool | None] = (
                (None, None, None, None)
                if kind == "cp"
                else (f, re0 + rank[i], im0 - rank[i], kind == "loop" and i == 0)
            )
            rows.append((float(len(rows)), *point))
    return pl.DataFrame(
        rows,
        schema=[
            "Unix Time / s",
            "Frequency / Hz",
            "Real Impedance / ohm",
            "Imaginary Impedance / ohm",
            "Loop Start",
        ],
        orient="row",
    )


def test_eis_spectra() -> None:
    """Spectra are split by loop starts or other techniques, in either sweep direction.

    The aborted loop is skipped, and the last spectrum, swept upward, never crosses Im(Z) = 0.
    """
    df = _eis_table(
        CP,
        ("eis", FREQS, 5.0, 1.5),
        ("loop", FREQS[:1], 99.0, 1.5),
        ("loop", [*FREQS[:3], FREQS[2], *FREQS[3:]], 6.0, 1.5),
        ("loop", FREQS[::-1], 7.0, 1.5),
        CP,
        ("eis", FREQS[: ec.MIN_EIS_POINTS][::-1], 8.0, 10.0),
    )

    with pytest.warns(OpheliaWarning) as record:
        result = ec.get_eis_resistances(df)

    assert [str(w.message) for w in record] == [
        f"Skipping 1 of 5 EIS spectra with fewer than {ec.MIN_EIS_POINTS} points",
        "1 of 4 EIS spectra never cross Im(Z) = 0, using Re(Z) at their highest frequency",
    ]
    # Im(Z) crosses zero halfway between the second and third highest frequencies
    assert result is not None
    assert result.rows() == [(2.0, 6.5), (13.0, 7.5), (24.0, 8.5), (36.0, 8.0)]


def _peis(times: list[float], freqs: list[float], loops: list[int]) -> xarray.DataTree:
    """Make a PEIS file with the given loop starts, in the format returned by yadg."""
    ds = xarray.Dataset(
        {
            "time": ("uts", times),
            "Ewe": ("uts", [0.0] * len(times)),
            "I": ("uts", [0.0] * len(times)),
            "freq": ("uts", freqs),
            "Re(Z)": ("uts", [5.0 + i % 10 for i in range(len(freqs))]),
            "-Im(Z)": ("uts", [i % 10 - 1.5 for i in range(len(freqs))]),
        },
        coords={"uts": times},
        attrs={"original_metadata": json.dumps({"settings": {"technique": "PEIS"}, "loops": loops})},
    )
    return xarray.DataTree(ds)


def test_loop_starts_across_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every file starts a loop, even if its metadata lists no loops."""
    files = {
        "01_PEIS.mpr": _peis([float(t) for t in range(20)], FREQS * 2, [0, 10, 20]),
        "02_PEIS.mpr": _peis([float(t) for t in range(20, 30)], FREQS, []),
    }
    monkeypatch.setattr(ec, "extract", lambda _filetype, file, **_kwargs: files[file.name])

    df = ec.read([Path(name) for name in files])
    result = ec.get_eis_resistances(df)

    assert df["Loop Start"].arg_true().to_list() == [0, 10, 20]
    assert result is not None
    assert result.rows() == [(0.0, 6.5), (10.0, 6.5), (20.0, 6.5)]


def test_only_short_eis_gives_no_resistance() -> None:
    """With no complete spectrum there is no resistance."""
    df = _eis_table(CP, ("eis", FREQS[: ec.MIN_EIS_POINTS - 1], 5.0, 1.5))

    with pytest.warns(OpheliaWarning, match="No complete EIS spectrum"):
        assert ec.get_eis_resistances(df) is None


def test_example_eis_spectra() -> None:
    """The example's 217 EIS points are 7 spectra of 31."""
    df = ec.read(sorted(EXAMPLE.glob("*.mpr")))

    result = ec.get_eis_resistances(df)

    assert result is not None
    assert len(result) == 7
