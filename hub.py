import argparse
import json
import subprocess
import sys
from pathlib import Path

from hubcore import atomic, backups, bootstrap, builds, catalog, config, diagnostics, healthsync, mcp_server, operations, scheduler, server, status, taskengine, util, watcher
from hubcore.adapters import refresh_all


def main():
    parser = argparse.ArgumentParser(
        prog="hub",
        description="Personal workflow control center: build, deploy, backup, sync, health docs.",
        epilog="Run 'hub <command> -h' for details. Bare 'hub' shows this help.",
    )
    sub = parser.add_subparsers(dest="cmd")

    p_build = sub.add_parser("build", help="Build a project (name or 'all')")
    p_build.add_argument("project", help="Project name or 'all'")
    p_build.add_argument("--apk", action="store_true",
                         help="Also build Android APK (if project supports it)")

    p_rb = sub.add_parser("rollback", help="Restore previous deployed release")
    p_rb.add_argument("project", help="Project name to roll back")
    p_rb.add_argument("--archive", help="Specific verified release archive")

    p_bk = sub.add_parser("backup", help="Create versioned source backup")
    p_bk.add_argument("project", nargs="?", default="all",
                      help="Project name or 'all'")
    p_bk.add_argument("--list", action="store_true", help="List existing archives")

    p_restore = sub.add_parser("restore", help="Restore a source backup to a safe new directory")
    p_restore.add_argument("project")
    p_restore.add_argument("archive", help="Archive filename or absolute path")
    p_restore.add_argument("--to", required=True, dest="destination",
                           help="New or empty destination; live source is never overwritten")

    p_sync = sub.add_parser("sync", help="Cloud Sync across MEGA/OneDrive/Google")
    p_sync.add_argument("--apply", action="store_true",
                        help="Apply changes (default: preview only)")

    p_status = sub.add_parser("status", help="One-screen dashboard of everything")
    p_status.add_argument("--json", action="store_true",
                          help="Machine-readable output for the GUI")

    p_h = sub.add_parser("health", help="Show health docs pending FHH import")
    p_h.add_argument("action", nargs="?", default=None,
                     choices=["ignore", "restore", "ignored"],
                     help="ignore/restore take a path substring; ignored lists dismissed docs")
    p_h.add_argument("pattern", nargs="?", default=None)
    p_h.add_argument("--open", action="store_true", help="Launch Family Health Hub")
    p_h.add_argument("--json", action="store_true",
                     help="Machine-readable output for the GUI")
    p_h.add_argument("--ignored", action="store_true",
                     help="List ignored docs instead of pending (with --json: as JSON)")

    p_g = sub.add_parser("gui", help="Launch the Hub v3 desktop control center (instant wake)")
    p_g.add_argument("--legacy", action="store_true", help="Launch legacy WinForms HubGui.exe")
    p_g.add_argument("--minimized", action="store_true", help="Start warm in background without stealing focus")
    p_g.add_argument("--view", default="", help="Optional initial view (home, projects, vaults, queues, knowledge, activity, settings)")

    p_srv = sub.add_parser("serve", help="Run the Hub v3 local web server headlessly")
    p_srv.add_argument("--port", type=int, default=None)
    p_srv.add_argument("--open", action="store_true", help="Open in default browser")

    p_disc = sub.add_parser("discover", help="List all discovered and configured projects across workspace")
    p_disc.add_argument("--refresh", action="store_true")
    p_disc.add_argument("--json", action="store_true")

    p_search = sub.add_parser("search", help="Instant FTS5 search across projects, handoffs, HTML tools, vaults, and apps")
    p_search.add_argument("query", nargs="+")
    p_search.add_argument("--json", action="store_true")

    p_vaults = sub.add_parser("vaults", help="Show data vaults, backup freshness SLAs, and drive headroom")
    p_vaults.add_argument("--refresh", action="store_true")
    p_vaults.add_argument("--json", action="store_true")

    p_inbox = sub.add_parser("inbox", help="Show unified prioritized workstation Action Inbox")
    p_inbox.add_argument("--refresh", action="store_true")
    p_inbox.add_argument("--json", action="store_true")

    p_ref = sub.add_parser("refresh", help="Refresh Hub v3 SQLite catalog from all adapters")
    p_ref.add_argument("adapters", nargs="*", help="Optional adapter IDs to refresh")

    sub.add_parser("mcp", help="Run read-only local MCP JSON-RPC stdio server for AI agents")

    p_open = sub.add_parser("open", help="Launch an app (keyring, pocket, chatgpt...)")
    p_open.add_argument("app", nargs="?", default=None,
                        help="App name; omit to list known apps")
    sub.add_parser("apps", help="List launchable apps")

    sub.add_parser("doctor", help="Validate all configured paths")

    p_devices = sub.add_parser("devices", help="Show Conduit device adapter data")
    p_devices.add_argument("--json", action="store_true")

    p_run = sub.add_parser("run", help="Run any configured project task")
    p_run.add_argument("project")
    p_run.add_argument("task")

    p_routine = sub.add_parser("routine", help="Run or list cross-project routines")
    p_routine.add_argument("name", nargs="?", default=None)

    p_recent = sub.add_parser("recent", help="Show durable operation history")
    p_recent.add_argument("--limit", type=int, default=20)
    p_recent.add_argument("--json", action="store_true")

    p_logs = sub.add_parser("logs", help="Show the log for an operation")
    p_logs.add_argument("operation_id", type=int)

    p_retry = sub.add_parser("retry", help="Retry a supported failed operation")
    p_retry.add_argument("operation_id", type=int)

    p_cfg = sub.add_parser("config", help="Validate, export, or atomically apply configuration")
    p_cfg.add_argument("action", choices=["validate", "show", "export", "apply"])
    p_cfg.add_argument("path", nargs="?", help="File for export/apply")

    p_bootstrap = sub.add_parser("bootstrap", help="Audit or repair Hub on this machine")
    p_bootstrap.add_argument("--apply", action="store_true",
                             help="Create/update runtime and compile GUI")
    p_bootstrap.add_argument("--install-watcher", action="store_true",
                             help="Install login watcher when applying")

    p_diag = sub.add_parser("diagnostics", help="Create a sanitized diagnostic bundle")
    p_diag.add_argument("output", nargs="?", default="Hub-diagnostics.zip")
    p_diag.add_argument("--include-logs", action="store_true",
                        help="Include private activity log filenames")

    p_schedule = sub.add_parser("schedule", help="Manage daily routine schedules")
    p_schedule.add_argument("action", choices=["list", "install", "remove"])
    p_schedule.add_argument("name", nargs="?")
    p_schedule.add_argument("--at", dest="at_time", help="Daily time in HH:MM")

    p_w = sub.add_parser("watch", help="Health-doc watcher service")
    p_w.add_argument("action", choices=["install", "uninstall", "start", "stop", "status"])

    p_warm = sub.add_parser("warmup", help="Resident Hub v3 login warmup (for ~15ms instant open)")
    p_warm.add_argument("action", choices=["install", "uninstall", "status"])

    args = parser.parse_args()

    if args.cmd is None:
        parser.print_help()
        print("\nQuick start:")
        print("  hub status          everything at a glance")
        print("  hub build conduit   build + deploy + auto-backup")
        print("  hub health          pending medical docs")
        return 0

    if args.cmd == "build":
        return builds.build(args.project, apk=args.apk)
    if args.cmd == "rollback":
        return builds.rollback(args.project, archive=args.archive)
    if args.cmd == "backup":
        if args.list:
            backups.list_backups(args.project)
            return 0
        names = list(config.load()["projects"].keys()) \
            if args.project == "all" else [args.project]
        rc = 0
        for n in names:
            if backups.create_backup(n) != 0:
                rc = 1
        return rc
    if args.cmd == "restore":
        return backups.restore_to(args.project, args.archive, args.destination)
    if args.cmd == "sync":
        return status.sync(apply=args.apply)
    if args.cmd == "status":
        if args.json:
            import json as _json
            print(_json.dumps(status.status_json()))
        else:
            status.print_status()
        return 0
    if args.cmd == "health":
        if args.action == "ignored":
            entries = healthsync.ignored_entries()
            if args.json:
                import json as _json
                print(_json.dumps(entries))
            else:
                print(f"{len(entries)} ignored document(s):" if entries
                      else "No ignored documents.")
                for e in entries:
                    print(f"  {e}")
            return 0
        if args.action in ("ignore", "restore"):
            if not args.pattern:
                print(f"Usage: hub health {args.action} <path-substring>")
                return 1
            if args.action == "ignore":
                matches = [i["rel"] for i in healthsync.scan()
                           if args.pattern.lower() in i["rel"].lower()]
                for m in matches:
                    print(f"ignored: {healthsync.ignore(m)}")
                if not matches:
                    print("No pending document matches that pattern.")
                    return 1
            else:
                matches = [e for e in healthsync.ignored_entries()
                           if args.pattern.lower() in e.lower()]
                for m in matches:
                    healthsync.restore(m)
                    print(f"restored: {m}")
                if not matches:
                    print("No ignored document matches that pattern.")
                    return 1
            return 0
        pending = healthsync.scan(save_index=True)
        if args.json:
            import json as _json
            print(_json.dumps(pending))
            return 0
        if args.ignored:
            entries = healthsync.ignored_entries()
            print(f"{len(entries)} ignored document(s):" if entries
                  else "No ignored documents.")
            for e in entries:
                print(f"  {e}")
            return 0
        healthsync.print_pending(pending)
        if args.open:
            try:
                status.open_app("fhh")
            except SystemExit as e:
                print(e)
        return 0
    if args.cmd == "gui":
        root = Path(__file__).resolve().parent
        if args.legacy:
            exe = root / "HubGui.exe"
            if exe.exists():
                subprocess.Popen([str(exe)], close_fds=True)
            else:
                print(f"[hub] Legacy GUI not found: {exe}")
            return 0
        # Instant wake if Hub v3 desktop shell is already resident!
        if not args.minimized and server.wake_running_daemon(args.view):
            return 0
        launcher = root / "HubLauncher.exe"
        if launcher.exists() and not args.minimized and not args.view:
            subprocess.Popen([str(launcher)], close_fds=True)
            return 0
        pythonw = Path(sys.executable).parent / "pythonw.exe"
        py_exec = str(pythonw) if pythonw.exists() else sys.executable
        cmd = [py_exec, str(root / "desktop.py")]
        if args.minimized:
            cmd.append("--minimized")
        if args.view:
            cmd.extend(["--view", args.view])
        subprocess.Popen(cmd, close_fds=True)
        return 0
    if args.cmd == "serve":
        return server.serve_forever(port=args.port, open_browser=args.open)
    if args.cmd == "refresh":
        res = refresh_all(only=args.adapters or None)
        for r in sorted(res, key=lambda x: x["id"]):
            print(f"  [{r['status']:<5}] {r['id']:<11} {r['duration_ms']:>4}ms  {r.get('summary') or r.get('error', '')}")
        return 0 if all(r["status"] == "ok" for r in res) else 1
    if args.cmd == "discover":
        if args.refresh or not catalog.has_cached_data():
            refresh_all(only=["projects"])
        projects = catalog.list_projects()
        if args.json:
            print(json.dumps(projects, indent=2))
        else:
            print(f"{'PROJECT':<26} {'DOMAIN':<10} {'STACK':<15} {'GIT':<18} {'DRIFT':<6} {'BACKUP'}")
            print("-" * 92)
            for p in projects:
                git_s = f"{p['branch']}{'*'+str(p['dirty']) if p['dirty'] else ''}" if p["is_repo"] else "(no git)"
                drift = "DRIFT" if p["deploy_drift"] else "-"
                tag = "" if p["configured"] else " (auto)"
                print(f"{(p['name'] + tag)[:26]:<26} {p['domain']:<10} {p['stack']:<15} {git_s:<18} {drift:<6} {p['last_backup']}")
        return 0
    if args.cmd == "search":
        if not catalog.has_cached_data():
            refresh_all()
        q = " ".join(args.query)
        res = catalog.search_all(q)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            for section in ("projects", "knowledge", "vaults", "services", "inbox"):
                rows = res.get(section) or []
                if not rows:
                    continue
                print(f"\n[{section.upper()}] ({len(rows)})")
                for r in rows[:10]:
                    label = r.get("title") or r.get("name") or r.get("id")
                    sub_txt = r.get("rel_display") or r.get("path") or r.get("detail") or ""
                    print(f"  - {label}  |  {sub_txt}")
        return 0
    if args.cmd == "vaults":
        if args.refresh or not catalog.has_cached_data():
            refresh_all(only=["vaults", "cloudsync", "conduit"])
        data = {"vaults": catalog.list_vaults(), "drives": catalog.list_drives(), "pipelines": catalog.list_pipelines()}
        if args.json:
            print(json.dumps(data, indent=2))
        else:
            print("DRIVES:")
            for d in data["drives"]:
                print(f"  {d['letter']}:  {util.human_size(d['free_bytes'])} free / {util.human_size(d['total_bytes'])} ({d['pct_used']}% used) [{d['status']}]")
            print("\nVAULTS:")
            for v in data["vaults"]:
                print(f"  [{v['status']:<7}] {v['name']:<32} {v['latest_write']:<17} {v['detail']}")
        return 0
    if args.cmd == "inbox":
        if args.refresh or not catalog.has_cached_data():
            refresh_all()
        items = catalog.list_inbox()
        if args.json:
            print(json.dumps(items, indent=2))
        else:
            if not items:
                print("Inbox clear — no items need attention.")
            for a in items:
                print(f"  [{a['severity'].upper():<8}] ({a['domain']}) {a['title']}")
                if a.get("detail"):
                    print(f"             {a['detail']}")
        return 0
    if args.cmd == "mcp":
        return mcp_server.run_stdio()
    if args.cmd == "open":
        if not args.app:
            status.list_apps()
            return 0
        status.open_app(args.app)
        return 0
    if args.cmd == "apps":
        status.list_apps()
        return 0
    if args.cmd == "doctor":
        return status.doctor()
    if args.cmd == "devices":
        devices = status._conduit_devices()
        if args.json:
            print(json.dumps(devices))
        else:
            for device in devices:
                state = "connected" if device.get("connected") else device.get("last_seen", "offline")
                print(f"  {device.get('name', 'device'):<20} {state}")
        return 0
    if args.cmd == "run":
        return taskengine.run_project_task(args.project, args.task)
    if args.cmd == "routine":
        routines = config.load().get("routines", {})
        if not args.name:
            if not routines:
                print("No routines configured.")
            for name, routine in routines.items():
                steps = routine.get("steps", []) if isinstance(routine, dict) else routine
                print(f"  {name:<20} {len(steps) if isinstance(steps, list) else 0} step(s)")
            return 0
        return taskengine.run_routine(args.name)
    if args.cmd == "recent":
        entries = operations.recent(args.limit)
        if args.json:
            print(json.dumps(entries))
        else:
            for entry in entries:
                subject = entry.get("project") or entry.get("task") or ""
                print(f"{entry['id']:>5}  {entry['status']:<11} {entry['kind']:<9} "
                      f"{subject:<15} {entry['started_at']}")
        return 0
    if args.cmd == "logs":
        entry = operations.get(args.operation_id)
        if not entry:
            print(f"Operation {args.operation_id} not found.")
            return 1
        path = Path(entry["log_path"])
        print(path.read_text(encoding="utf-8") if path.exists() else "No log available.", end="")
        return 0
    if args.cmd == "retry":
        return taskengine.retry(args.operation_id)
    if args.cmd == "config":
        raw = config.load_raw()
        if args.action == "validate":
            errors, warnings = config.validate(raw)
            for warning in warnings:
                print(f"WARNING: {warning}")
            for error in errors:
                print(f"ERROR: {error}")
            print("Configuration valid." if not errors else
                  f"Configuration invalid: {len(errors)} error(s).")
            return 1 if errors else 0
        if args.action in ("show", "export"):
            payload = json.dumps(raw, indent=2, ensure_ascii=False) + "\n"
            if args.action == "export" and args.path:
                atomic.write_text(Path(args.path), payload)
                print(f"Exported configuration -> {Path(args.path).resolve()}")
            else:
                print(payload, end="")
            return 0
        if args.action == "apply":
            if not args.path:
                print("Usage: hub config apply <json-file>")
                return 1
            candidate = atomic.load_json(Path(args.path), default=None)
            if not isinstance(candidate, dict):
                print("Configuration input is not valid JSON object.")
                return 1
            warnings = config.save_raw(candidate)
            print("Configuration applied atomically.")
            for warning in warnings:
                print(f"WARNING: {warning}")
            return 0
    if args.cmd == "bootstrap":
        return bootstrap.run(apply=args.apply,
                             install_watcher=args.install_watcher)
    if args.cmd == "diagnostics":
        return diagnostics.create_bundle(args.output,
                                         include_logs=args.include_logs)
    if args.cmd == "schedule":
        if args.action == "list":
            return scheduler.list_schedules()
        if not args.name:
            print(f"Usage: hub schedule {args.action} <routine>"
                  + (" --at HH:MM" if args.action == "install" else ""))
            return 1
        if args.action == "install":
            if not args.at_time:
                print("Schedule installation requires --at HH:MM.")
                return 1
            return scheduler.install(args.name, args.at_time)
        return scheduler.remove(args.name)
    if args.cmd == "watch":
        actions = {
            "install": watcher.install_task,
            "uninstall": watcher.uninstall_task,
            "start": watcher.start_detached,
            "stop": watcher.stop,
            "status": watcher.task_status,
        }
        return actions[args.action]()
    if args.cmd == "warmup":
        actions = {
            "install": watcher.install_warmup,
            "uninstall": watcher.uninstall_warmup,
            "status": watcher.warmup_status,
        }
        return actions[args.action]()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        print(f"[hub] ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
