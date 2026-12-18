"""Read flow data into a dataframe."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from warnings import warn

import polars as pl

from ophelia.errors import OpheliaWarning

CUSTOM_SCHEMA = {
    "Unix timestamp": pl.Float64,
    "Flow": pl.Float64,
    "Unit of pressure": pl.String,
    "Measured flow pressure": pl.Float64,
    "Measured flow temperature": pl.Float64,
}
DRYCAL_SCHEMA = {"Time": pl.String, "DryCal smL/min ": pl.Float64}


def read(files: Sequence[Path], tz: str = "Europe/Zurich") -> pl.DataFrame:
    """Read and combine flow files in time order."""
    if len(files) > 1:
        warn(
            f"Combining {len(files)} flow files: {', '.join(f.name for f in files)}",
            category=OpheliaWarning,
            stacklevel=2,
        )
    return pl.concat([_read_file(file, tz=tz) for file in files]).sort("Unix Time / s")


def _read_file(file: Path, tz: str) -> pl.DataFrame:
    """Read DryCal or custom flow file to Polars dataframe."""
    if _is_drycal(file):
        return _read_drycal_flow(file, tz=tz)
    return _read_custom_flow(file)


def _is_drycal(file: Path) -> bool:
    """DryCal exports start with the instrument's 'Product,' line."""
    with file.open(encoding="utf-8-sig") as f:
        return f.readline().startswith("Product,")


def _read_custom_flow(file: Path) -> pl.DataFrame:
    """Read in custom flow file.

    Pressure in kPa is converted to standard flow.
    Pressure in mBar is already standard.
    """
    df = pl.read_csv(file, columns=list(CUSTOM_SCHEMA), schema_overrides=CUSTOM_SCHEMA)
    if unknown_units := set(df["Unit of pressure"].unique()) - {"kPa", "mBar"}:
        msg = f"File {file} contains unknown pressure units: {unknown_units}"
        raise ValueError(msg)
    df = df.with_columns(
        pl.when(pl.col("Unit of pressure") == "kPa")
        .then(
            pl.col("Flow")
            * (pl.col("Measured flow pressure") * 10 / 1013.25)
            * (273.15 / (273.15 + pl.col("Measured flow temperature")))
        )
        .otherwise(pl.col("Flow"))
        .alias("Flow")
    )
    return df.select(
        pl.col("Unix timestamp").alias("Unix Time / s"),
        pl.col("Flow").alias("Outlet Flow Rate / smL/min"),
    )


def _read_drycal_flow(file: Path, tz: str = "Europe/Zurich") -> pl.DataFrame:
    """Read in drycal flow file.

    Date is the filename, and time is in the file.
    """
    date = datetime.strptime(file.name[:8], "%Y%m%d")
    df = pl.read_csv(file, skip_rows=3, columns=list(DRYCAL_SCHEMA), schema_overrides=DRYCAL_SCHEMA)
    fmt = "%I:%M:%S %p" if df["Time"][0].strip().endswith(("AM", "PM")) else "%H:%M:%S"
    secs = pl.col("Time").str.strip_chars().str.to_time(fmt).cast(pl.Int64) // 1_000_000_000
    day = (secs.diff().fill_null(0) < -12 * 3600).cum_sum()
    local_time = pl.lit(date) + pl.duration(days=day, seconds=secs)

    return df.select(
        (local_time.dt.replace_time_zone(tz).dt.epoch("us") / 1e6).alias("Unix Time / s"),
        pl.col("DryCal smL/min ").alias("Outlet Flow Rate / smL/min"),
    )
