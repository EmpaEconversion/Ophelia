"""Reads liquid chromatography into a dataframe."""

from datetime import datetime
from pathlib import Path

import polars as pl
from yadg.extractors import extract

from ophelia.dicts import PREF_NAMES


def read(file: Path) -> pl.DataFrame:
    """Return sample time and concentration of each species in mmol/L. Start time is the filename prefix."""
    start = datetime.strptime(file.name[:24], "%Y-%m-%d-%H-%M-%S%z").timestamp()
    ds = extract("empalc.xlsx", file).dataset
    conc = ds["concentration"].transpose("uts", "species").to_numpy()
    return pl.DataFrame(
        {"Unix Time / s": start + ds["uts"].to_numpy()}
        | {
            f"Concentration {PREF_NAMES[species]} / mmol/L": conc[:, i]
            for i, species in enumerate(ds["species"].to_numpy())
        },
        nan_to_null=True,
    ).sort("Unix Time / s")
