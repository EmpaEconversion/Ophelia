"""Plotting functions."""

import re

import matplotlib.pyplot as plt
import numpy as np
import polars as pl
from matplotlib import colormaps
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.offsetbox import AnchoredOffsetbox, HPacker, TextArea

from ophelia.data import CellData
from ophelia.dicts import COMPOSITION

TIME = "Unix Time / s"
COLORS = (
    "#4169e1",
    "#FD3216",
    "#AB63FA",
    "#FFA15A",
    "#B6E880",
    "#3fa3f4",
    "#FF97FF",
    "#B16833",
    "#FF6692",
    "mediumslateblue",
)
MAJOR_PRODUCTS = ["H2", "C2H4", "CO", "CH4", "C2H5OH"]


def plot_gc(data: CellData) -> Figure:
    """Overview of one cell's GC experiment, including all auxiliary measurements."""
    panels = [plot_metadata, plot_potential, plot_current, plot_temperature, plot_flow]
    if "Resistance / ohm" in data.gc.columns:
        panels.append(plot_resistance)
    if data.pressure is not None:
        panels.append(plot_pressure)
    ratios = [0.8] + [1.3] * (len(panels) - 1) + [2.7, 2.7]

    fig, axes = plt.subplots(
        len(ratios),
        1,
        sharex=True,
        figsize=(8, 1.3 * sum(ratios)),
        height_ratios=ratios,
        layout="constrained",
    )
    for ax, panel in zip(axes, panels, strict=False):
        panel(ax, data)

    species = _fe_species(data.gc)
    minor = [s for s in species if s not in MAJOR_PRODUCTS]
    plot_fe(axes[-2], data.gc, MAJOR_PRODUCTS, total_label=r"FE$_\mathrm{tot}$ (gas)")
    axes[-2].set_ylim(0, max(100, 1.05 * axes[-2].dataLim.y1))
    plot_fe(axes[-1], data.gc, minor)
    axes[-1].set_ylim(-0.3, 5)
    axes[-1].set_xlabel("$t$ / min")

    tmax = _minutes(data.gc, data.gc[TIME][0])[-1]
    axes[-1].set_xlim(-0.05 * tmax, 1.05 * tmax)
    fig.align_ylabels(axes)
    fig.suptitle(data.name, fontsize=12)
    return fig


def plot_lc(data: CellData) -> Figure:
    """Plot Faradaic efficiency of each liquid product and their total."""
    if data.lc is None:
        msg = f"{data.name} has no LC data"
        raise ValueError(msg)
    fig, ax = plt.subplots(layout="constrained")
    plot_fe(ax, data.lc, _fe_species(data.lc), total_label=r"FE$_\mathrm{tot}$ (liquid)", rainbow=True)
    ax.set_xlabel("$t$ / min")
    fig.suptitle(data.name, fontsize=12)
    return fig


def plot_metadata(ax: Axes, data: CellData) -> None:
    """Plot a text box with the metadata."""
    ax.axis("off")
    lines = [f"{key} = {value}" for key, value in data.meta.values.items() if value is not None]
    half = (len(lines) + 1) // 2
    props = {"fontsize": 9, "linespacing": 1.5}
    columns = HPacker(
        children=[
            TextArea("\n".join(lines[:half]), textprops=props),
            TextArea("\n".join(lines[half:]), textprops=props),
        ],
        align="top",
        sep=20,
    )
    box = AnchoredOffsetbox(
        loc="upper center",
        child=columns,
        bbox_to_anchor=(0.5, 1.0),
        bbox_transform=ax.transAxes,
        borderpad=0,
    )
    box.patch.set_boxstyle("round")
    box.patch.set(facecolor="wheat", alpha=0.8)
    ax.add_artist(box)


def plot_potential(ax: Axes, data: CellData) -> None:
    """Plot potential vs ref and corrected potential vs RHE."""
    t0 = data.gc[TIME][0]
    t_gc = _minutes(data.gc, t0)
    ax.scatter(t_gc, data.gc["Potential vs RHE / V"], color="orangered", alpha=0.8, label="$E$ vs RHE - interp.")
    ax.scatter(t_gc, data.gc["Voltage / V"], color="darkorange", alpha=0.8, label=r"$E_\mathrm{WE}$ vs ref - interp.")
    ax.plot(
        _minutes(data.ec, t0), data.ec["Voltage / V"], color="orange", alpha=0.5, label=r"$E_\mathrm{WE}$ vs ref - raw"
    )
    _style(ax, "$E$ / V")


def plot_current(ax: Axes, data: CellData) -> None:
    """Plot current raw trace and interpolated values."""
    t0 = data.gc[TIME][0]
    ax.scatter(_minutes(data.gc, t0), data.gc["Current / A"] * 1e3, color="darkorange", alpha=0.8, label="Interp.")
    ax.plot(_minutes(data.ec, t0), data.ec["Current / A"] * 1e3, color="orange", alpha=0.8, label="Raw")
    _style(ax, "$I$ / mA")


