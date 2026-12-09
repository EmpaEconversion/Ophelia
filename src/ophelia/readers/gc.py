"""Reads gas chromatography into a dataframe."""

import json
import zipfile
from datetime import datetime
from pathlib import Path
from warnings import warn

import polars as pl

from ophelia.dicts import PREF_NAMES


def read(file: Path) -> pl.DataFrame:
    """Read GCzip data, just getting times and concentrations."""
    # TODO: Move these changes to upstream yadg extract
    with zipfile.ZipFile(file) as zf:
        filenames = sorted(n for n in zf.namelist() if n.endswith(".fusion-data"))
        rows = [_read_json(zf, name) for name in filenames]
    df = pl.from_dicts(rows, infer_schema_length=None)
    labels = [s for s in PREF_NAMES if s in df]
    if unknown := set(df.columns) - set(PREF_NAMES) - {"Unix Time / s"}:
        warn(f"Ignoring GC species not in PREF_NAMES: {sorted(unknown)}", stacklevel=2)
    return df.select(
        "Unix Time / s",
        *[
            (pl.col(s).cast(pl.Float64) / 100).alias(f"Outlet Mole Fraction {PREF_NAMES[s]} / 1")
            for s in sorted(labels)
        ],
    ).sort("Unix Time / s")


def _read_json(zf: zipfile.ZipFile, name: str) -> dict:
    doc = json.loads(zf.read(name))
    row = {"Unix Time / s": datetime.fromisoformat(doc["runTimeStamp"]).timestamp()}
    for detector in sorted(doc["detectors"]):
        for peak in doc["detectors"][detector].get("analysis", {}).get("peaks", []):
            if "label" in peak:
                row[peak["label"]] = peak.get("concentration")
    return row
