"""Reads pressure into a Polars dataframe."""

from datetime import datetime
from pathlib import Path
from warnings import warn
from zoneinfo import ZoneInfo

import polars as pl

from ophelia._files import reactor_column
from ophelia.errors import OpheliaWarning

# Columns are U<n>Gas(Read)[mbar], or PGas(Read)[mbar] without a reactor number
GAS = r"(?:U(\d+)|P)Gas\(Read\)\[mbar\]"
LIQUID = r"(?:U(\d+)|P)Liquid\(Read\)\[mbar\]"

# Wall clock formats in the TimeStamp column, with their resolution in seconds
TIMESTAMP_FORMATS = {"%d.%m.%Y %H:%M:%S": 1, "%m/%d/%Y %I:%M:%S %p": 1, "%m/%d/%Y %H:%M": 60}
CLOCK_TOLERANCE_S = 2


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
    try:
        start = datetime.strptime(starts[-1], "%m/%d/%Y %H:%M:%S.%f")
    except ValueError:
        start = datetime.strptime(starts[-1], "%d.%m.%Y %H:%M:%S.%f")
    start_uts = start.replace(tzinfo=ZoneInfo(tz)).timestamp()

    # Read dataframe, convert time to UTS
    separator = "," if file.suffix.lower() == ".csv" else "\t"
    df = pl.read_csv(file, separator=separator, infer_schema=False, null_values="")
    stamp_columns = [c for c in df.columns if c.startswith("TimeStamp")]
    timestamps = df[stamp_columns[0]] if stamp_columns else None
    df = df.select(pl.col("Time [s]", f"^({GAS}|{LIQUID})$").cast(pl.Float64))

    # Time [s] can restart mid-file, continue from where the previous segment ended
    previous = pl.col("Time [s]").shift(1)
    restarts = pl.col("Time [s]") < previous
    offset = pl.when(restarts).then(previous).otherwise(0.0).cum_sum()
    df = df.with_columns((pl.col("Time [s]") + offset + start_uts).alias("Unix Time / s"))

    if n := df.select(restarts.sum()).item():
        warn(
            f"Time [s] in {file.name} restarts {n} time(s), continuing each from the end of the previous one",
            category=OpheliaWarning,
            stacklevel=2,
        )
        if timestamps is None:
            warn(
                f"{file.name} has no TimeStamp column, the continued times cannot be checked",
                category=OpheliaWarning,
                stacklevel=2,
            )
        else:
            _check_wall_clock(timestamps, df["Unix Time / s"], file, tz)
    return df


def _check_wall_clock(timestamps: pl.Series, unix: pl.Series, file: Path, tz: str) -> None:
    """Warn if the TimeStamp column disagrees with the continued times."""
    for fmt in TIMESTAMP_FORMATS:
        parsed = timestamps.str.to_datetime(fmt, strict=False, time_zone=tz, ambiguous="earliest")
        if parsed.null_count() == timestamps.null_count():
            break
    else:
        warn(
            f"Unknown TimeStamp format in {file.name}, e.g. {timestamps.drop_nulls().first()!r}, "
            "the continued times cannot be checked",
            category=OpheliaWarning,
            stacklevel=3,
        )
        return
    difference = (parsed.dt.epoch("ms") / 1000 - unix).abs().max()
    if isinstance(difference, float) and difference > TIMESTAMP_FORMATS[fmt] + CLOCK_TOLERANCE_S:
        warn(
            f"Continued times in {file.name} differ from its TimeStamp column by up to {difference:.0f} s, "
            "logging may have paused at a restart",
            category=OpheliaWarning,
            stacklevel=3,
        )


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
