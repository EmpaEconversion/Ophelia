"""The Ophelia analysis pipeline."""

import tempfile
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Literal
from warnings import warn

import polars as pl

from ophelia import calculate
from ophelia._files import extract_zip, zip_folder
from ophelia.combine import add_resistance, cut_gc_times, interpolate_on_time
from ophelia.data import CellData
from ophelia.errors import OpheliaWarning
from ophelia.plan import plan
from ophelia.readers import ec, flow, gc, lc, metadata, pressure, temperature


def analyse(path: str | Path, *, save: Literal["folder", "zip"] | None = None) -> dict[int, CellData]:
    """Analyse every cell in an experiment folder or zip.

    Args:
        path: Experiment folder or zip
        save: None saves nothing.
            "folder" writes results to <path>/output or <zip name>-output,
            with U<n> subfolders for multiplex.
            "zip" writes a zip per cell in the same place, output.zip, or
            <zip name>-output.zip, with -U<n> added for multiplex.

    Returns:
        The results for each cell, keyed by reactor number (0 if not multiplexed).

    """
    path = Path(path)
    if save not in {None, "folder", "zip"}:
        msg = f"save should be None, 'folder' or 'zip', not {save!r}"
        raise ValueError(msg)
    is_zip = path.suffix.lower() == ".zip"
    output = path.with_name(f"{path.stem}-output") if is_zip else path / "output"
    with tempfile.TemporaryDirectory() as tmp:
        results = _analyse_folder(extract_zip(path, Path(tmp) / "input") if is_zip else path)
        for data in results.values():
            if save == "folder":
                data.save(output / f"U{data.reactor}" if data.reactor else output)
            elif save == "zip":
                name = f"{output.name}-U{data.reactor}" if data.reactor else output.name
                data.save(Path(tmp) / "output" / name)
                zip_folder(Path(tmp) / "output" / name, output.with_name(f"{name}.zip"))
    return results


def _analyse_folder(folder: str | Path) -> dict[int, CellData]:
    folder = Path(folder)
    cells = plan(folder)

    # Cache dfs shared between cells
    read_gc = cache(gc.read)
    read_flow = cache(flow.read)
    read_pressure = cache(_read_pressure)
    read_temperature = cache(_read_temperature)

    results = {}
    for cell in cells:
        df_gc = gc.select_reactor(read_gc(cell.gc), cell.gc, cell.reactor)
        df_pressure = read_pressure(cell.pressure)
        df_temperature = read_temperature(cell.temperature)
        df_ec = ec.read(list(cell.ec))
        df_lc = lc.read(cell.lc) if cell.lc else None
        meta = metadata.read(cell.metadata)
        name = meta.values["Name"] or (folder.name if cell.reactor is None else f"{folder.name}-U{cell.reactor}")

        data = analyse_reactor(
            df_ec=df_ec,
            df_gc=df_gc,
            df_flow=read_flow(cell.flow),
            df_pressure=pressure.select_reactor(df_pressure, cell.reactor, cell.flow_reactor),
            df_temperature=temperature.select_reactor(df_temperature, cell.reactor, cell.flow_reactor),
            df_lc=df_lc,
            meta=meta,
            reactor=cell.reactor,
            name=name,
        )
        inputs = cell.paths(with_pressure=df_pressure is not None)
        results[cell.reactor or 0] = replace(data, inputs=tuple(p.relative_to(folder).as_posix() for p in inputs))
    return results


def _read_pressure(path: Path | None) -> pl.DataFrame | None:
    """Read the pressure file, or warn and return None if it is missing or unreadable."""
    if path is None:
        warn("No pressure measurement file found.", category=OpheliaWarning, stacklevel=2)
        return None
    try:
        return pressure.read(path)
    except (OSError, ValueError, pl.exceptions.PolarsError) as e:
        warn(f"PRESSURE DATA LEFT OUT, could not read {path.name}: {e}", category=OpheliaWarning, stacklevel=2)
        return None


def _read_temperature(path: Path | None) -> pl.DataFrame | None:
    """Read the temperature file, or warn and return None if it is missing."""
    if path is None:
        warn(
            "No temperature measurement file found, fixed value from metadata will be used.",
            category=OpheliaWarning,
            stacklevel=2,
        )
        return None
    return temperature.read(path)


def analyse_reactor(
    df_ec: pl.DataFrame,
    df_gc: pl.DataFrame,
    df_flow: pl.DataFrame,
    df_pressure: pl.DataFrame | None,
    df_temperature: pl.DataFrame | None,
    df_lc: pl.DataFrame | None,
    meta: metadata.Metadata,
    reactor: int | None = None,
    name: str | None = None,
) -> CellData:
    """Analyse data for a single reactor."""
    # Remove the flow near GC injections
    # TODO: why did DryCal and Custom logger do this differently? Using Custom Logger values at the moment.
    df_flow = cut_gc_times(df_gc, df_flow, keep=(120, 270))

    # EIS resistances
    df_resistance = ec.get_eis_resistances(df_ec)
    df_ec = ec.calc_charge(df_ec.drop("Loop Start", strict=False))

    # Interpolate everything onto GC times
    df_ec_interp = df_ec.drop("Frequency / Hz", "Real Impedance / ohm", "Imaginary Impedance / ohm", strict=False)
    df_gc = interpolate_on_time(df_gc, df_ec_interp)
    df_gc = add_resistance(df_gc, df_resistance)
    df_gc = interpolate_on_time(df_gc, df_flow, df_pressure, df_temperature)

    # Calculate new quantities
    df_gc = calculate.ensure_temperature(df_gc, meta)
    df_gc = calculate.inlet_rate(df_gc, meta)
    calculate.check_feed(df_gc, meta)
    df_gc = calculate.molar_rates(df_gc)
    df_gc = calculate.faradaic_efficiency(df_gc, meta)
    df_gc = calculate.corrected_erhe(df_gc, meta)

    # If LC exists, do similar thing
    if df_lc is not None:
        # Interpolate everything onto LC times
        df_lc = interpolate_on_time(df_lc, df_ec_interp)
        df_lc = add_resistance(df_lc, df_resistance)
        df_lc = interpolate_on_time(df_lc, df_flow, df_pressure, df_temperature)

        # Calculate new quantities
        df_lc = calculate.ensure_temperature(df_lc, meta)
        df_lc = calculate.inlet_rate(df_lc, meta)
        df_lc = calculate.lc_rates(df_lc, meta)
        df_lc = calculate.faradaic_efficiency(
            df_lc, meta, rate="Production Rate {} / mol/s", current="Average Current / A"
        )
        df_lc = calculate.conversion(df_lc, feed=meta.values["Feed"])
        df_lc = calculate.corrected_erhe(df_lc, meta)

    return CellData(
        name=name or meta.values["Name"] or "unknown",
        reactor=reactor,
        meta=meta,
        ec=df_ec,
        gc=df_gc,
        flow=df_flow,
        lc=df_lc,
        resistance=df_resistance,
        pressure=df_pressure,
        temperature=df_temperature,
    )