def plot_temperature(ax: Axes, data: CellData) -> None:
    """Plot cell and room temperature, or the fixed metadata temperature if there is no temperature file."""
    t0 = data.gc[TIME][0]
    t_gc = _minutes(data.gc, t0)
    if data.temperature is None:
        ax.plot(t_gc, data.gc["Temperature / degC"], color="red", marker="o", alpha=0.8, label="$T$ - default")
    else:
        t_raw = _minutes(data.temperature, t0)
        ax.scatter(
            t_gc,
            data.gc["Temperature / degC"],
            color="darkorange",
            alpha=0.8,
            label=r"$T_\mathrm{cell}$ - interp.",
        )
        ax.plot(
            t_raw,
            data.temperature["Temperature / degC"],
            color="darkorange",
            alpha=0.8,
            label=r"$T_\mathrm{cell}$ - raw",
        )
        ax.scatter(
            t_gc,
            data.gc["Ambient Temperature / degC"],
            color="royalblue",
            alpha=0.8,
            label=r"$T_\mathrm{room}$ - interp.",
        )
        ax.plot(
            t_raw,
            data.temperature["Ambient Temperature / degC"],
            color="royalblue",
            alpha=0.8,
            label=r"$T_\mathrm{room}$ - raw",
        )
    _style(ax, "$T$ / °C")


def plot_flow(ax: Axes, data: CellData) -> None:
    """Plot outlet flow at the GC injections and the flow readings kept for interpolation."""
    t0 = data.gc[TIME][0]
    column = "Outlet Flow Rate / smL/min"
    ax.scatter(
        _minutes(data.gc, t0), data.gc[column], color="darkorange", alpha=0.8, label=r"$\dot{V}_\mathrm{out}$ - interp."
    )
    ax.plot(
        _minutes(data.flow, t0), data.flow[column], color="darkorange", alpha=0.8, label=r"$\dot{V}_\mathrm{out}$ - raw"
    )
    _style(ax, r"$\dot{V}_\mathrm{out}$ / smL min$^{-1}$")


def plot_resistance(ax: Axes, data: CellData) -> None:
    """Plot high-frequency resistance at the GC injections."""
    t0 = data.gc[TIME][0]
    ax.plot(_minutes(data.gc, t0), data.gc["Resistance / ohm"], color="darkorange", marker="o", alpha=0.8)
    _style(ax, "$R$ / Ω")


def plot_pressure(ax: Axes, data: CellData) -> None:
    """Plot gas and liquid pressure at the GC injections and the raw pressure traces."""
    if data.pressure is None:
        return
    t0 = data.gc[TIME][0]
    t_gc, t_raw = _minutes(data.gc, t0), _minutes(data.pressure, t0)
    for column, label, color in [
        ("Gas Pressure / mbar", r"$p_\mathrm{gas}$", "orangered"),
        ("Liquid Pressure / mbar", r"$p_\mathrm{liquid}$", "royalblue"),
    ]:
        ax.scatter(t_gc, data.gc[column], color=color, alpha=0.8, label=f"{label} - interp.")
        ax.plot(t_raw, data.pressure[column], color=color, alpha=0.5, label=f"{label} - raw")
    _style(ax, "$p$ / mbar")


def plot_fe(
    ax: Axes,
    df: pl.DataFrame,
    species: list[str],
    total_label: str | None = None,
    *,
    rainbow: bool = False,
) -> None:
    """Plot Faradaic efficiency of each species plus the total if labelled."""
    species = [s for s in species if f"Faradaic Efficiency {s} / 1" in df.columns]
    lines = {_label(s): df[f"Faradaic Efficiency {s} / 1"] for s in species}
    if total_label:
        columns = [pl.col(f"Faradaic Efficiency {s} / 1") for s in _fe_species(df)]
        all_null = pl.all_horizontal(c.is_null() for c in columns)
        total = pl.when(all_null).then(None).otherwise(pl.sum_horizontal(columns))
        lines[total_label] = df.select(total).to_series()
    t = _minutes(df, df[TIME][0])
    for i, (label, fe) in enumerate(lines.items()):
        color = colormaps["rainbow"](i / len(lines)) if rainbow or len(lines) > len(COLORS) else COLORS[i]
        ax.plot(t, fe.to_numpy() * 100, marker="o", alpha=0.8, label=label, color=color)
    _style(ax, "FE / %")


def _style(ax: Axes, ylabel: str) -> None:
    ax.minorticks_on()
    ax.tick_params(which="both", direction="in")
    ax.set_ylabel(ylabel)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(loc="center left", bbox_to_anchor=(1.01, 0.5), fontsize=8)


def _minutes(df: pl.DataFrame, t0: float) -> np.ndarray:
    return (df[TIME].to_numpy() - t0) / 60


def _fe_species(df: pl.DataFrame) -> list[str]:
    return [s for s in COMPOSITION if f"Faradaic Efficiency {s} / 1" in df.columns]


def _label(species: str) -> str:
    """Subscript the digits of a formula for matplotlib, e.g. C2H4 -> C$_{2}$H$_{4}$."""
    return re.sub(r"(\d+)", r"$_{\1}$", species)
