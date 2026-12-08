"""Reads electrochemical data into a dataframe."""

import json
from pathlib import Path

import numpy as np
import polars as pl
import xarray
from yadg.extractors import extract


def read(files: list[Path], tz: str = "Europe/Zurich") -> pl.DataFrame:
    """Read and combine electrochemical data."""
    dfs = [_dt_to_df(extract("eclab.mpr", file, timezone=tz)) for file in files]
    dfs = [df for df in dfs if not df.is_empty()]
    dfs.sort(key=lambda df: df["Unix Time / s"][0])
    return pl.concat(dfs, how="diagonal_relaxed")


def _dt_to_df(dt: xarray.DataTree) -> pl.DataFrame:
    """Get dataframe with Unix time, voltage, current (+EIS) from datatree."""
    ds = dt.dataset
    current = "I" if "I" in ds else "<I>"
    potential = "Ewe" if "Ewe" in ds else "<Ewe>"
    technique = ds["technique"].to_numpy() if "technique" in ds else json.loads(dt.attrs["original_metadata"])["settings"]["technique"]
    data = {
        "Unix Time / s": ds["uts"].to_numpy(),
        "Current / A": ds[current].to_numpy() * 1e-3,
        "Voltage / V": ds[potential].to_numpy(),
        "Step Type": technique,
    }
    if "freq" in ds:
        if "Real Impedance / ohm" in ds:
            data |= {
                "Frequency / Hz": ds["freq"].to_numpy(),
                "Real Impedance / ohm": ds["Re(Z)"].to_numpy(),
                "Imaginary Impedance / ohm": -ds["-Im(Z)"].to_numpy(),
            }
        else:
            z = ds["|Z|"].to_numpy()
            phase = np.deg2rad(ds["Phase(Z)"].to_numpy())
            data |= {
                "Frequency / Hz": ds["freq"].to_numpy(),
                "Real Impedance / ohm":  z * np.cos(phase),
                "Imaginary Impedance / ohm": z * np.sin(phase),
            }
    return pl.DataFrame(data)


def get_eis_resistances(df: pl.DataFrame) -> pl.DataFrame:
    """Return the start time and high-frequency resistance of each EIS spectrum."""
    eis = df.filter(pl.col("Frequency / Hz") > 0).with_columns(
        (pl.col("Frequency / Hz").diff().fill_null(0) > 0).cum_sum().alias("EIS Index")
    )
    rows = [
        (
            g["Unix Time / s"][0],
            _intercept(g["Real Impedance / ohm"].to_numpy(), g["Imaginary Impedance / ohm"].to_numpy()),
        )
        for _, g in eis.group_by("EIS Index", maintain_order=True)
    ]
    return pl.DataFrame(rows, schema=["Unix Time / s", "Resistance / ohm"], orient="row")


def _intercept(re: np.ndarray, im: np.ndarray) -> float:
    """Re(Z) where Im(Z) first changes sign from high to low frequency, else at the smallest |Im(Z)|."""
    crossings = np.flatnonzero(np.sign(im) != np.sign(im[0]))
    if crossings.size == 0:
        return float(re[0])
    i = crossings[0]
    return float(re[i - 1] - im[i - 1] * (re[i] - re[i - 1]) / (im[i] - im[i - 1]))


def calc_charge(df: pl.DataFrame) -> pl.DataFrame:
    """Calculate Q, ignoring EIS."""
    dt = df["Unix Time / s"].diff().fill_null(0)
    if "Frequency / Hz" in df:
        dq = pl.when(pl.col("Frequency / Hz") == 0).then((df["Current / A"] * dt) / 3600).otherwise(0)
    return df.with_columns(dq.cum_sum().alias("Charge / Ah"))
