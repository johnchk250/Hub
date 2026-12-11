import re
import subprocess
import sys
from pathlib import Path

from . import config


def _safe_name(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", str(name or "")):
        raise ValueError("Routine names used for schedules may contain letters, digits, - and _ only.")
    if name not in config.load().get("routines", {}):
        raise ValueError(f"Unknown routine: {name}")
    return name


def _task_name(name):
    return f"Hub-Routine-{name}"


def install(name, at_time):
    name = _safe_name(name)
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(at_time or "")):
        raise ValueError("Schedule time must use 24-hour HH:MM format.")
    python = str(Path(sys.executable))
    hub_py = str(config.HUB_ROOT / "hub.py")
    action = f'"{python}" -u "{hub_py}" routine "{name}"'
    cmd = [
        "schtasks", "/Create", "/F", "/TN", _task_name(name),
        "/TR", action, "/SC", "DAILY", "/ST", at_time,
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode == 0:
        print(f"[hub] Scheduled routine {name} daily at {at_time}.")
    else:
        print(f"[hub] Schedule install failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.returncode


def remove(name):
    name = _safe_name(name)
    result = subprocess.run(
        ["schtasks", "/Delete", "/F", "/TN", _task_name(name)],
        capture_output=True, text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode == 0:
        print(f"[hub] Removed schedule for {name}.")
    else:
        print(f"[hub] Schedule removal failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.returncode


def list_schedules():
    result = subprocess.run(
        ["schtasks", "/Query", "/FO", "CSV", "/V"],
        capture_output=True, text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        print(f"[hub] Schedule query failed: {result.stderr.strip()}")
        return result.returncode
    lines = [line for line in result.stdout.splitlines()
             if "Hub-Routine-" in line]
    if not lines:
        print("No Hub routine schedules installed.")
    else:
        for line in lines:
            print(line)
    return 0
