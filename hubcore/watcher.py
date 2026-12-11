import os
import subprocess
import sys
import time
from pathlib import Path

from . import atomic, config, locks, notify, util

WATCHER_RESOURCE = "watcher-single-instance"


def _lock_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "watcher.lock"


def _stop_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "watcher.stop"


def _index_path():
    return config.DATA_DIR / "watcher_index.json"


def _scan(watch_root):
    found = {}
    root = Path(watch_root)
    if not root.exists():
        return found
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        name = p.name
        if name.startswith("~$") or name.startswith(".") or name.startswith("_"):
            continue
        try:
            st = p.stat()
            if time.time() - st.st_mtime < 5:
                continue
            found[str(p.relative_to(root))] = f"{st.st_size}:{st.st_mtime_ns}"
        except OSError:
            continue
    return found


def _load_known():
    value = atomic.load_json(_index_path(), default={}, use_last_good=True)
    return value if isinstance(value, dict) else {}


def _save_known(known):
    atomic.write_json(_index_path(), known, indent=None, keep_last_good=True)


def _stage_manifest(reason):
    try:
        from . import healthsync
        count = healthsync.stage_manifest()
        util.log_line(f"Manifest staged ({reason}): {count} pending")
        return count
    except Exception as exc:
        util.log_line(f"Manifest stage failed ({reason}): {exc}")
        return None


def run_loop():
    owned = False
    try:
        with locks.resource_lock(WATCHER_RESOURCE):
            owned = True
            stop_path = _stop_path()
            stop_path.unlink(missing_ok=True)
            atomic.write_text(_lock_path(), str(os.getpid()))
            cfg = config.load(reload=True)
            interval = max(2, int(cfg.get("watch_interval_seconds", 8)))
            watch_root = str(cfg["health_watch_dir"])
            known = _load_known()
            current = _scan(watch_root)
            first_run = not _index_path().exists()
            util.log_line(f"Watcher started on {watch_root} ({len(current)} files)")
            pending = _stage_manifest("startup")
            if first_run:
                notify.toast("Hub watcher started",
                             f"Watching {len(current)} existing files")
            else:
                changed = {k: v for k, v in current.items() if known.get(k) != v}
                if changed and pending:
                    notify.toast("Hub watcher started",
                                 f"{pending} health document(s) need review")
            known = current
            _save_known(known)

            while not stop_path.exists():
                slept = 0.0
                while slept < interval and not stop_path.exists():
                    delay = min(0.5, interval - slept)
                    time.sleep(delay)
                    slept += delay
                if stop_path.exists():
                    break

                # Settings changes take effect without restarting the watcher.
                cfg = config.load(reload=True)
                interval = max(2, int(cfg.get("watch_interval_seconds", 8)))
                new_root = str(cfg["health_watch_dir"])
                if new_root != watch_root:
                    watch_root = new_root
                    known = {}
                    util.log_line(f"Watcher reconfigured -> {watch_root}")

                current = _scan(watch_root)
                changed = {k: v for k, v in current.items() if known.get(k) != v}
                gone = [k for k in known if k not in current]
                if changed or gone:
                    for key in sorted(changed):
                        util.log_line(f"NEW/CHANGED: {key}")
                    for key in sorted(gone):
                        util.log_line(f"REMOVED: {key}")
                    known = current
                    _save_known(known)
                    pending = _stage_manifest(
                        f"{len(changed)} changed, {len(gone)} removed"
                    )
                    if changed:
                        by_person = {}
                        for key in changed:
                            person = key.split("\\")[0].split("/")[0]
                            by_person[person] = by_person.get(person, 0) + 1
                        summary = ", ".join(
                            f"{person} x{count}"
                            for person, count in sorted(by_person.items())
                        )
                        notify.toast(
                            "Health documents changed",
                            f"{len(changed)} file(s): {summary}. "
                            f"{pending if pending is not None else '?'} pending review.",
                        )
            return 0
    except locks.ResourceBusy:
        print("Watcher already running.")
        return 2
    except Exception as exc:
        util.log_line(f"WATCHER CRASHED: {exc}")
        notify.toast("Hub watcher stopped", str(exc))
        return 1
    finally:
        if owned:
            try:
                pid_path = _lock_path()
                if pid_path.exists() and pid_path.read_text().strip() == str(os.getpid()):
                    pid_path.unlink()
                _stop_path().unlink(missing_ok=True)
            except OSError:
                pass
            util.log_line("Watcher stopped")


