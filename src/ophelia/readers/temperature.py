"""Reads temperature into a Polars dataframe."""

from pathlib import Path

import polars as pl

from ophelia._files import reactor_column

REACTOR = r"Unit (\d+) Last \(C\)"
AMBIENT = "RT-external Last (C)"


def read(file: Path) -> pl.DataFrame:
    """Read temperature data. Already has UTS."""
    df = pl.read_csv(file, infer_schema=False, null_values="").rename({"": "Unix Time / s"})
    return df.select(pl.col("Unix Time / s", f"^{REACTOR}$", AMBIENT).cast(pl.Float64))


def select_reactor(df: pl.DataFrame | None, reactor: int | None) -> pl.DataFrame | None:
    """Select a reactor from the DataFrame."""
    if df is None:
        return None
    return df.select(
        pl.col("Unix Time / s"),
        pl.col(reactor_column(df.columns, REACTOR, reactor)).alias("Temperature / degC"),
        pl.col(AMBIENT).alias("Ambient Temperature / degC"),
    )
