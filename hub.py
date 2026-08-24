import argparse
import subprocess
import sys
from pathlib import Path

from hubcore import backups, builds, config, healthsync, status, watcher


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

    p_bk = sub.add_parser("backup", help="Create versioned source backup")
    p_bk.add_argument("project", nargs="?", default="all",
                      help="Project name or 'all'")
    p_bk.add_argument("--list", action="store_true", help="List existing archives")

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

    p_g = sub.add_parser("gui", help="Launch the native Hub GUI")

    p_open = sub.add_parser("open", help="Launch an app (keyring, pocket, chatgpt...)")
    p_open.add_argument("app", nargs="?", default=None,
                        help="App name; omit to list known apps")
    sub.add_parser("apps", help="List launchable apps")

    sub.add_parser("doctor", help="Validate all configured paths")

    p_w = sub.add_parser("watch", help="Health-doc watcher service")
    p_w.add_argument("action", choices=["install", "uninstall", "start", "stop", "status"])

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
        return builds.rollback(args.project)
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
        exe = Path(__file__).resolve().parent / "HubGui.exe"
        if exe.exists():
            subprocess.Popen([str(exe)], close_fds=True)
        else:
            print(f"[hub] GUI not built yet: {exe} not found.")
        return 0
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
    if args.cmd == "watch":
        actions = {
            "install": watcher.install_task,
            "uninstall": watcher.uninstall_task,
            "start": watcher.start_detached,
            "stop": watcher.stop,
            "status": watcher.task_status,
        }
        return actions[args.action]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
