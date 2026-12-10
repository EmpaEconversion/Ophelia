"""Dataclass for cell data."""

import json
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Self

import polars as pl

from ophelia._files import extract_zip
from ophelia.output import write_xlsx
from ophelia.readers.metadata import Metadata

TABLES = ("ec", "gc", "lc", "flow", "resistance", "pressure", "temperature")


@dataclass(frozen=True)
class CellData:
    """All data for one cell/reactor, after analysis."""

    name: str
    reactor: int | None
    meta: Metadata
    ec: pl.DataFrame
    gc: pl.DataFrame
    flow: pl.DataFrame
    lc: pl.DataFrame | None = None
    resistance: pl.DataFrame | None = None
    pressure: pl.DataFrame | None = None
    temperature: pl.DataFrame | None = None
    inputs: tuple[str, ...] = ()  # input files used, relative to the experiment folder

    def save(self, folder: Path) -> None:
        """Write every table as parquet, GC and LC also as xlsx, the metadata used, and the CatINFO JSON-LD."""
        folder.mkdir(parents=True, exist_ok=True)
        for table in TABLES:
            if (df := getattr(self, table)) is not None:
                df.write_parquet(folder / f"{table}.cdf.parquet")
        write_xlsx(self.gc, folder / "GCdata.xlsx", self.meta)
        if self.lc is not None:
            write_xlsx(self.lc, folder / "LCdata.xlsx", self.meta)
        info = {
            "ophelia_version": version("ophelia"),
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "name": self.name,
            "reactor": self.reactor,
            "inputs": self.inputs,
            "meta": {"name": self.meta.name, "values": self.meta.values, "sources": self.meta.sources},
        }
        (folder / "ophelia_metadata.json").write_text(json.dumps(info, indent=4), encoding="utf-8")
        if self.meta.jsonld:
            (folder / "CatINFO_metadata.json").write_text(json.dumps(self.meta.jsonld, indent=4), encoding="utf-8")

    @classmethod
    def load(cls, folder: Path) -> Self:
        """Read a folder written by save."""
        info = json.loads((folder / "ophelia_metadata.json").read_text(encoding="utf-8"))
        jsonld_file = folder / "CatINFO_metadata.json"
        jsonld = json.loads(jsonld_file.read_text(encoding="utf-8")) if jsonld_file.exists() else None
        tables = {t: pl.read_parquet(p) for t in TABLES if (p := folder / f"{t}.cdf.parquet").exists()}
        return cls(
            name=info["name"],
            reactor=info["reactor"],
            meta=Metadata(**info["meta"], jsonld=jsonld),
            inputs=tuple(info["inputs"]),
            **tables,
        )


def load(path: Path) -> dict[int, CellData]:
    """Load every cell saved in an output folder or zip, keyed by reactor number (0 if single)."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = extract_zip(path, Path(tmp)) if path.suffix.lower() == ".zip" else path
        cells = [CellData.load(file.parent) for file in sorted(folder.rglob("ophelia_metadata.json"))]
    return {cell.reactor or 0: cell for cell in cells}
