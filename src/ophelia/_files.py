"""Shared file helper."""

from pathlib import Path


def visible_glob(folder: Path, pattern: str) -> list[Path]:
    """Return Path.glob skipping hidden files starting with '.'."""
    return [p for p in folder.glob(pattern) if not p.name.startswith(".")]
