"""Reads electrochemical data into a dataframe."""

import json
import logging
from pathlib import Path
from warnings import warn

import numpy as np
import polars as pl
import xarray
from yadg.extractors import extract

from ophelia.errors import OpheliaWarning

# yadg unit conversion
CHARGE_TO_COULOMB = {"C": 1.0, "mA·h": 3.6}
# Shorter EIS spectra are probably mistakes
MIN_EIS_POINTS = 3

IGNORE_WARNS = {
    "Ambiguous column ID 430 (174)",
    "Ambiguous column ID 174 (174)",
}


def _not_phase_zwe_ce(record: logging.LogRecord) -> bool:
    """Filter for yadg warning about ambiguous EIS column."""
    return not any(record.getMessage().startswith(s) for s in IGNORE_WARNS)


logging.getLogger("yadg.extractors.eclab.mpr").addFilter(_not_phase_zwe_ce)


def read(files: list[Path], tz: str = "Europe/Zurich") -> pl.DataFrame:
    """Read and combine electrochemical data, skipping empty files."""
    dfs = [_dt_to_df(extract("eclab.mpr", file, timezone=tz), file) for file in files]
    dfs = [df for df in dfs if not df.is_empty()]
    # Files can overlap in time, e.g. looped techniques
    return pl.concat(dfs, how="diagonal_relaxed").sort("Unix Time / s")


def _dt_to_df(dt: xarray.DataTree, file: Path) -> pl.DataFrame:
    """Get dataframe with Unix time, voltage, current (+EIS) from datatree, empty if no data points."""
    ds = dt.dataset
    if "time" not in ds:  # Empty mpr, yadg extract still gives one row with uts
        warn(f"Skipping {file.name}: file contains no data points.", category=OpheliaWarning, stacklevel=3)
        return pl.DataFrame()
    potential = _first_present(ds, file, "Ewe", "<Ewe>")
    # TODO: just says MB for ModuloBatt. Is there a beter column in mpr?
    metadata = json.loads(dt.attrs["original_metadata"])
    technique = metadata["settings"]["technique"]
    if technique == "OCV" and not any(name in ds for name in ("I", "<I>")):
        current_ampere = np.zeros(ds.sizes["uts"])
    else:
        current_ampere = ds[_first_present(ds, file, "I", "<I>")].to_numpy() * 1e-3
    data = {
        "Unix Time / s": ds["uts"].to_numpy(),
        "Current / A": current_ampere,
        "Voltage / V": ds[potential].to_numpy(),
        "Step Type": technique,
    }
    loop_starts = [i for i in metadata.get("loops", []) if i < ds.sizes["uts"]]
    if "freq" in ds:
        # Loop Start separates different EIS spectra
        is_loop_start = np.zeros(ds.sizes["uts"], dtype=bool)
        is_loop_start[[0, *loop_starts]] = True
        data["Loop Start"] = is_loop_start
        if "Re(Z)" in ds:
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
                "Real Impedance / ohm": z * np.cos(phase),
                "Imaginary Impedance / ohm": z * np.sin(phase),
            }
    # Q resets to zero at the start of each loop
    if "(Q-Qo)" in ds:
        q = ds["(Q-Qo)"].to_numpy() * CHARGE_TO_COULOMB[ds["(Q-Qo)"].attrs["units"]]
        dq = np.diff(q, prepend=0.0)
        dq[loop_starts] = q[loop_starts]
    else:
        dq = current_ampere * np.diff(ds["uts"].to_numpy(), prepend=ds["uts"].to_numpy()[0])
        dq[loop_starts] = 0.0
    data["dQ / C"] = dq
    return pl.DataFrame(data)


def _first_present(ds: xarray.Dataset | xarray.DataTree, file: Path, *names: str) -> str:
    """Return the first of names present in ds."""
    for name in names:
        if name in ds:
            return name
    msg = f"None of {list(names)} found in {file}. Variables present: {list(ds.data_vars)}"
    raise KeyError(msg)


def get_eis_resistances(df: pl.DataFrame) -> pl.DataFrame | None:
    """Return the start time and high-frequency resistance of each EIS spectrum (or None if no EIS).

    A spectrum is one loop of an EIS file (or contiguous EIS rows) sorted from high to low frequency.
    """
    if "Frequency / Hz" not in df or not (df["Frequency / Hz"] > 0).any():
        warn("No EIS found, so resistance is not included.", category=OpheliaWarning, stacklevel=2)
        return None
    is_eis = pl.col("Frequency / Hz").fill_null(0) > 0
    # Rows from other techniques also split sweeps, in case loops are missing
    starts = pl.col("Loop Start").fill_null(value=False) | (is_eis & ~is_eis.shift(1, fill_value=False))
    eis = df.with_columns(starts.cum_sum().alias("EIS Index")).filter(is_eis)
    spectra = [
        g.sort("Frequency / Hz", descending=True, maintain_order=True)
        for _, g in eis.group_by("EIS Index", maintain_order=True)
    ]
    complete = [g for g in spectra if len(g) >= MIN_EIS_POINTS]
    if skipped := len(spectra) - len(complete):
        warn(
            f"Skipping {skipped} of {len(spectra)} EIS spectra with fewer than {MIN_EIS_POINTS} points",
            category=OpheliaWarning,
            stacklevel=2,
        )
    if not complete:
        warn("No complete EIS spectrum, so resistance is not included.", category=OpheliaWarning, stacklevel=2)
        return None
    rows = []
    uncrossed = 0
    for g in complete:
        re = g["Real Impedance / ohm"].to_numpy()
        resistance = _intercept(re, g["Imaginary Impedance / ohm"].to_numpy())
        if resistance is None:
            uncrossed += 1
            resistance = float(re[0])
        rows.append((g["Unix Time / s"].min(), resistance))
    if uncrossed:
        warn(
            f"{uncrossed} of {len(complete)} EIS spectra never cross Im(Z) = 0, using Re(Z) at their highest frequency",
            category=OpheliaWarning,
            stacklevel=2,
        )
    return pl.DataFrame(rows, schema=["Unix Time / s", "Resistance / ohm"], orient="row")


def _intercept(re: np.ndarray, im: np.ndarray) -> float | None:
    """Re(Z) where Im(Z) first changes sign from high to low frequency, or None if it never does."""
    crossings = np.flatnonzero(np.sign(im) != np.sign(im[0]))
    if crossings.size == 0:
        return None
    i = crossings[0]
    return float(re[i - 1] - im[i - 1] * (re[i] - re[i - 1]) / (im[i] - im[i - 1]))


def calc_charge(df: pl.DataFrame) -> pl.DataFrame:
    """Calculate Q, ignoring EIS."""
    dq = (
        pl.when(pl.col("Frequency / Hz").fill_null(0) > 0).then(0).otherwise(pl.col("dQ / C"))
        if "Frequency / Hz" in df
        else pl.col("dQ / C")
    )
    return df.with_columns(dq.cum_sum().alias("Charge / C")).drop("dQ / C")
