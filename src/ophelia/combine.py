"""Functions for combining dataframes into one."""

import numpy as np
import polars as pl


def cut_gc_times(
    df_gc: pl.DataFrame,
    df_target: pl.DataFrame,
    keep: tuple[float, float] | None = None,
    drop: tuple[float, float] | None = None,
) -> pl.DataFrame:
    """Keep rows within keep seconds of GC injections, then drop rows within drop seconds of GC injections."""
    time = pl.col("Unix Time / s")
    gc_times = df_gc["Unix Time / s"]
    if keep:
        df_target = df_target.filter(
            pl.any_horizontal([time.is_between(t + keep[0], t + keep[1], closed="none") for t in gc_times])
        )
    if drop:
        df_target = df_target.filter(
            ~pl.any_horizontal([time.is_between(t + drop[0], t + drop[1], closed="both") for t in gc_times])
        )
    return df_target


def interpolate_on_time(df_gc: pl.DataFrame, *dfs: pl.DataFrame | None) -> pl.DataFrame:
    """Linear interpolate dfs columns onto df_gc.

    Gives null outside interpolation range.
    Uses last value for categorical columns.
    """
    time = df_gc["Unix Time / s"].to_numpy()
    for df in dfs:
        if df is None:
            continue
        for name in df.columns:
            if name == "Unix Time / s":
                continue
            col = df.select("Unix Time / s", name).drop_nulls().sort("Unix Time / s")
            if col[name].dtype.is_numeric():
                values = np.interp(
                    time, col["Unix Time / s"].to_numpy(), col[name].to_numpy(), left=np.nan, right=np.nan
                )
                df_gc = df_gc.with_columns(pl.Series(name, values, nan_to_null=True))
            else:
                df_gc = df_gc.join_asof(col, on="Unix Time / s", strategy="backward")
    return df_gc
