"""Crash-safe JSON persistence helpers."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any


def read_json_with_backup(path: str | Path) -> dict[str, Any]:
    """Read a JSON object, falling back to ``<path>.bak`` if it is corrupt."""

    target = Path(path)
    for candidate in (target, target.with_name(target.name + ".bak")):
        if not candidate.exists():
            continue
        try:
            with candidate.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            continue
    return {}


def write_json_atomically(path: str | Path, data: dict[str, Any]) -> None:
    """Write JSON via a same-directory temp file and atomic replace.

    The previous valid file is copied to ``<path>.bak`` first.  The temp file
    is flushed and fsynced before replacement so a crash cannot leave a
    truncated primary config behind.
    """

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = target.with_name(target.name + ".bak")

    if target.exists():
        try:
            with target.open("r", encoding="utf-8") as handle:
                json.load(handle)
        except (OSError, ValueError):
            pass
        else:
            shutil.copyfile(target, backup)

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            temp_path.chmod(0o600)
        except OSError:
            pass
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)

    # Best-effort directory fsync (not available on every platform).
    try:
        dir_fd = os.open(target.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)
