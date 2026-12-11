import hashlib
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import atomic, config


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _hidden_flags(force=False):
    if not _NO_WINDOW:
        return 0
    if force:
        return _NO_WINDOW
    import sys
    # Under pythonw.exe (resident desktop shell / watcher), stdout has no console
    # so any child process without CREATE_NO_WINDOW flashes a black console window.
    if sys.stdout is None or "pythonw" in str(sys.executable).lower():
        return _NO_WINDOW
    return 0
def state_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "state.json"


def load_state():
    p = state_path()
    value = atomic.load_json(p, default={}, use_last_good=True)
    return value if isinstance(value, dict) else {}


def save_state(state):
    p = state_path()
    atomic.write_json(p, state, keep_last_good=True)


def record(section, name):
    state = load_state()
    state.setdefault(section, {})[name] = datetime.now().isoformat(timespec="seconds")
    save_state(state)


def last_record(section, name):
    raw = load_state().get(section, {}).get(name)
    return datetime.fromisoformat(raw) if raw else None


def run(cmd, cwd=None, shell=None, timeout=None, env=None, operation_id=None):
    run_env = None
    if env:
        import os
        run_env = os.environ.copy()
        run_env.update({str(k): str(v) for k, v in env.items()})
    from . import operations as _ops
    if isinstance(cmd, str):
        cmd_display = cmd
        use_shell = True if shell is None else shell
        popen_cmd = cmd
    else:
        popen_cmd = [str(c) for c in cmd]
        cmd_display = " ".join(popen_cmd)
        use_shell = False if shell is None else shell

    header = f"[hub] $ {cmd_display}"
    print(header, flush=True)
    if operation_id:
        _ops.append_log(operation_id, header)

    try:
        if not operation_id:
            result = subprocess.run(
                popen_cmd,
                shell=use_shell,
                cwd=str(cwd) if cwd else None,
                stdin=subprocess.DEVNULL,
                timeout=timeout,
                env=run_env,
                creationflags=_hidden_flags(),
            )
            rc = result.returncode
        else:
            proc = subprocess.Popen(
                popen_cmd,
                shell=use_shell,
                cwd=str(cwd) if cwd else None,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=run_env,
                creationflags=_hidden_flags(force=True),
            )
            import threading as _th
            timed_out = False
            timer = None
            if timeout:
                def _kill():
                    nonlocal timed_out
                    timed_out = True
                    try:
                        proc.kill()
                    except OSError:
                        pass
                timer = _th.Timer(timeout, _kill)
                timer.daemon = True
                timer.start()
            try:
                if proc.stdout is not None:
                    for raw_line in proc.stdout:
                        line = raw_line.rstrip("\r\n")
                        print(line, flush=True)
                        _ops.append_log(operation_id, line)
                rc = proc.wait()
            finally:
                if timer:
                    timer.cancel()
                if proc.stdout is not None:
                    try:
                        proc.stdout.close()
                    except OSError:
                        pass
            if timed_out:
                msg = f"[hub] command timed out after {timeout}s"
                print(msg, flush=True)
                _ops.append_log(operation_id, msg)
                rc = 124
    except subprocess.TimeoutExpired:
        msg = f"[hub] command timed out after {timeout}s"
        print(msg, flush=True)
        if operation_id:
            _ops.append_log(operation_id, msg)
        return 124
    except OSError as exc:
        msg = f"[hub] failed to execute command: {exc}"
        print(msg, flush=True)
        if operation_id:
            _ops.append_log(operation_id, msg)
        return 127
    try:
        import sys
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    return rc



def capture(cmd, cwd=None):
    try:
        out = subprocess.run(
            [str(c) for c in cmd], cwd=str(cwd) if cwd else None,
            capture_output=True, text=True, timeout=20,
            stdin=subprocess.DEVNULL,
            creationflags=_hidden_flags(force=True),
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


def git_info_extended(path):
    path = Path(path)
    if not (path / ".git").exists():
        return None
    branch = capture(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=path)
    log_line = capture(["git", "log", "-1", "--format=%h|%cs|%ct|%s"], cwd=path)
    commit_hash, commit_date, commit_ts, commit_subject = "", "?", 0, ""
    if log_line and "|" in log_line:
        parts = log_line.split("|", 3)
        commit_hash = parts[0]
        commit_date = parts[1] if len(parts) > 1 else "?"
        try:
            commit_ts = int(parts[2]) if len(parts) > 2 and parts[2] else 0
        except ValueError:
            commit_ts = 0
        commit_subject = parts[3] if len(parts) > 3 else ""
    dirty_raw = capture(["git", "status", "--porcelain"], cwd=path)
    dirty_lines = dirty_raw.splitlines() if dirty_raw else []
    ab = capture(["git", "rev-list", "--left-right", "--count", "HEAD...@{u}"], cwd=path)
    ahead, behind = 0, 0
    if ab:
        ab_parts = ab.split()
        if len(ab_parts) == 2:
            try:
                ahead, behind = int(ab_parts[0]), int(ab_parts[1])
            except ValueError:
                pass
    remote_url = capture(["git", "config", "--get", "remote.origin.url"], cwd=path)
    return {
        "branch": branch or "?",
        "commit_hash": commit_hash,
        "commit_date": commit_date or "?",
        "commit_ts": commit_ts,
        "commit_subject": commit_subject,
        "dirty": len(dirty_lines),
        "dirty_sample": dirty_lines[:12],
        "ahead": ahead,
        "behind": behind,
        "remote_url": remote_url,
    }


def tcp_port_open(port, host="127.0.0.1", timeout=0.25):
    import socket
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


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
    log_path = config.DATA_DIR / "hub.log"
    try:
        if log_path.exists() and log_path.stat().st_size > 5 * (1 << 20):
            rotated = config.DATA_DIR / "hub.log.1"
            if rotated.exists():
                rotated.unlink()
            log_path.replace(rotated)
    except OSError:
        pass
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def sleep(seconds):
    time.sleep(seconds)
