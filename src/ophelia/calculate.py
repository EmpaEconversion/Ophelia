"""Functions for calculating quantities on the GC dataframe."""

import numpy as np
import polars as pl

F = 96485.3321  # A / mol
R_GAS = 8.31446261815324  # J/(mol K)
MOLAR_VOLUME = 22413.97  # mL/mol at 0 degC, 1 atm

CHEMICALS = {
    "1-propanol": {"C": 3, "H": 8, "O": 1, "N": 0, "pref_name": "n-C3H7OH"},
    "Acetaldehyde": {"C": 2, "H": 4, "O": 1, "N": 0, "pref_name": "CH3CHO"},
    "Acetone": {"C": 3, "H": 6, "O": 1, "N": 0, "pref_name": "CH3COCH3"},
    "Ammonia": {"C": 0, "H": 3, "O": 0, "N": 1, "pref_name": "NH3"},
    "C2H4": {"C": 2, "H": 4, "O": 0, "N": 0, "pref_name": "C2H4"},
    "C2H6": {"C": 2, "H": 6, "O": 0, "N": 0, "pref_name": "C2H6"},
    "C3H6": {"C": 3, "H": 6, "O": 0, "N": 0, "pref_name": "C3H6"},
    "C3H8": {"C": 3, "H": 8, "O": 0, "N": 0, "pref_name": "C3H8"},
    "CH4": {"C": 1, "H": 4, "O": 0, "N": 0, "pref_name": "CH4"},
    "CO": {"C": 1, "H": 0, "O": 1, "N": 0, "pref_name": "CO"},
    "CO2": {"C": 1, "H": 0, "O": 2, "N": 0, "pref_name": "CO2"},
    "EtOH": {"C": 2, "H": 6, "O": 1, "N": 0, "pref_name": "C2H5OH"},
    "H2": {"C": 0, "H": 2, "O": 0, "N": 0, "pref_name": "H2"},
    "H2O": {"C": 0, "H": 2, "O": 1, "N": 0, "pref_name": "H2O"},
    "MeOH": {"C": 1, "H": 4, "O": 1, "N": 0, "pref_name": "CH3OH"},
    "N2": {"C": 0, "H": 0, "O": 0, "N": 2, "pref_name": "N2"},
    "N2O": {"C": 0, "H": 0, "O": 1, "N": 2, "pref_name": "N2O"},
    "O2": {"C": 0, "H": 0, "O": 2, "N": 0, "pref_name": "O2"},
    "Propionaldehyde": {"C": 3, "H": 6, "O": 1, "N": 0, "pref_name": "C2H5CHO"},
    "Formic acid": {"C": 1, "H": 2, "O": 2, "N": 0, "pref_name": "HCOOH"},  # TODO: NOT IN THE ONTOLOGY
}


def molar_rates(df_gc: pl.DataFrame, dict_metadata: dict) -> pl.DataFrame:
    """Add the outlet molar rate of each GC species from its fraction and the outlet flow."""
    species = [c.removesuffix(" / %") for c in df_gc.columns if c.endswith(" / %")]
    flow = pl.col("Flow / nml/min") / 60 / MOLAR_VOLUME  # mol/s total
    return df_gc.with_columns(
        [(pl.col(f"{s} / %") / 100 * flow).alias(f"{s} / mol/s") for s in species]
        + [dict_metadata["Inlet flow / mL/min"] / 60 / MOLAR_VOLUME * dict_metadata["Inlet CO2 fraction"]]
    )


def faradaic_efficiency(df_gc: pl.DataFrame, dict_metadata: dict) -> pl.DataFrame:
    """Add the Faradaic Efficiency."""
    species = [c.removesuffix(" / %") for c in df_gc.columns if c.endswith(" / %")]

    def _fe(s: str) -> pl.Expr:
        chem = CHEMICALS[s]
        n_electrons = dict_metadata["Carbon oxidation state"] * chem["C"] + chem["H"] - 2 * chem["O"]
        return df_gc[f"{s} / mol/s"] * n_electrons * F / -df_gc["Current / A"]

    return df_gc.with_columns(_fe(s).alias(f"Faradaic Efficiency {s} / 1") for s in species)


def corrected_erhe(df_gc: pl.DataFrame, dict_metadata: dict) -> pl.DataFrame:
    """Add resistance corrected E vs RHE."""
    t_kelvin = pl.col("Temperature / degC") + 273.15
    eref = dict_metadata["Reference electrode potential / V"]
    potential = pl.col("Voltage / V") + eref + (np.log(10) * R_GAS * t_kelvin / F) * dict_metadata["pH"]
    if "Resistance / ohm" in df_gc.columns:
        potential = potential - pl.col("Current / A") * pl.col("Resistance / ohm")
    else:
        warn("No EIS resistance, Potential vs RHE is not iR corrected", stacklevel=2)
    return df_gc.with_columns(potential.alias("Potential vs RHE / V"))
