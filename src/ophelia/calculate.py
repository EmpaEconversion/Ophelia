"""Functions for calculating quantities on the GC dataframe."""

from warnings import warn

import numpy as np
import polars as pl

from ophelia.dicts import COMPOSITION, FEEDS
from ophelia.errors import OpheliaWarning
from ophelia.readers.metadata import Metadata

F = 96485.3321  # A / mol
R_GAS = 8.31446261815324  # J/(mol K)
MOLAR_VOLUME = 22413.97  # mL/mol at 0 degC, 1 atm


def ensure_temperature(df: pl.DataFrame, meta: Metadata) -> pl.DataFrame:
    """Add fixed temperature column from metadata, if measurement isn't available."""
    if "Temperature / degC" not in df.columns:
        return df.with_columns(pl.lit(meta.values["Temperature / degC"]).alias("Temperature / degC"))
    return df


def inlet_rate(df: pl.DataFrame, meta: Metadata) -> pl.DataFrame:
    """Add the constant inlet feed molar flow from the metadata inlet flow and feed fraction."""
    rate = meta.values["Inlet flow / mL/min"] / 60 / MOLAR_VOLUME * meta.values["Inlet feed fraction"]
    return df.with_columns(pl.lit(rate).alias(f"Inlet {meta.values['Feed']} / mol/s"))


def check_feed(df_gc: pl.DataFrame, meta: Metadata) -> None:
    """Warn if the median GC outlet composition doesn't fit the metadata feed."""
    feed, fraction = meta.values["Feed"], meta.values["Inlet feed fraction"]
    columns = {s: f"Outlet Mole Fraction {s} / 1" for s in FEEDS if f"Outlet Mole Fraction {s} / 1" in df_gc.columns}
    median: dict[str, float] = {s: df_gc.select(pl.col(c).median()).item() or 0.0 for s, c in columns.items()}
    for other in FEEDS:
        if other != feed and median.get(other, 0) > 0.5:
            warn(
                f"GC outlet is {median[other]:.0%} {other} but the feed is {feed}, check the metadata",
                category=OpheliaWarning,
                stacklevel=2,
            )
    # The GC reports about 0 for species it doesn't quantify
    if 0.01 < median.get(feed, 0) < 0.7 * fraction:
        warn(
            f"GC outlet {feed} is {median[feed]:.2f} but the inlet {feed} fraction is {fraction}, "
            "check the metadata if the feed was diluted",
            category=OpheliaWarning,
            stacklevel=2,
        )


def molar_rates(df_gc: pl.DataFrame) -> pl.DataFrame:
    """Add the outlet molar rate of each GC species from its fraction and the outlet flow."""
    species = [s for s in COMPOSITION if f"Outlet Mole Fraction {s} / 1" in df_gc.columns]
    flow = pl.col("Outlet Flow Rate / smL/min") / 60 / MOLAR_VOLUME  # mol/s total
    # TODO: What about CO?
    return df_gc.with_columns(
        [(pl.col(f"Outlet Mole Fraction {s} / 1") * flow).alias(f"Outlet Molar Flow {s} / mol/s") for s in species]
    )


def faradaic_efficiency(
    df_gc: pl.DataFrame, meta: Metadata, rate: str = "Outlet Molar Flow {} / mol/s", current: str = "Current / A"
) -> pl.DataFrame:
    """Add the Faradaic Efficiency of each carbon and hydrogen species reduced from the feed."""
    oxidation_state = FEEDS[meta.values["Feed"]]
    n_electrons = {
        s: oxidation_state * chem["C"] + chem["H"] - 2 * chem["O"] for s, chem in COMPOSITION.items() if not chem["N"]
    }
    return df_gc.with_columns(
        (pl.col(rate.format(s)) * n * F / -pl.col(current)).alias(f"Faradaic Efficiency {s} / 1")
        for s, n in n_electrons.items()
        if n > 0 and rate.format(s) in df_gc.columns
    )


def corrected_erhe(df_gc: pl.DataFrame, meta: Metadata) -> pl.DataFrame:
    """Add resistance corrected E vs RHE."""
    t_kelvin = pl.col("Temperature / degC") + 273.15
    eref = meta.values["Reference electrode potential / V"]
    potential = pl.col("Voltage / V") + eref + (np.log(10) * R_GAS * t_kelvin / F) * meta.values["pH"]
    if "Resistance / ohm" in df_gc.columns:
        potential = potential - pl.col("Current / A") * pl.col("Resistance / ohm")
    else:
        warn("No EIS resistance, Potential vs RHE is not iR corrected", category=OpheliaWarning, stacklevel=2)
    return df_gc.with_columns(potential.alias("Potential vs RHE / V"))


def lc_rates(df_lc: pl.DataFrame, meta: Metadata) -> pl.DataFrame:
    """Add the average current and production rate."""
    species = [s for s in COMPOSITION if f"Concentration {s} / mmol/L" in df_lc.columns]
    dt = pl.col("Unix Time / s").diff()
    volume_ml = meta.values["Catholyte volume / mL"]
    return df_lc.with_columns(
        [(pl.col("Charge / C").diff() / dt).alias("Average Current / A")]
        + [
            (pl.col(f"Concentration {s} / mmol/L").diff() * volume_ml * 1e-6 / dt).alias(f"Production Rate {s} / mol/s")
            for s in species
        ]
    )


def conversion(df: pl.DataFrame, rate: str = "Production Rate {} / mol/s", feed: str = "CO2") -> pl.DataFrame:
    """Add the fraction of inlet feed carbon converted into the products in the rate columns."""
    products = [s for s in COMPOSITION if s != feed and rate.format(s) in df.columns]
    carbon_out = pl.sum_horizontal(pl.col(rate.format(s)) * COMPOSITION[s]["C"] for s in products)
    carbon_in = pl.col(f"Inlet {feed} / mol/s") * COMPOSITION[feed]["C"]
    return df.with_columns((carbon_out / carbon_in).alias("Carbon Conversion / 1"))
