"""The Ophelia analysis pipeline."""

import re
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Literal
from warnings import warn

import polars as pl

from ophelia import calculate
from ophelia._files import extract_zip, find_one, find_one_optional, name_reactor, visible_glob, zip_folder
from ophelia.combine import add_resistance, cut_gc_times, interpolate_on_time
from ophelia.data import CellData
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

    # Find shared files
    path_gc = find_one(folder, "*-GC.zip")
    paths_flow = sorted(visible_glob(folder, "*flow.csv"))
    if not paths_flow:
        msg = f"No file matching *flow.csv in {folder}"
        raise FileNotFoundError(msg)
    path_pressure = find_one_optional(folder, "*-pressure.csv", "*-pressure.txt")
    path_temperature = find_one_optional(folder, "*-temperature.csv")

    # Read shared files
    df_gc = gc.read(path_gc)
    df_flow = flow.read(paths_flow)
    df_pressure = None
    if not path_pressure:
        warn("No pressure measurement file found.", stacklevel=2)
    else:
        try:
            df_pressure = pressure.read(path_pressure)
        except (OSError, ValueError, pl.exceptions.PolarsError) as e:
            warn(f"PRESSURE DATA LEFT OUT, could not read {path_pressure.name}: {e}", stacklevel=2)
            path_pressure = None
    if path_temperature:
        df_temperature = temperature.read(path_temperature)
    else:
        warn("No temperature measurement file found, fixed value from metadata will be used.", stacklevel=2)
        df_temperature = None

    # Reactor number from the flow filenames, if they all agree
    flow_reactors = {name_reactor(path) for path in paths_flow}
    name_hint = flow_reactors.pop() if len(flow_reactors) == 1 else None

    # Analyse each reactor
    gc_cycle = _gc_reactors(path_gc)
    results = {}
    for reactor, reactor_folder in _reactor_folders(folder, gc_cycle):
        # Get reactor-specific data
        paths_ec = sorted(visible_glob(reactor_folder, "*.mpr"))
        path_lc = find_one_optional(reactor_folder, "*LC-data.xlsx")
        path_metadata = find_one_optional(
            reactor_folder,
            "CatINFO*.xlsx",
            "CatINFO*.json",
            "ophelia_metadata.json",
            "*metadata.xlsx",
        )

        df_ec = ec.read(paths_ec)
        df_lc = lc.read(path_lc) if path_lc else None
        meta = metadata.read(path_metadata)
        name = meta.values["Name"] or (folder.name if reactor is None else f"{folder.name}-U{reactor}")

        # Get reactor-specific columns from shared dataframes
        df_pressure_single = pressure.select_reactor(df_pressure, reactor, name_hint)
        df_temperature_single = temperature.select_reactor(df_temperature, reactor, name_hint)

        # Run the analysis for one reactor
        data = analyse_reactor(
            df_ec=df_ec,
            df_gc=df_gc if reactor is None else df_gc[gc_cycle.index(reactor) :: len(gc_cycle)],
            df_flow=df_flow,
            df_pressure=df_pressure_single,
            df_temperature=df_temperature_single,
            df_lc=df_lc,
            meta=meta,
            reactor=reactor,
            name=name,
        )
        inputs = [path_gc, *paths_flow, path_pressure, path_temperature, *paths_ec, path_lc, path_metadata]
        if path_pressure:
            inputs.append(pressure.log_path(path_pressure))
        results[reactor or 0] = replace(data, inputs=tuple(p.relative_to(folder).as_posix() for p in inputs if p))
    return results


def _gc_reactors(gc_file: Path) -> list[int]:
    """Reactor numbers in a multiplexed GC filename, e.g. collection-U1-U2-GC.zip -> [1, 2]; [] if single."""
    return [int(n) for n in re.findall(r"-U(\d+)(?=-)", gc_file.name)]


def _reactor_folders(folder: Path, cycle: list[int]) -> list[tuple[int | None, Path]]:
    """Return (reactor, folder) pairs to analyse; one pair for the root folder if there are no U<n> folders."""
    present = [r for r in cycle if (folder / f"U{r}").is_dir()]
    if not present:
        if len(cycle) > 1:
            msg = f"GC file lists reactors {cycle} but {folder} has no U<n> folders"
            raise FileNotFoundError(msg)
        return [(cycle[0] if cycle else None, folder)]
    return [(r, folder / f"U{r}") for r in present]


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
    df_ec = ec.calc_charge(df_ec)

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
