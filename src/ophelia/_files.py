"""Shared file helper."""

import re
import zipfile
from pathlib import Path
from warnings import warn

from ophelia.errors import OpheliaWarning


def visible_glob(folder: str | Path, pattern: str) -> list[Path]:
    """Return Path.glob skipping anything starting with '.' or Office's '~$' lock-file prefix."""
    folder = Path(folder)
    return [p for p in folder.glob(pattern) if not any(s.startswith((".", "~$")) for s in p.relative_to(folder).parts)]


def _find_one(folder: Path, *patterns: str, required: bool = True) -> Path | None:
    """Return the first file matching patterns, in order of preference, warning if there are several."""
    matches = list(dict.fromkeys(p for pattern in patterns for p in sorted(visible_glob(folder, pattern))))
    if not matches:
        if required:
            msg = f"No file matching {', '.join(patterns)} in {folder}"
            raise FileNotFoundError(msg)
        return None
    if len(matches) > 1:
        warn(
            f"Found {len(matches)} files matching {', '.join(patterns)}, using {matches[0].name}",
            category=OpheliaWarning,
            stacklevel=2,
        )
    return matches[0]


def find_one(folder: Path, *patterns: str) -> Path:
    """Return the first file matching patterns, in order of preference, warning if there are several."""
    res = _find_one(folder, *patterns, required=True)
    assert isinstance(res, Path)  # noqa: S101 for type checking
    return res


def find_one_optional(folder: Path, *patterns: str) -> Path | None:
    """Return the first file matching patterns, in order of preference, None if no matches, or warn for several."""
    return _find_one(folder, *patterns, required=False)


def extract_zip(zip_path: Path, folder: Path) -> Path:
    """Extract zip_path into folder/<zip name>, returning its single top-level folder if it has one."""
    target = folder / zip_path.stem
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(target)
    children = [p for p in visible_glob(target, "*") if p.name != "__MACOSX"]
    return children[0] if len(children) == 1 and children[0].is_dir() else target


def zip_folder(folder: Path, zip_path: Path) -> Path:
    """Zip everything in folder into zip_path, with paths relative to folder."""
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(folder.rglob("*")):
            if file.is_file():
                zf.write(file, file.relative_to(folder))
    return zip_path


def name_reactors(file: Path) -> list[int]:
    """Reactor numbers in the filename's -U<n>- tags, e.g. collection-U1-U2-GC.zip -> [1, 2]."""
    return [int(n) for n in re.findall(r"-U(\d+)(?=-)", file.name)]


def name_reactor(file: Path) -> int | None:
    """Reactor number if the filename has exactly one -U<n>- tag, e.g. collection-U5-flow.csv -> 5."""
    tags = name_reactors(file)
    return tags[0] if len(tags) == 1 else None


def reactor_column(columns: list[str], pattern: str, reactor: int | None, name_hint: int | None = None) -> str:
    """Return the column matching pattern for reactor, falling back to the only match.

    Columns without a reactor number belong to reactor None.
    For single-reactor runs with several matches, name_hint (from the flow filename) picks the column.
    """
    found: dict[int | None, str] = {}
    for c in columns:
        if m := re.fullmatch(pattern, c):
            found[int(m.group(1)) if m.group(1) else None] = c
    if reactor in found:
        return found[reactor]
    if len(found) == 1:
        column = next(iter(found.values()))
        if reactor is not None:
            warn(f"No column for reactor {reactor}, using {column}", category=OpheliaWarning, stacklevel=3)
        elif name_hint is not None and name_hint not in found:
            warn(
                f"Flow filename says U{name_hint} but the only column is {column}. Mismatched column is used.",
                category=OpheliaWarning,
                stacklevel=3,
            )
        return column
    if reactor is None and name_hint in found:
        column = found[name_hint]
        warn(
            f"Found columns for several reactors {list(found.values())}, "
            f"using {column} from -U{name_hint}- in the flow filename",
            category=OpheliaWarning,
            stacklevel=3,
        )
        return column
    msg = f"Cannot pick a column for reactor {reactor} from {list(found.values())}"
    raise ValueError(msg)
