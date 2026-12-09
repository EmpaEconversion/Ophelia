"""The Ophelia analysis pipeline."""

import json
import re
from pathlib import Path
from warnings import warn

import polars as pl

from ophelia import calculate
from ophelia._files import find_one, find_one_optional, visible_glob
from ophelia.combine import cut_gc_times, interpolate_on_time
from ophelia.data import CellData
from ophelia.output import write_xlsx
from ophelia.readers import ec, flow, gc, lc, metadata, pressure, temperature


def analyse(folder: Path, output_folder: Path = Path("./output")) -> dict[int, CellData]:
    """Analyse a folder."""
    # Find shared files
    path_gc = find_one(folder, "*-GC.zip")
    path_flow = find_one(folder, "*flow.csv")
    path_pressure = find_one_optional(folder, "*-pressure.csv", "*-pressure.txt")
    path_temperature = find_one_optional(folder, "*-temperature.csv")

    # Read shared files
    df_gc = gc.read(path_gc)
    df_flow = flow.read(path_flow)
    if path_pressure:
        df_pressure = pressure.read(path_pressure)
    else:
        warn("No pressure measurement file found.", stacklevel=2)
        df_pressure = None
    if path_temperature:
        df_temperature = temperature.read(path_temperature)
    else:
        warn("No temperature measurement file found, fixed value from metadata will be used.", stacklevel=2)
        df_temperature = None

    # Analyse each reactor
    gc_cycle = _gc_reactors(path_gc)
    results = {}
    for reactor, reactor_folder in _reactor_folders(folder, gc_cycle):
        # Get reactor-specific data
        paths_ec = sorted(visible_glob(reactor_folder, "*.mpr"))
        path_lc = find_one_optional(reactor_folder, "*LC-data.xlsx")
        path_metadata = find_one_optional(reactor_folder, "CatINFO*.xlsx", "*metadata.xlsx")

        df_ec = ec.read(paths_ec)
        df_lc = lc.read(path_lc) if path_lc else None
        meta = metadata.read(path_metadata)
        name = meta.name or (folder.name if reactor is None else f"{folder.name}-U{reactor}")

        # Get reactor-specific columns from shared dataframes
        df_pressure_single = pressure.select_reactor(df_pressure, reactor)
        df_temperature_single = temperature.select_reactor(df_temperature, reactor)

        # Run the analysis for one reactor
        data = analyse_reactor(
            df_ec=df_ec,
            df_gc=df_gc if reactor is None else df_gc[gc_cycle.index(reactor) :: len(gc_cycle)],
            df_flow=df_flow,
            df_pressure=df_pressure_single,
            df_temperature=df_temperature_single,
            df_lc=df_lc,
            meta=meta,
            output_path=output_folder / f"U{reactor}" if reactor else output_folder,
            reactor=reactor,
            name=name,
        )
        results[reactor or 0] = data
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
    output_path: Path | None = None,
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
    df_gc = interpolate_on_time(
        df_gc,
        df_ec.drop("Frequency / Hz", "Real Impedance / ohm", "Imaginary Impedance / ohm", strict=False),
        df_resistance,
        df_flow,
        df_pressure,
        df_temperature,
    )

    # Calculate new quantities
    df_gc = calculate.ensure_temperature(df_gc, meta)
    df_gc = calculate.inlet_rate(df_gc, meta)
    df_gc = calculate.molar_rates(df_gc)
    df_gc = calculate.faradaic_efficiency(df_gc, meta)
    df_gc = calculate.corrected_erhe(df_gc, meta)

    # If LC exists, do similar thing
    if df_lc is not None:
        # Interpolate everything onto LC times
        df_lc = interpolate_on_time(
            df_lc,
            df_ec.drop("Frequency / Hz", "Real Impedance / ohm", "Imaginary Impedance / ohm", strict=False),
            df_resistance,
            df_flow,
            df_pressure,
            df_temperature,
        )

        # Calculate new quantities
        df_lc = calculate.ensure_temperature(df_lc, meta)
        df_lc = calculate.inlet_rate(df_lc, meta)
        df_lc = calculate.lc_rates(df_lc, meta)
        df_lc = calculate.faradaic_efficiency(
            df_lc, meta, rate="Production Rate {} / mol/s", current="Average Current / A"
        )
        df_lc = calculate.conversion(df_lc)
        df_lc = calculate.corrected_erhe(df_lc, meta)

    if output_path:
        output_path.mkdir(parents=True, exist_ok=True)
        df_ec.write_parquet(output_path / "ec.cdf.parquet")
        df_gc.write_parquet(output_path / "gc.cdf.parquet")
        write_xlsx(df_gc, output_path / "GCdata.xlsx", meta)
        if df_lc is not None:
            df_lc.write_parquet(output_path / "lc.cdf.parquet")
            write_xlsx(df_lc, output_path / "LCdata.xlsx", meta)
        if meta.jsonld:
            file = output_path / "CatINFO_metadata.json"
            with file.open("w", encoding="utf-8") as f:
                json.dump(meta.jsonld, f, indent=4)

    return CellData(
        name=name or meta.name or "unknown",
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
