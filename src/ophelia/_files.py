"""Shared file helper."""

from pathlib import Path

_SKIP_PREFIXES = (".", "~$")


def _is_visible(path: Path, folder: Path) -> bool:
    """Return False if path, or any folder between it and folder, is hidden or an Office '~$' lock file."""
    return not any(part.startswith(_SKIP_PREFIXES) for part in path.relative_to(folder).parts)


def visible_glob(folder: str | Path, pattern: str) -> list[Path]:
    """Return Path.glob skipping hidden files starting with '.' and Office '~$' lock files."""
    folder = Path(folder)
    return [p for p in folder.glob(pattern) if _is_visible(p, folder)]


def visible_rglob(folder: str | Path, pattern: str) -> list[Path]:
    """Return Path.rglob skipping hidden files and folders starting with '.' and Office '~$' lock files."""
    folder = Path(folder)
    return [p for p in folder.rglob(pattern) if _is_visible(p, folder)]
