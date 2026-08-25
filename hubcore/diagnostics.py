import contextlib
import io
import json
import os
import platform
import sys
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

from . import config, operations, status


SENSITIVE_KEYS = ("password", "secret", "token", "credential", "api_key", "apikey")


def _sanitize(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if any(marker in str(key).lower() for marker in SENSITIVE_KEYS):
                result[key] = "<redacted>"
            else:
                result[key] = _sanitize(item)
        return result
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


def create_bundle(destination, *, include_logs=False):
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.partial")
    doctor_output = io.StringIO()
    with contextlib.redirect_stdout(doctor_output):
        doctor_rc = status.doctor()
    metadata = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "platform": platform.platform(),
        "python": sys.version,
        "executable": sys.executable,
        "hub_root": str(config.HUB_ROOT),
        "doctor_exit_code": doctor_rc,
    }
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("metadata.json", json.dumps(metadata, indent=2))
            z.writestr("config.sanitized.json", json.dumps(
                _sanitize(config.load_raw()), indent=2, ensure_ascii=False
            ))
            z.writestr("doctor.txt", doctor_output.getvalue())
            z.writestr("operations.json", json.dumps(
                operations.recent(100), indent=2, ensure_ascii=False
            ))
            if include_logs:
                hub_log = config.DATA_DIR / "hub.log"
                if hub_log.exists():
                    # Log inclusion is explicit because health filenames can be private.
                    z.write(hub_log, "hub.log")
        with zipfile.ZipFile(tmp, "r") as z:
            bad = z.testzip()
            if bad:
                raise RuntimeError(f"Diagnostic bundle CRC failure: {bad}")
        os.replace(tmp, destination)
        print(f"[hub] Diagnostic bundle -> {destination}")
        if not include_logs:
            print("[hub] Private activity logs were excluded (use --include-logs to opt in).")
        return 0
    except Exception as exc:
        print(f"[hub] DIAGNOSTICS FAILED: {exc}")
        return 1
    finally:
        if tmp.exists():
            tmp.unlink()
