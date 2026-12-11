# Hub - agent notes

- Hub v3 is a local-first Workstation Control Plane controlling the user's
  projects, vaults, sync pipelines, knowledge/handoffs, and workflows.
- Entry points:
  - CLI: `hub.py` (globally via `hub.cmd`)
  - Desktop UI (v3): `desktop.py` (pywebview WebView2 resident shell) launched
    via `HubLauncher.exe` (compiled from `gui/HubLauncher.cs` via
    `build_launcher.bat`, ~15–40 ms Win32 instant wake on warm resident window).
  - Legacy fallback GUI (v2): `HubGui.exe` (`gui/HubGui.cs` via `build_gui.bat`,
    reachable via `hub gui --legacy`).
- Core logic lives in `hubcore/`:
  - `config.py` (config_version 1–3, `${VAR}`/`%VAR%` expansion, atomic writes)
  - `catalog.py` (WAL SQLite + FTS5 persistent catalog at `%LOCALAPPDATA%\Hub\catalog.db`)
  - `adapters/` (pluggable parallel adapters: `projects`, `vaults`, `cloudsync`,
    `conduit`, `health`, `chp`, `knowledge`, `services`)
  - `server.py` (loopback `127.0.0.1:8770` token-authenticated HTTP + SSE API;
    inlines `window.__HUB_BOOT__` directly into `web/index.html` for 0 ms paint)
  - `mcp_server.py` (read-only JSON-RPC 2.0 stdio MCP server via `hub mcp`)
  - `builds.py`, `backups.py`, `healthsync.py`, `operations.py`, `taskengine.py`,
    `status.py`, `watcher.py`, `scheduler.py`, `locks.py`, `atomic.py`, `util.py`.
- Keep v2 CLI JSON contracts (`hub status --json`, `hub health --json`) stable
  when editing status/health output.
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v`
  (all tests are read-only against real folders).
- **Safety invariants (NEVER violate):**
  - Never write inside `D:\Documents\MEGA\Documents` (especially
    `Recovery and Backups\App Backups\FamilyHealthHub`, owned by FHH).
    Hub archives go under `App Backups\Hub Archives\<project>\`.
  - Health pending detection is read-only SHA-256 diff between
    `MEGA\Documents\Health` and `%LOCALAPPDATA%\FamilyHealthHub\medical_files`;
    manifest handoff lives at `%LOCALAPPDATA%\FamilyHealthHub\hub_inbox.json`
    (always regenerated via `healthsync.stage_manifest()`, preserving `ignored`).
  - `open_app("fhh")` stages the manifest and deep-links FHH via
    `desktop.py --view inbox:hub`.
  - All external vaults (Conduit, Finance OS, Aegis, My Expense, Bitwarden, CHP)
    are strictly read-only.
  - Watcher & resident desktop shell stay single-instance via `locks.py`.
