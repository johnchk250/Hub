import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import backups, builds, config, healthsync, operations, util, watcher


def _cloud_sync_state_age():
    cfg = config.load()
    p = Path(cfg["cloud_sync_dir"]) / ".cloud_sync_state_v2.json"
    if not p.exists():
        return None
    return datetime.fromtimestamp(p.stat().st_mtime)


def _watcher_pid():
    return watcher._watcher_pid()


def _conduit_transfer_index(limit_per_peer=5):
    """Map peer_id -> {last_sync: datetime, files: [...]} from Conduit's
    transfer_history.db (read-only; Conduit owns the file)."""
    db = Path(os.environ.get("APPDATA", "")) / "Conduit" / "transfer_history.db"
    index = {}
    if not db.exists():
        return index
    try:
        import sqlite3
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=0.5)
        try:
            rows = con.execute(
                "SELECT peer_id, kind, direction, display_name, size_bytes, completed_at"
                " FROM receipts WHERE status = 'completed' AND completed_at IS NOT NULL"
                " ORDER BY started_at DESC LIMIT 200"
            ).fetchall()
        finally:
            con.close()
    except Exception:
        return index
    for peer_id, kind, direction, name, size, completed_ms in rows:
        entry = index.setdefault(peer_id, {"last_sync": None, "files": [], "seen": set()})
        completed_dt = datetime.fromtimestamp(completed_ms / 1000)
        if kind == "folderSync" and entry["last_sync"] is None:
            entry["last_sync"] = completed_dt
        # the same file can arrive twice (ad-hoc + folderSync receipts); keep newest
        if len(entry["files"]) < limit_per_peer and name not in entry["seen"]:
            entry["seen"].add(name)
            entry["files"].append({
                "name": name,
                "size": util.human_size(size),
                "age": util.human_age(completed_dt),
                "direction": direction,
            })
    return index


