"""Reads gas chromatography into a dataframe."""

from pathlib import Path

import polars as pl
from yadg.extractors import extract


def read(file: Path) -> pl.DataFrame:
    """Read GC data and transpose into concentration columns vs unix time."""
    ds = extract("fusion.json", file).dataset
    conc = ds["concentration"].transpose("uts", "species").to_numpy()
    return pl.DataFrame(
        {"Unix Time / s": ds["uts"].to_numpy()}
        | {f"{species} / %": conc[:, i] for i, species in enumerate(ds["species"].to_numpy())},
        nan_to_null=True,
    ).sort("Unix Time / s")
