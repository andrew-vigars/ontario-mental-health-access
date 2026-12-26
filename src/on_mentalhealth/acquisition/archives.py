"""Validated, selective ZIP extraction based on GeoCANOE's acquisition patterns."""
from __future__ import annotations

import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath


def select_members(archive: zipfile.ZipFile, required: list[str], optional: list[str] | None = None):
    """Reject unsafe paths and ambiguous selected basenames before extraction."""
    wanted = set(required) | set(optional or [])
    selected = {}
    for member in archive.infolist():
        name = member.filename.replace("\\", "/")
        posix = PurePosixPath(name)
        windows = PureWindowsPath(member.filename)
        if posix.is_absolute() or windows.drive or ".." in posix.parts or stat.S_ISLNK(member.external_attr >> 16):
            raise ValueError(f"Unsafe archive member: {member.filename!r}")
        if member.is_dir() or posix.name not in wanted:
            continue
        if posix.name in selected:
            raise ValueError(f"Ambiguous archive member: {posix.name}")
        selected[posix.name] = member
    missing = set(required) - set(selected)
    if missing:
        raise ValueError(f"Missing archive members: {sorted(missing)}")
    return selected


def extract_selected(archive_path: Path, destination: Path,
                     required: list[str], optional: list[str] | None = None) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        members = select_members(archive, required, optional)
        outputs = []
        for name, member in members.items():
            target = destination / name
            with archive.open(member) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
            if target.stat().st_size != member.file_size:
                raise OSError(f"Incomplete archive member: {name}")
            outputs.append(target)
    return outputs
