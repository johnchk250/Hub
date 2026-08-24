import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import config, notify, util


def _lock_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "watcher.lock"


def _index_path():
    return config.DATA_DIR / "watcher_index.json"


def _acquire_lock():
    lock = _lock_path()
    if lock.exists():
        try:
            pid = int(lock.read_text().strip())
            out = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}"],
                capture_output=True, text=True,
            ).stdout
            if str(pid) in out and pid != os.getpid():
                print(f"Watcher already running (pid {pid}).")
                return False
        except (ValueError, OSError):
            pass
    lock.write_text(str(os.getpid()))
    return True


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
            age = time.time() - st.st_mtime
            if age < 5:
                continue
            found[str(p.relative_to(root))] = f"{st.st_size}:{st.st_mtime_ns}"
        except OSError:
            continue
    return found


def run_loop():
    if not _acquire_lock():
        return 1
    cfg = config.load()
    interval = int(cfg.get("watch_interval_seconds", 8))
    watch_root = str(cfg["health_watch_dir"])
    ipath = _index_path()
    first_run = not ipath.exists()
    known = {}
    if ipath.exists():
        with open(ipath, "r", encoding="utf-8") as f:
            known = json.load(f)
    current = _scan(watch_root)
    util.log_line(f"Watcher started on {watch_root} ({len(current)} files)")
    if first_run:
        util.log_line(f"Baseline established: {len(current)} file(s)")
        notify.toast("Hub watcher started",
                     f"Watching {len(current)} existing files")
    else:
        new_items = {k: v for k, v in current.items() if k not in known}
        if new_items:
            persons = sorted({k.split("\\")[0].split("/")[0] for k in new_items})
            notify.toast(
                "Hub watcher started",
                f"{len(new_items)} unimported health doc(s): {', '.join(persons)}",
            )
            util.log_line(f"Startup pending: {len(new_items)} file(s)")
    known.update(current)
    with open(ipath, "w", encoding="utf-8") as f:
        json.dump(known, f)
    try:
        while True:
            time.sleep(interval)
            current = _scan(watch_root)
            new_items = {k: v for k, v in current.items() if known.get(k) != v}
            gone = [k for k in known if k not in current]
            if new_items:
                by_person = {}
                for k in new_items:
                    person = k.split("\\")[0].split("/")[0]
                    by_person.setdefault(person, 0)
                    by_person[person] += 1
                summary = ", ".join(f"{p} x{n}" for p, n in sorted(by_person.items()))
                total = len(new_items)
                notify.toast(
                    "New health document(s)",
                    f"{total} file(s) staged - {summary}. Run 'hub health' to review.",
                )
                for k in new_items:
                    util.log_line(f"NEW: {k}")
                known.update(new_items)
                with open(ipath, "w", encoding="utf-8") as f:
                    json.dump(known, f)
                try:
                    from . import healthsync as _hs
                    _hs.stage_manifest()
                    util.log_line(f"Manifest staged: {len(new_items)} new")
                except Exception as e:
                    util.log_line(f"Manifest stage failed: {e}")
            elif gone:
                for k in gone:
                    known.pop(k, None)
                with open(ipath, "w", encoding="utf-8") as f:
                    json.dump(known, f)
                try:
                    from . import healthsync as _hs
                    _hs.stage_manifest()
                    util.log_line(f"Manifest updated: {len(gone)} removed")
                except Exception as e:
                    util.log_line(f"Manifest update failed: {e}")
    except KeyboardInterrupt:
        pass
    finally:
        lock = _lock_path()
        if lock.exists():
            try:
                if int(lock.read_text().strip()) == os.getpid():
                    lock.unlink()
            except (ValueError, OSError):
                pass
        util.log_line("Watcher stopped")
    return 0


def stop():
    lock = _lock_path()
    if not lock.exists():
        print("Watcher is not running.")
        return 0
    try:
        pid = int(lock.read_text().strip())
    except ValueError:
        lock.unlink()
        return 0
    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    lock.unlink(missing_ok=True)
    print(f"Stopped watcher (pid {pid}).")
    return 0


def _startup_cmd_path():
    startup = Path(os.environ["APPDATA"]) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return startup / "HubWatcher.cmd"


def install_task():
    pythonw = Path(sys.executable).parent / "pythonw.exe"
    entry = Path(__file__).resolve().parent.parent / "watcher_entry.py"
    cmd_path = _startup_cmd_path()
    cmd_path.parent.mkdir(parents=True, exist_ok=True)
    cmd_path.write_text(
        "@echo off\r\n"
        f'start "" "{pythonw}" "{entry}"\r\n',
        encoding="utf-8",
    )
    print(f"[hub] Startup entry installed: {cmd_path}")
    print("[hub] Active next login. Start now with: hub watch start")
    return 0


def uninstall_task():
    cmd_path = _startup_cmd_path()
    if cmd_path.exists():
        cmd_path.unlink()
        print("[hub] Startup entry removed.")
    stop()
    return 0


def _pid_alive(pid):
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True, text=True,
        ).stdout
        return str(pid) in out
    except OSError:
        return False


def start_detached():
    lock = _lock_path()
    if lock.exists():
        try:
            pid = int(lock.read_text().strip())
        except ValueError:
            pid = 0
        if pid and _pid_alive(pid):
            print(f"Watcher already running (pid {pid}).")
            return 0
        lock.unlink()
    pythonw = Path(sys.executable).parent / "pythonw.exe"
    entry = Path(__file__).resolve().parent.parent / "watcher_entry.py"
    subprocess.Popen([str(pythonw), str(entry)], close_fds=True)
    print("[hub] Watcher started in background.")
    return 0


def task_status():
    installed = _startup_cmd_path().exists()
    print(f"Startup autostart: {'yes' if installed else 'no'}")
    lock = _lock_path()
    running = None
    if lock.exists():
        try:
            pid = int(lock.read_text().strip())
            if _pid_alive(pid):
                running = pid
            else:
                lock.unlink()
        except ValueError:
            lock.unlink()
    print(f"Running: {'yes (pid %s)' % running if running else 'no'}")
    return 0
