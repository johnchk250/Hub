# Hub

Personal workflow control center: one command (`hub`) from any terminal for
building, deploying, backing up, syncing, and tracking all projects — plus a
native Windows GUI (`HubGui.exe`, ~21 KB WinForms compiled with the built-in
.NET Framework compiler).

## GUI

Double-click the `Hub` desktop shortcut (or `HubGui.exe`, or run `hub gui`).

Tabs:
1. **Dashboard:** Overview metrics, health doc counts, cloud-sync age, watcher controls, and per-project action buttons (`Build`, `Backup`, `Open folder`, `Rollback`).
2. **Health Docs:** Pending import list with diffs and actions (`Open document`, `Open folder`, `Ignore selected`, `Open Family Health Hub`).
3. **Apps:** Quick-launch grid for all configured workstations apps and tools.
4. **Activity:** Real-time streaming log of all running builds, backups, syncs, and background operations.
5. **Settings:** In-app visual manager for device/root variables, projects & build tasks, and app shortcuts. Allows complete zero-code reconfiguration and cross-device migration.

Health Docs actions: double-click or `Open document` to review a file, `Open folder` to reveal it, `Ignore selected` to dismiss non-records (reversible via the `Show ignored` view), `Open Family Health Hub` to do the actual import. Launch with `HubGui.exe 1` to open straight to this tab.

## Configuration & Cross-Device Migration

All configuration lives in `config.json` and supports recursive `${VAR}` and `%VAR%` environment/root variable expansion:

```json
{
  "variables": {
    "DEV_ROOT": "D:\\Developer",
    "MEGA_ROOT": "D:\\Documents\\MEGA\\Documents",
    "APPS_ROOT": "D:\\Developer\\Apps"
  },
  "projects": {
    "conduit": {
      "path": "${DEV_ROOT}\\Projects\\Conduit Synced",
      "tasks": {
        "build": {"command": "flutter build windows --release", "timeout_minutes": 30, "requires": ["flutter"], "outputs": ["build\\windows"]},
        "build:apk": {"command": "flutter build apk --release", "env": {"CI": "1"}}
      },
      "deploy_dir": "${APPS_ROOT}\\Release",
      "deploy_exe": "conduit.exe",
      "build_output": "build\\windows\\x64\\runner\\Release"
    }
  }
}
```

- **Migrating to a new PC/Drive:** Open the **Settings** tab in Hub GUI (or edit `"variables"` in `config.json`) and update your root paths (`DEV_ROOT`, `MEGA_ROOT`, `APPS_ROOT`). All dependent project paths, deployment targets, and watch directories update automatically.
- **Adding new projects:** Add any repository through the **Settings** tab or `config.json` with arbitrary shell build tasks.

Task values may be command strings or structured objects. Structured tasks can
declare `requires`, `timeout_minutes`, `outputs`, and `env`; the Settings editor
preserves this metadata when the displayed command is unchanged.

## Commands

