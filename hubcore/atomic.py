import json
import os
import shutil
import uuid
from pathlib import Path


def _temporary_path(path):
    path = Path(path)
    return path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")


def write_bytes(path, payload, *, keep_last_good=False):
    """Durably replace *path* with payload from the same filesystem.

    The old file is copied to ``<name>.last-good`` before replacement when
    requested.  A uniquely named temporary makes concurrent writers harmless:
    the last complete replacement wins and partial files are never published.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _temporary_path(path)
    try:
        with open(tmp, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        if keep_last_good and path.exists():
            backup = path.with_name(path.name + ".last-good")
            backup_tmp = _temporary_path(backup)
            try:
                shutil.copy2(path, backup_tmp)
                os.replace(backup_tmp, backup)
            finally:
                if backup_tmp.exists():
                    backup_tmp.unlink()
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_text(path, text, *, encoding="utf-8", keep_last_good=False):
    write_bytes(path, text.encode(encoding), keep_last_good=keep_last_good)


def write_json(path, value, *, indent=2, keep_last_good=False):
    payload = json.dumps(value, indent=indent, ensure_ascii=False) + "\n"
    if keep_last_good and Path(path).exists():
        # Never replace a known-good JSON recovery copy with corrupt input.
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                json.load(f)
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            keep_last_good = False
    write_text(path, payload, keep_last_good=keep_last_good)


def load_json(path, default=None, *, use_last_good=False):
    path = Path(path)
    candidates = [path]
    if use_last_good:
        candidates.append(path.with_name(path.name + ".last-good"))
    for candidate in candidates:
        if not candidate.exists():
            continue
        try:
            with open(candidate, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            continue
    return default
