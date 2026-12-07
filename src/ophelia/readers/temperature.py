"""Reads temperature into a Polars dataframe."""

from pathlib import Path

import polars as pl


def read(file: Path) -> pl.DataFrame:
    """Read temperature data. Already has UTS."""
    return pl.read_csv(file).rename({"":"Unix Time / s"})