| Command | What it does |
|---|---|
| `hub status` | Dashboard: git state, last build/backup per project, cloud-sync age, pending health docs, watcher state |
| `hub status --json` | Same data as JSON (used by the GUI) |
| `hub build <project>` | Runs project's configured build task -> deploys to release directory (if configured) -> auto source backup |
| `hub build <project> --apk` | Also runs the project's mobile/APK build task |
| `hub build all` | Builds all configured projects sequentially + summary |
| `hub rollback <project>` | Restores previous deployed release for supported projects |
| `hub backup [name\|all]` | Timestamped zip into `App Backups\Hub Archives\<project>\`, keeps last 5 |
| `hub backup --list` | Show existing archives |
| `hub sync` | Cloud Sync in preview mode (no changes) |
| `hub sync --apply` | Actually apply cloud mirror updates |
| `hub health` | Files present in MEGA Health but missing from the FHH vault (SHA-256 diff) |
| `hub health ignore <substring>` | Dismiss matching doc(s) from the pending list (files are never touched) |
| `hub health restore <substring>` | Bring dismissed doc(s) back to pending |
| `hub health ignored` | List dismissed documents |
| `hub health --json` / `--ignored --json` | JSON output for the GUI |
| `hub health --open` | Launches Family Health Hub |
| `hub open <app>` | Launch keyring / pocket / chatgpt / antigravity / opencode / conduit / fhh / cloudsync |
| `hub doctor` | Validate every configured path |
| `hub config validate` | Validate configuration without changing the active file |
| `hub config apply <file>` | Atomically validate and install a candidate configuration; rejected candidates leave the active config unchanged |
| `hub run <project> <task>` | Run any configured task with requirements, timeout, and output checks |
| `hub routine [name]` | List or run a repeatable cross-project workflow |
| `hub recent` / `hub logs <id>` / `hub retry <id>` | Inspect and retry durable operations |
| `hub restore <project> <archive> --to <new-dir>` | Safely restore a verified source archive without touching the live project |
| `hub bootstrap [--apply]` | Audit or repair the local runtime and compile the GUI |
| `hub diagnostics [output.zip]` | Create a sanitized support bundle; private logs are opt-in |
| `hub schedule list\|install\|remove` | Manage daily named-routine schedules |

## Watcher

`hub watch install` adds a Startup-folder entry so the health-doc watcher
starts at login. It polls `MEGA\Documents\Health` every 8 s by default and shows a
Windows toast when new documents appear.

- `hub watch start|stop` - control it manually
- `hub watch status` - autostart + running state
- stopping is lock-safe and only releases the single-instance watcher owned by Hub

Health docs flow: Hub stages pending documents into
`%LOCALAPPDATA%\FamilyHealthHub\hub_inbox.json`; `hub open fhh` (and the
GUI buttons) launch FHH deep-linked to its Inbox -> "Ready from Hub" tab,
where each document can be imported through FHH's own pipeline or ignored.
The ignore list is shared between both apps.

## Safety model

- Never touches `health.db` or anything inside FHH's own backup mirror;
  reconciliation is purely read-only SHA-256 comparison.
- Backups are verified additive zips plus a `_hub_manifest.txt` (branch, commit,
  dirty-file count). Retention keeps recent, daily, weekly, and monthly recovery
  points. Restore always targets a new directory
  (`hub restore <project> <archive> --to <new-dir>`), never overwriting a source.
- Deploys use atomic release directories and keep the previous verified release
  for rollback (`hub rollback <project>`).
- `hub sync` previews unless `--apply` is given.

## Operations and routines

Builds, backups, restores, deploy rollbacks, configured tasks, routines, and
cloud syncs write a durable operation journal. `hub recent` shows operation IDs, status, kind,
subject, start time, and log location; `hub retry <operation-id>` retries a
failed operation when its inputs are still valid. The GUI Activity tab displays
this compact history alongside live child output (live output is not persisted
as a complete transcript). Structured `routines` in configuration group named
tasks for repeatable workflows.

## Rebuilding the GUI

Run `.\build_gui.bat` (or double-click `build_gui.bat`) from the repository root.

Alternatively, compile with the in-box .NET Framework compiler directly (no SDK needed):

```powershell
& "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo `
  /target:winexe /out:HubGui.exe `
  /win32icon:assets\hub.ico `
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll `
  /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll `
  gui\HubGui.cs
```

The app icon lives in `assets/hub.ico` (a teal hub-and-spoke "control
center" motif, multi-resolution 16–256 px). It is generated dependency-free
from `tools/make_icon.py` (`python tools/make_icon.py`) and embedded into
`HubGui.exe` via `/win32icon`, so it appears in Explorer, the taskbar, the
window title bar, Alt-Tab, and any desktop shortcut that points at the exe.
The form loads it at runtime with `Icon.ExtractAssociatedIcon`.

## Development

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

All paths live in `config.json`. State (build/backup timestamps, hash caches)
lives in `%LOCALAPPDATA%\Hub\`.
