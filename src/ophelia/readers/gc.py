"""Reads gas chromatography into a dataframe."""

from pathlib import Path

import polars as pl
from yadg.extractors import extract

from ophelia.dicts import PREF_NAMES


def read(file: Path) -> pl.DataFrame:
    """Read GC data and transpose into concentration columns vs unix time."""
    ds = extract("fusion.json", file).dataset
    conc = ds["concentration"].transpose("uts", "species").to_numpy()
    return pl.DataFrame(
        {"Unix Time / s": ds["uts"].to_numpy()}
        | {
            f"Outlet Mole Fraction {PREF_NAMES[species]} / 1": conc[:, i] / 100
            for i, species in enumerate(ds["species"].to_numpy())
        },
        nan_to_null=True,
    ).sort("Unix Time / s")
