import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import backups, builds, config, healthsync, util


def _cloud_sync_state_age():
    cfg = config.load()
    p = Path(cfg["cloud_sync_dir"]) / ".cloud_sync_state_v2.json"
    if not p.exists():
        return None
    return datetime.fromtimestamp(p.stat().st_mtime)


def _watcher_pid():
    lock = config.DATA_DIR / "watcher.lock"
    if not lock.exists():
        return None
    try:
        pid = int(lock.read_text().strip())
    except (ValueError, OSError):
        return None
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True,
        ).stdout
        if str(pid) in out:
            return pid
    except OSError:
        pass
    return None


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


def status_json():
    cfg = config.load()
    data = {"projects": {}, "cloud_sync": util.human_age(_cloud_sync_state_age())}
    pid = _watcher_pid()
    data["watcher_running"] = pid is not None
    data["watcher_pid"] = pid or 0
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
        }
    data["health_pending"] = healthsync.scan(save_index=True)
    data["health_ignored"] = healthsync.ignored_entries()
    return data


def sync(apply=False):
    cfg = config.load()
    cmd = [sys.executable, "-u", cfg["cloud_sync_script"]]
    if apply:
        cmd.append("--apply")
    rc = util.run(cmd, cwd=cfg["cloud_sync_dir"])
    util.record("syncs", "cloud")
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
    cfg = config.load()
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
    bad = 0
    for label, okflag in checks:
        mark = "OK  " if okflag else "MISS"
        if not okflag:
            bad += 1
        print(f"  [{mark}] {label}")
    print(f"\n{len(checks) - bad}/{len(checks)} checks passed.")
    return 1 if bad else 0


def dispatch_build(args):
    return builds.build(args.project, apk=args.apk)


__all__ = ["print_status", "sync", "open_app", "list_apps", "doctor",
           "dispatch_build", "backups", "healthsync"]