def stop():
    if not locks.resource_is_locked(WATCHER_RESOURCE):
        _lock_path().unlink(missing_ok=True)
        _stop_path().unlink(missing_ok=True)
        print("Watcher is not running.")
        return 0
    atomic.write_text(_stop_path(), f"requested by {os.getpid()}")
    deadline = time.time() + 15
    while time.time() < deadline:
        if not locks.resource_is_locked(WATCHER_RESOURCE):
            print("Watcher stopped gracefully.")
            return 0
        time.sleep(0.2)
    print("Watcher did not stop within 15 seconds; no process was force-killed.")
    return 1


def _startup_cmd_path():
    startup = Path(os.environ["APPDATA"]) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return startup / "HubWatcher.cmd"


def _warmup_cmd_path():
    startup = Path(os.environ["APPDATA"]) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return startup / "HubWarmup.vbs"


def install_warmup():
    root = Path(__file__).resolve().parent.parent
    launcher = root / "HubLauncher.exe"
    vbs_path = _warmup_cmd_path()
    vbs_path.parent.mkdir(parents=True, exist_ok=True)
    # Remove any legacy .cmd warmup that could flash a console on login
    (vbs_path.parent / "HubWarmup.cmd").unlink(missing_ok=True)
    if launcher.exists():
        cmd = f'"""{launcher}"" --minimized"'
    else:
        pythonw = Path(sys.executable).parent / "pythonw.exe"
        cmd = f'"""{pythonw}"" ""{root / "desktop.py"}"" --minimized"'
    body = (
        'Set sh = CreateObject("WScript.Shell")\r\n'
        f'sh.Run {cmd}, 0, False\r\n'
    )
    atomic.write_text(vbs_path, body)
    print(f"[hub] Silent login warmup installed: {vbs_path}")
    print("[hub] Hub v3 will pre-warm silently in the tray on Windows login with zero console flash.")
    return 0


def uninstall_warmup():
    removed = False
    for p in (_warmup_cmd_path(), _warmup_cmd_path().parent / "HubWarmup.cmd"):
        if p.exists():
            p.unlink()
            removed = True
    print("[hub] Login warmup removed." if removed else "[hub] Login warmup was not installed.")
    return 0


def warmup_status():
    from . import server
    installed = _warmup_cmd_path().exists()
    daemon = server.read_running_daemon()
    print(f"Startup warmup: {'yes' if installed else 'no'}")
    print(f"Resident host:  {'running (pid ' + str(daemon['pid']) + ', port ' + str(daemon['port']) + ')' if daemon else 'not running'}")
    return 0


def install_task():
    pythonw = Path(sys.executable).parent / "pythonw.exe"
    entry = Path(__file__).resolve().parent.parent / "watcher_entry.py"
    cmd_path = _startup_cmd_path()
    cmd_path.parent.mkdir(parents=True, exist_ok=True)
    atomic.write_text(
        cmd_path,
        "@echo off\r\n"
        f'start "" /b "{pythonw}" "{entry}"\r\n',
    )
    print(f"[hub] Startup entry installed: {cmd_path}")
    print("[hub] Active next login. Start now with: hub watch start")
    return 0


def uninstall_task():
    cmd_path = _startup_cmd_path()
    if cmd_path.exists():
        cmd_path.unlink()
        print("[hub] Startup entry removed.")
    return stop()


def start_detached():
    if locks.resource_is_locked(WATCHER_RESOURCE):
        pid = _watcher_pid()
        print(f"Watcher already running{f' (pid {pid})' if pid else ''}.")
        return 0
    _stop_path().unlink(missing_ok=True)
    pythonw = Path(sys.executable).parent / "pythonw.exe"
    entry = Path(__file__).resolve().parent.parent / "watcher_entry.py"
    subprocess.Popen(
        [str(pythonw), str(entry)],
        close_fds=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    print("[hub] Watcher started in background.")
    return 0


def _watcher_pid():
    if not locks.resource_is_locked(WATCHER_RESOURCE):
        return None
    try:
        return int(_lock_path().read_text().strip())
    except (OSError, ValueError):
        return None


def task_status():
    installed = _startup_cmd_path().exists()
    running = locks.resource_is_locked(WATCHER_RESOURCE)
    pid = _watcher_pid() if running else None
    print(f"Startup autostart: {'yes' if installed else 'no'}")
    print(f"Running: {'yes' if running else 'no'}"
          + (f" (pid {pid})" if pid else ""))
    return 0
