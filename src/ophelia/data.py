"""Dataclass for cell data."""

from dataclasses import dataclass

import polars as pl

from ophelia.readers.metadata import Metadata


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
