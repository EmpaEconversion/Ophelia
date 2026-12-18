"""Reads gas chromatography into a dataframe."""

import zipfile
from datetime import datetime
from pathlib import Path
from warnings import warn

import msgspec
import polars as pl

from ophelia._files import name_reactors
from ophelia.dicts import PREF_NAMES
from ophelia.errors import OpheliaWarning


# Layout of a .fusion-data JSON
# JSON load reads everything, but there's a lot of GC data we don't need
# msgspec can skips fields not listed (e.g. chromatograms)
class _Peak(msgspec.Struct):
    label: str | None = None
    concentration: float | None = None


class _Analysis(msgspec.Struct):
    peaks: list[_Peak] = []


class _Detector(msgspec.Struct):
    analysis: _Analysis = msgspec.field(default_factory=_Analysis)


class _Run(msgspec.Struct):
    timestamp: str = msgspec.field(name="runTimeStamp")
    detectors: dict[str, _Detector]


_DECODER = msgspec.json.Decoder(_Run)


def read(file: Path) -> pl.DataFrame:
    """Read GCzip data, just getting times and concentrations."""
    with zipfile.ZipFile(file) as zf:
        filenames = sorted(n for n in zf.namelist() if n.endswith(".fusion-data"))
        rows = [_read_json(zf, name) for name in filenames]
    df = pl.from_dicts(rows, infer_schema_length=None)
    labels = [s for s in PREF_NAMES if s in df]
    if unknown := set(df.columns) - set(PREF_NAMES) - {"Unix Time / s"}:
        warn(f"Ignoring GC species not in PREF_NAMES: {sorted(unknown)}", category=OpheliaWarning, stacklevel=2)
    return df.select(
        "Unix Time / s",
        *[
            (pl.col(s).cast(pl.Float64) / 100).alias(f"Outlet Mole Fraction {PREF_NAMES[s]} / 1")
            for s in sorted(labels)
        ],
    ).sort("Unix Time / s")


def select_reactor(df: pl.DataFrame, file: Path, reactor: int | None) -> pl.DataFrame:
    """Get one reactor's injections based on the filename.

    E.g. -U1-U2-U3- in the filename, selecting U2 would be taking [1 :: 3].
    """
    # TODO: Can this be changed to use valcoPosition? Or at least validated with it?
    cycle = name_reactors(file)
    if len(cycle) < 2 or reactor is None:
        return df
    return df[cycle.index(reactor) :: len(cycle)]


def _read_json(zf: zipfile.ZipFile, name: str) -> dict:
    run = _DECODER.decode(zf.read(name))
    row = {"Unix Time / s": datetime.fromisoformat(run.timestamp).timestamp()}
    for detector in sorted(run.detectors):
        for peak in run.detectors[detector].analysis.peaks:
            if peak.label is not None:
                row[peak.label] = peak.concentration
    return row
