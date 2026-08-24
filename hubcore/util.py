import hashlib
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import config


def state_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "state.json"


def load_state():
    p = state_path()
    if p.exists():
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(state):
    p = state_path()
    with open(p, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def record(section, name):
    state = load_state()
    state.setdefault(section, {})[name] = datetime.now().isoformat(timespec="seconds")
    save_state(state)


def last_record(section, name):
    raw = load_state().get(section, {}).get(name)
    return datetime.fromisoformat(raw) if raw else None


def run(cmd, cwd=None, shell=None):
    if isinstance(cmd, str):
        print(f"[hub] $ {cmd}", flush=True)
        result = subprocess.run(
            cmd,
            shell=True if shell is None else shell,
            cwd=str(cwd) if cwd else None,
            stdin=subprocess.DEVNULL,
        )
    else:
        print(f"[hub] $ {' '.join(str(c) for c in cmd)}", flush=True)
        result = subprocess.run(
            [str(c) for c in cmd],
            shell=False if shell is None else shell,
            cwd=str(cwd) if cwd else None,
            stdin=subprocess.DEVNULL,
        )
    try:
        import sys
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    return result.returncode



def capture(cmd, cwd=None):
    try:
        out = subprocess.run(
            [str(c) for c in cmd], cwd=str(cwd) if cwd else None,
            capture_output=True, text=True, timeout=20,
        )
        return out.stdout.strip()
    except (subprocess.TimeoutExpired, OSError):
        return ""


def git_info(path):
    path = Path(path)
    if not (path / ".git").exists():
        return None
    branch = capture(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=path)
    commit_date = capture(["git", "log", "-1", "--format=%cs"], cwd=path)
    dirty = capture(["git", "status", "--porcelain"], cwd=path)
    return {
        "branch": branch or "?",
        "commit_date": commit_date or "?",
        "dirty": len(dirty.splitlines()) if dirty else 0,
    }


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def file_signature(path):
    st = Path(path).stat()
    return f"{st.st_size}:{st.st_mtime_ns}"


def human_size(num):
    size = float(num or 0)
    unit = "B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            break
        size /= 1024
    if unit == "B":
        return f"{int(size)} B"
    return f"{size:.1f} {unit}"


def human_age(dt):
    if dt is None:
        return "never"
    seconds = int((datetime.now() - dt).total_seconds())
    if seconds < 0:
        seconds = 0
    for unit, div in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= div:
            return f"{seconds // div}{unit} ago"
    return "just now"


def timestamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def log_line(message):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    line = f"{datetime.now().isoformat(timespec='seconds')} {message}"
    print(line)
    with open(config.DATA_DIR / "hub.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def sleep(seconds):
    time.sleep(seconds)
