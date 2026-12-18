"""Finds the input files of each cell in an experiment folder."""

import re
from dataclasses import dataclass
from pathlib import Path

from ophelia._files import find_one_optional, name_reactor, name_reactors, visible_glob
from ophelia.readers import pressure

METADATA_PATTERNS = ("CatINFO*.xlsx", "CatINFO*.json", "ophelia_metadata.json", "*metadata.xlsx")


@dataclass(frozen=True)
class CellFiles:
    """Input files for one cell."""

    reactor: int | None
    folder: Path
    gc: Path
    flow: tuple[Path, ...]
    pressure: Path | None
    temperature: Path | None
    ec: tuple[Path, ...]
    lc: Path | None
    metadata: Path | None

    @property
    def flow_reactor(self) -> int | None:
        """Reactor number from the flow filenames if they all agree."""
        reactors = {name_reactor(path) for path in self.flow}
        return reactors.pop() if len(reactors) == 1 else None

    def paths(self, *, with_pressure: bool = True) -> list[Path]:
        """All input files, including the pressure log unless with_pressure is False."""
        pressure_files = [self.pressure, pressure.log_path(self.pressure)] if with_pressure and self.pressure else []
        files = [self.gc, *self.flow, *pressure_files, self.temperature, *self.ec, self.lc, self.metadata]
        return [f for f in files if f is not None]


def plan(folder: str | Path) -> list[CellFiles]:
    """Find input files for each cell.

    Cell data is either the folder itself, or U<n> subfolders.
    GC, flow, pressure, and temperature in the subfolder have priority, otherwise use the root files.
    """
    root = Path(folder)
    subfolders = [
        (int(m[1]), p) for p in visible_glob(root, "U*") if p.is_dir() and (m := re.fullmatch(r"U(\d+)", p.name))
    ]
    if not subfolders:
        return [_cell_files(root, None, root)]
    return [_cell_files(root, reactor, cell_folder) for reactor, cell_folder in sorted(subfolders)]


def _cell_files(root: Path, reactor: int | None, folder: Path) -> CellFiles:
    where = str(folder) if folder == root else f"{folder} or {root}"
    path_gc = _cell_or_root(root, folder, "*-GC.zip")
    if path_gc is None:
        msg = f"No file matching *-GC.zip in {where}"
        raise FileNotFoundError(msg)
    cycle = name_reactors(path_gc)
    if reactor is None:
        if len(cycle) > 1:
            msg = f"{path_gc.name} lists reactors {cycle} but {root} has no U<n> folders"
            raise FileNotFoundError(msg)
        reactor = cycle[0] if cycle else None
    elif cycle and reactor not in cycle:
        msg = f"{path_gc.name} has no injections for U{reactor}"
        raise ValueError(msg)

    paths_flow = sorted(visible_glob(folder, "*flow.csv")) or sorted(visible_glob(root, "*flow.csv"))
    if not paths_flow:
        msg = f"No file matching *flow.csv in {where}"
        raise FileNotFoundError(msg)

    return CellFiles(
        reactor=reactor,
        folder=folder,
        gc=path_gc,
        flow=tuple(paths_flow),
        pressure=_cell_or_root(root, folder, "*-pressure.csv", "*-pressure.txt"),
        temperature=_cell_or_root(root, folder, "*-temperature.csv"),
        ec=tuple(sorted(visible_glob(folder, "*.mpr"))),
        lc=find_one_optional(folder, "*LC-data.xlsx"),
        metadata=find_one_optional(folder, *METADATA_PATTERNS),
    )


def _cell_or_root(root: Path, folder: Path, *patterns: str) -> Path | None:
    """Return the file matching patterns in the cell folder, else in the root folder."""
    found = find_one_optional(folder, *patterns)
    if found is None and folder != root:
        found = find_one_optional(root, *patterns)
    return found
