"""Reads temperature into a Polars dataframe."""

from pathlib import Path

import polars as pl

from ophelia._files import reactor_column


def read(file: Path) -> pl.DataFrame:
    """Read temperature data. Already has UTS."""
    return pl.read_csv(file, infer_schema=False, null_values="").cast(pl.Float64).rename({"": "Unix Time / s"})


def select_reactor(df: pl.DataFrame | None, reactor: int | None) -> pl.DataFrame | None:
    """Select a reactor from the DataFrame."""
    if df is None:
        return None
    column = reactor_column(df.columns, r"Unit (\d+) Last \(C\)", reactor)
    return df.select(
        pl.col("Unix Time / s"),
        pl.col(column).alias("Temperature / degC"),
        pl.col("RT-external Last (C)").alias("Ambient Temperature / degC"),
    )
