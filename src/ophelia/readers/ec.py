"""Reads electrochemical data into a dataframe."""

from pathlib import Path

import polars as pl
import xarray
from yadg.extractors import extract


def read(files: list[Path], tz:str="Europe/Zurich") -> pl.DataFrame:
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
    data = {
        "Unix Time / s": ds["uts"].to_numpy(),
        "Current / A": ds[current].to_numpy() * 1e-3,
        "Voltage / V": ds[potential].to_numpy(),
    }
    if "freq" in ds:
        data |= {
            "Frequency / Hz": ds["freq"].to_numpy(),
            "Real Impedance / ohm": ds["Re(Z)"].to_numpy(),
            "Imaginary Impedance / ohm": -ds["-Im(Z)"].to_numpy(),
        }
    return pl.DataFrame(data)