def _is_process_running(exe_name: str) -> bool:
    """Fast (~1ms), zero-subprocess Windows process check via Toolhelp32."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        TH32CS_SNAPPROCESS = 0x00000002
        INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        kernel32 = ctypes.windll.kernel32
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == INVALID_HANDLE_VALUE:
            return True
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            target = exe_name.lower()
            if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
                while True:
                    if entry.szExeFile.lower() == target:
                        return True
                    if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                        break
            return False
        finally:
            kernel32.CloseHandle(snap)
    except Exception:
        return True


def _conduit_devices():
    conduit_cfg_path = Path(os.environ.get("APPDATA", "")) / "Conduit" / "config.json"
    if not conduit_cfg_path.exists():
        return []
    try:
        import json
        cfg = json.loads(conduit_cfg_path.read_text(encoding="utf-8"))
        peers = cfg.get("pairedPeers", [])
        snapshots = cfg.get("deviceStatusSnapshots", {})
        folder_pairs = cfg.get("folderPairs", [])

        devices = []
        transfers = _conduit_transfer_index()
        conduit_running = _is_process_running("conduit.exe")
        for peer in peers:
            dev_id = peer.get("deviceId")
            snap = snapshots.get(dev_id, {})
            pairs_count = sum(1 for fp in folder_pairs if fp.get("peerDeviceId") == dev_id)

            conn_at = snap.get("connectedAt")
            disc_at = snap.get("lastDisconnectedAt")
            rec_at = snap.get("statusReceivedAt") or snap.get("lastSeenAt")

            last_seen_dt = None
            last_seen_str = "never"
            if rec_at:
                try:
                    last_seen_dt = datetime.fromisoformat(rec_at)
                    last_seen_str = util.human_age(last_seen_dt)
                except Exception:
                    last_seen_str = "recent"

            is_connected = False
            if conduit_running and conn_at and (not disc_at or conn_at > disc_at):
                # Conduit persists status snapshots only on change, so a stale
                # lastSeenAt does not mean disconnected while conduit.exe is alive;
                # require conduit.exe to actually be running + 24h guard.
                if last_seen_dt:
                    diff_sec = (datetime.now() - last_seen_dt).total_seconds()
                    is_connected = diff_sec < 86400
                else:
                    is_connected = True

            bat_pct = snap.get("batteryPct")
            power_state = snap.get("powerState", "unknown")

            avail_bytes = snap.get("storageAvailableBytes")
            total_bytes = snap.get("storageTotalBytes")
            storage_free_gb = round(avail_bytes / (1024**3), 1) if avail_bytes else None
            storage_total_gb = round(total_bytes / (1024**3), 1) if total_bytes else None

            health = snap.get("conduitHealth", {})
            sync_info = transfers.get(dev_id, {})

            devices.append({
                "device_id": dev_id,
                "name": peer.get("name", "Android Phone"),
                "platform": peer.get("platform", "android"),
                "connected": is_connected,
                "battery_pct": bat_pct,
                "power_state": power_state,
                "storage_free_gb": storage_free_gb,
                "storage_total_gb": storage_total_gb,
                "folder_pairs_count": pairs_count,
                "power_saver": health.get("powerSaverMode", False),
                "battery_opt_warning": health.get("batteryOptimizationWarning", False),
                "service_running": health.get("isServiceRunning", True),
                "last_seen": last_seen_str,
                "last_sync": util.human_age(sync_info.get("last_sync")),
                "recent_files": sync_info.get("files", []),
            })
        return devices
    except Exception:
        return []


def print_status():
    cfg = config.load()
    print(f"Hub status - {datetime.now():%Y-%m-%d %H:%M}")
    print("-" * 60)
    for name in cfg["projects"]:
        _, proj = config.project(name)
        gi = util.git_info(proj["path"])
        exists = Path(proj["path"]).exists()
        if gi:
            dirty = f" dirty:{gi['dirty']}" if gi["dirty"] else " clean"
            git_s = f"[{gi['branch']}{dirty}] commit {gi['commit_date']}"
        else:
            git_s = "(not a git repo)" if exists else "(missing!)"
        build_t = util.human_age(util.last_record("builds", name))
        backup_t = util.human_age(util.last_record("backups", name))
        print(f"{name:<9} {git_s}")
        print(f"{'':<9} build {build_t} | backup {backup_t}")
    sync_age = util.human_age(_cloud_sync_state_age())
    print("-" * 60)
    print(f"cloud sync: state updated {sync_age}")
    pending = healthsync.scan()
    if pending:
        persons = sorted({i['person'] for i in pending})
        print(f"health docs: {len(pending)} PENDING ({', '.join(persons)})")
    else:
        print("health docs: none pending")
    watcher = _watcher_pid()
    print(f"watcher: {'running' if watcher else 'NOT RUNNING'}"
          + (f" (pid {watcher})" if watcher else "  ->  run: hub watch install"))
    devices = _conduit_devices()
    if devices:
        print("-" * 60)
        for dev in devices:
            status_text = "Connected" if dev["connected"] else f"Last seen {dev['last_seen']}"
            bat = f"{dev['battery_pct']}% ({dev['power_state']})" if dev['battery_pct'] is not None else "No battery data"
            stor = f"{dev['storage_free_gb']} GB free / {dev['storage_total_gb']} GB" if dev['storage_free_gb'] is not None else ""
            synced = "" if dev["last_sync"] == "never" else f" \u00b7 synced {dev['last_sync']}"
            print(f"device:   {dev['name']} [{status_text}] \u00b7 {bat}" + (f" \u00b7 {stor}" if stor else "") + synced)


def status_json():
    cfg = config.load()
    data = {
        "schema_version": 2,
        "projects": {},
        "cloud_sync": util.human_age(_cloud_sync_state_age()),
        "watch_interval_seconds": int(cfg.get("watch_interval_seconds", 8)),
    }
    pid = _watcher_pid()
    data["watcher_running"] = pid is not None
    data["watcher_pid"] = pid or 0
    recent_ops = operations.recent(30)
    latest_by_project = {}
    for operation in recent_ops:
        project_name = operation.get("project")
        if project_name and project_name not in latest_by_project:
            latest_by_project[project_name] = operation
    for name in cfg["projects"]:
        _, proj = config.project(name)
        gi = util.git_info(proj["path"])
        data["projects"][name] = {
            "path": str(proj["path"]),
            "is_repo": gi is not None,
            "branch": gi.get("branch", "?") if gi else "",
            "commit_date": gi.get("commit_date", "?") if gi else "",
            "dirty": gi.get("dirty", 0) if gi else 0,
            "last_build": util.human_age(util.last_record("builds", name)),
            "last_backup": util.human_age(util.last_record("backups", name)),
            "has_deploy": bool(proj.get("deploy_dir")),
            "last_operation": latest_by_project.get(name),
        }
    data["health_pending"] = healthsync.scan(save_index=True)
    data["health_ignored"] = healthsync.ignored_entries()
    data["conduit_devices"] = _conduit_devices()
    data["recent_operations"] = recent_ops
    errors, warnings = config.validate(config.load_raw())
    data["config_health"] = {"errors": errors, "warnings": warnings}
    return data


def sync(apply=False):
    cfg = config.load()
    operation_id = operations.start("sync", task="apply" if apply else "preview",
                                    request={"apply": bool(apply)})
    cmd = [sys.executable, "-u", cfg["cloud_sync_script"]]
    if apply:
        cmd.append("--apply")
    operations.update(operation_id, phase="sync")
    rc = util.run(cmd, cwd=cfg["cloud_sync_dir"], operation_id=operation_id)
    if rc == 0:
        util.record("syncs", "cloud")
    operations.finish(operation_id, rc)
    return rc


def open_app(name):
    cfg = config.load()
    apps = cfg["apps"]
    if name not in apps:
        raise SystemExit(f"Unknown app '{name}'. Known: {', '.join(apps)}")
    app = apps[name]
    target = app["target"]
    args = [str(a) for a in app.get("args", [])]
    if name == "fhh":
        from . import healthsync
        staged = healthsync.stage_manifest()
        print(f"[hub] Staged {staged} document(s) for Family Health Hub.")
        args = args + ["--view", "inbox:hub"]
    if str(target).lower().endswith(".lnk"):
        os.startfile(str(target))
    elif args:
        subprocess.Popen([str(target)] + args, close_fds=True)
    else:
        os.startfile(str(target))
    print(f"[hub] Opened {name}: {target}")


def list_apps():
    for name, app in config.load()["apps"].items():
        print(f"  {name:<12} {app['target']}")


def doctor():
    raw = config.load_raw()
    errors, warnings = config.validate(raw)
    if errors:
        for error in errors:
            print(f"  [MISS] config: {error}")
        return 1
    cfg = config.load(reload=True)
    checks = []
    for name, proj in cfg["projects"].items():
        checks.append((f"project {name}", Path(proj["path"]).exists()))
        if "deploy_dir" in proj:
            checks.append((f"deploy {name}", Path(proj["deploy_dir"]).exists()))
        if "build_script" in proj:
            checks.append((
                f"build script {name}",
                (Path(proj["path"]) / proj["build_script"]).exists(),
            ))
    checks.append(("backup root", Path(cfg["backup_root"]).exists()))
    checks.append(("health watch dir", Path(cfg["health_watch_dir"]).exists()))
    checks.append(("fhh vault medical_files",
                   Path(cfg["fhh_vault_medical_files"]).exists()))
    checks.append(("cloud sync dir", Path(cfg["cloud_sync_dir"]).exists()))
    for name, app in cfg["apps"].items():
        checks.append((f"app {name}", Path(app["target"]).exists()))
    commands = {"git", "powershell"}
    for proj in cfg["projects"].values():
        if proj.get("type") == "flutter":
            commands.add("flutter")
        for task in proj.get("tasks", {}).values():
            command = task.get("command") if isinstance(task, dict) else task
            if isinstance(command, list) and command:
                commands.add(str(command[0]))
            elif isinstance(command, str) and command.strip():
                commands.add(command.strip().split()[0])
    for command in sorted(commands):
        checks.append((f"command {command}", shutil.which(command) is not None))
    checks.append(("backup root writable", os.access(cfg["backup_root"], os.W_OK)))
    bad = 0
    for label, okflag in checks:
        mark = "OK  " if okflag else "MISS"
        if not okflag:
            bad += 1
        print(f"  [{mark}] {label}")
    print(f"\n{len(checks) - bad}/{len(checks)} checks passed.")
    for warning in warnings:
        print(f"  [WARN] {warning}")
    return 1 if bad else 0


def dispatch_build(args):
    return builds.build(args.project, apk=args.apk)


__all__ = ["print_status", "sync", "open_app", "list_apps", "doctor",
           "dispatch_build", "backups", "healthsync"]
