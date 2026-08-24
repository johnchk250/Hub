# Hub - agent notes

- Hub is a Python CLI controlling the user's whole workstation workflow,
  with a native WinForms GUI (`gui/HubGui.cs` -> `HubGui.exe`, compiled via
  `build_gui.bat` using the in-box .NET Framework `csc.exe`).
- Entry point: `hub.py`; logic in `hubcore/` (config, util, builds, backups,
  healthsync, status, notify, watcher).
- The GUI has 5 tabs: Dashboard, Health Docs, Apps, Activity, and Settings.
- The GUI talks to the CLI through `hub status --json` / `hub health --json`
  and runs actions as `hub <verb>` subprocesses. Keep those JSON contracts
  stable when editing status/health output.
- Config: `config.json` supports a top-level `"variables"` map (e.g. `DEV_ROOT`,
  `MEGA_ROOT`, `APPS_ROOT`) and resolves `${VAR}` and `%VAR%` recursively
  against both config variables and `os.environ`.
- Builds execute generic tasks defined in `projects[name]["tasks"]` (e.g.
  `tasks["build"]`, `tasks["build:apk"]`) with automatic fallbacks. Successful
  builds chain an automatic source backup.
- GUI Settings hub directly manages `config.json` variables, projects, and apps
  with live reloads via `config.load(reload=True)`.
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v`
  (all tests are read-only against real folders).
- Never write inside `D:\Documents\MEGA\Documents\Recovery and Backups\App
  Backups\FamilyHealthHub` - that mirror is owned by the FamilyHealthHub app.
  Hub archives go under `App Backups\Hub Archives\<project>\`.
- Health pending detection is SHA-256 set-difference between
  `MEGA\Documents\Health` and `%LOCALAPPDATA%\FamilyHealthHub\medical_files`;
  signature caches live in `%LOCALAPPDATA%\Hub\health_index.json`.
- Hub writes the handoff manifest to
  `%LOCALAPPDATA%\FamilyHealthHub\hub_inbox.json` (items + shared ignored
  list). FHH reads/ignores/imports through its own API (`/api/hub/*`).
  Never write that file while preserving stale items: always regenerate
  items via `healthsync.stage_manifest()`, preserving `ignored`.
- `open_app("fhh")` stages the manifest and deep-links FHH via
  `desktop.py --view inbox:hub` (fragment contract: `token|view`).
- The watcher must stay single-instance (lock file with pid) and lightweight.

