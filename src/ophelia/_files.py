"""Shared file helper."""

from pathlib import Path


def visible_glob(folder: str | Path, pattern: str) -> list[Path]:
    """Return Path.glob skipping anything starting with '.' or Office's '~$' lock-file prefix."""
    folder = Path(folder)
    return [p for p in folder.glob(pattern) if not any(s.startswith((".", "~$")) for s in p.relative_to(folder).parts)]
