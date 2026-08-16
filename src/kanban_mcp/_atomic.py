"""Atomic file writes: temp file in the same directory + os.replace.

Readers only ever see the old complete file or the new complete file — never a
half-written one (OS primitive = rename/replace on the same filesystem). Temp
names are writer-unique (pid + random suffix), so concurrent writers never
collide on a .tmp file.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def atomic_write_text(path: str | Path, text: str, *, encoding: str = "utf-8") -> None:
    """Atomically write text: unique temp file in the same dir, then os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:  # noqa: BLE001 - atomic write failed; clean up tmp and propagate
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: str | Path, obj: Any, *, indent: int = 2) -> None:
    """Atomically write a JSON document."""
    atomic_write_text(path, json.dumps(obj, indent=indent, ensure_ascii=False))
