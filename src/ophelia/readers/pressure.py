"""Reads pressure into a Polars dataframe."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

from ophelia._files import reactor_column

GAS = r"U(\d+)Gas\(Read\)\[mbar\]"
LIQUID = r"U(\d+)Liquid\(Read\)\[mbar\]"


def log_path(file: Path) -> Path:
    """Path of the '*-pressurelog.txt' that belongs to a pressure data file."""
    return file.with_name(file.stem.removesuffix("-pressure") + "-pressurelog.txt")


def read(file: Path, tz: str = "Europe/Zurich") -> pl.DataFrame:
    """Get pressure readings with time converted to unix time.

    Reads '*-pressure.csv', or tab-separated '*-pressure.txt' data.
    Converts time to UTS using the start time from '*-pressurelog.txt'.
    """
    # Check files
    if file.suffix.lower() not in {".csv", ".txt"}:
        msg = f"Pressure data file should be .csv or .txt, not '{file.suffix}'"
        raise ValueError(msg)

    log_file = log_path(file)
    if not log_file.exists():
        msg = (
            "Could not find pressure log file. "
            "'*-pressurelog.txt' should be in the same folder as '*-pressure.csv' or '*-pressure.txt'"
        )
        raise FileNotFoundError(msg)

    # Get UTS start time
    with log_file.open("r") as f:
        starts = [line.split(" Start Graph ")[0] for line in f if " Start Graph " in line]
    if not starts:
        msg = f"Could not get start time from pressure log file, no 'Start Graph' line in {log_file}"
        raise ValueError(msg)
    start = datetime.strptime(starts[-1], "%m/%d/%Y %H:%M:%S.%f")
    start_uts = start.replace(tzinfo=ZoneInfo(tz)).timestamp()

    # Read dataframe, convert time to UTS
    separator = "," if file.suffix.lower() == ".csv" else "\t"
    df = pl.read_csv(file, separator=separator, infer_schema=False, null_values="")
    df = df.select(pl.col("Time [s]", f"^({GAS}|{LIQUID})$").cast(pl.Float64))
    return df.with_columns((pl.col("Time [s]") + start_uts).alias("Unix Time / s"))


def select_reactor(df: pl.DataFrame | None, reactor: int | None, name_hint: int | None = None) -> pl.DataFrame | None:
    """Get Unix time and pressure readings for one reactor.

    name_hint picks the reactor when a single-reactor run has several in the file.
    """
    if df is None:
        return None
    return df.select(
        pl.col("Unix Time / s"),
        pl.col(reactor_column(df.columns, GAS, reactor, name_hint)).alias("Gas Pressure / mbar"),
        pl.col(reactor_column(df.columns, LIQUID, reactor, name_hint)).alias("Liquid Pressure / mbar"),
    )
