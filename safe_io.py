"""Durable local writes. Callers serialize read/modify/write transactions."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path

log = logging.getLogger(__name__)


class InvalidStore(OSError):
    """Existing data is unreadable. Never turn this into an empty write."""


def retry_locked(operation, *args, attempts=6, **kwargs):
    """Retry only temporary Windows sharing/lock violations and permission errors."""
    for attempt in range(attempts):
        try:
            return operation(*args, **kwargs)
        except OSError as exc:
            if attempt == attempts - 1 or (
                not isinstance(exc, PermissionError) and getattr(exc, "winerror", None) not in (32, 33)
            ):
                raise
            time.sleep(0.05 * (attempt + 1))


def atomic_bytes(path: Path, payload: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    # A unique file alongside the destination avoids name collisions, including across processes.
    fd, tmp = retry_locked(tempfile.mkstemp, prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        retry_locked(os.replace, tmp, path)
    finally:
        try:
            Path(tmp).unlink(missing_ok=True)
        except OSError:
            log.warning("Could not clean up temporary file for %s", path.name)


def atomic_text(path: Path, value: str):
    atomic_bytes(path, value.encode("utf-8"))


def atomic_json(path: Path, value, *, indent=1):
    atomic_text(path, json.dumps(value, ensure_ascii=False, allow_nan=False, indent=indent) + "\n")


def read_text(path: Path) -> str:
    return retry_locked(path.read_text, encoding="utf-8-sig")


def _parse(text, validate):
    value = json.loads(text)
    if not validate(value):
        raise ValueError("Unexpected structure")
    return value


def load_json(path: Path, default, validate, *, backup: Path | None = None):
    """Use defaults only for a new store. A lock is not evidence of corruption."""
    damaged = False
    for candidate in (path, backup):
        if candidate is None:
            continue
        try:
            value = _parse(read_text(candidate), validate)
        except FileNotFoundError:
            continue
        except (ValueError, TypeError, KeyError, RecursionError):
            damaged = True
            log.warning("Invalid content in %s", candidate.name)
            continue
        if candidate != path:
            log.warning("Recovered %s from %s", path.name, candidate.name)
        return value
    if damaged:
        raise InvalidStore(f"Cannot recover {path.name}")
    return default


def commit_json(path: Path, value, validate, *, backup: Path, indent=1):
    """Publish a validated store. Never rotate a broken primary over a good backup."""
    if not validate(value):
        raise InvalidStore(f"Refusing invalid data for {path.name}")
    try:
        old = read_text(path)
        _parse(old, validate)
    except FileNotFoundError:
        pass
    except (ValueError, TypeError, KeyError, RecursionError):
        # load_json normally checked this under the same lock. Recheck for external changes.
        if load_json(backup, None, validate) is None:
            raise InvalidStore(f"No valid backup for {path.name}") from None
    else:
        atomic_text(backup, old)
    atomic_json(path, value, indent=indent)
