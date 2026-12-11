# Hub v3 — Workstation Control Plane

Local-first control plane for all your projects, data vaults, sync pipelines, handoffs, HTML calculators, and daily workflows — engineered to open in **~40 ms** like a local folder.

## Launching Hub v3

Double-click the **Hub** Desktop shortcut (`HubLauncher.exe`) or run `hub gui`.

- **Instant opening architecture:**
  - Closing the window (`X`) hides it cleanly to the Windows system tray, keeping the native WebView2 window resident in memory (use **Quit** in the sidebar footer or tray menu to exit completely).
  - `HubLauncher.exe` wakes the resident window natively via Win32 `ShowWindow` + `SetForegroundWindow` in **~40 ms** with zero Python boot delay.
  - `hub warmup install` enables silent tray warmup at Windows login.
  - `GET /` pre-inlines the full SQLite snapshot (`window.__HUB_BOOT__`) into HTML in **<10 ms**, so the Command Center paints synchronously with zero loading spinners while adapters refresh asynchronously over SSE.
- **Legacy v2 fallback:** `hub gui --legacy` still launches the original WinForms `HubGui.exe`.

## Views (`Ctrl+K` Global Command Palette)

1. **Command Center:** Storage headroom (`C:/D:/G:`), Conduit phone status, pending Health docs & Cloud Sync age, quick-launch strip, prioritized **Action Inbox**, and flagship/dirty projects.
2. **Projects:** Auto-discovers all projects across `D:\Developer\Projects` (17+ projects) with domain/stack/Git filters, **Deploy Drift** detection, cache sizes, and a slide-out **Project Detail Drawer** (`Build`, `APK`, `Backup`, `Rollback`, `Open Folder`, `Open Terminal`, project docs).
3. **Vaults & Sync:** Visual data-flow topology (`MEGA` → `Cloud Sync` → `OneDrive`/`GDrive`, `Phone` ↔ `Conduit` 5 folder pairs, `MEGA Health` → `FHH`, `CHP Staging` → `OneDrive Bridge`), read-only backup freshness SLAs, and drive storage cards.
4. **Queues & Work:** Pluggable sub-tabs for **Health Docs** (full Family Health Hub review/ignore/restore/deep-link flow), **CHP & Work** (`Desktop\Staging files`, CHP 3D `:8765`, Shift Open Issues `:8766`), and **Routines, Modes & Startup** (`Internet Mode`, `Print Mode (HP)`, local services).
5. **Knowledge & Tools:** SQLite **FTS5** instant full-text search across markdown handoffs, project docs (with built-in Markdown Reader), standalone HTML calculators, and desktop apps.
6. **Activity & Settings:** Live **SSE streaming terminal** + full persisted operation logs (`operations.db`) + `Retry`, live `Doctor`, adapter timing table, and atomic validated `config.json` editor.

## Key CLI Commands

| Command | What it does |
|---|---|
| `hub gui [--view <name>] [--minimized] [--legacy]` | Instant-wake Hub v3 desktop shell (or legacy WinForms GUI) |
| `hub warmup install\|uninstall\|status` | Manage silent login tray warmup for instant first-click open |
| `hub discover [--refresh] [--json]` | List all configured + auto-discovered projects, Git state & deploy drift |
| `hub search <query> [--json]` | Instant FTS5 search across projects, handoffs, HTML tools, vaults, apps |
| `hub vaults [--refresh] [--json]` | Show drives, read-only vault freshness SLAs, and sync pipelines |
| `hub inbox [--refresh] [--json]` | Show unified prioritized workstation Action Inbox |
| `hub refresh [adapter ...]` | Run all (or selected) adapters in parallel into `catalog.db` |
| `hub serve [--port 8770] [--open]` | Run Hub v3 loopback web server headlessly |
| `hub mcp` | Start read-only JSON-RPC 2.0 MCP stdio server for Antigravity / Codex / OpenCode |
| `hub status [--json]` / `hub doctor` | v2-compatible CLI status dashboard & path validator |
| `hub build <project> [--apk]` / `hub rollback <project>` | Build, atomic deploy, and auto source backup |
| `hub backup [project\|all]` / `hub restore ...` | CRC-verified archives with GFS retention & safe non-destructive restore |
| `hub sync [--apply]` | Cloud Sync preview (default) or apply with full captured logs |
| `hub health [ignore\|restore\|ignored] [--open]` | Read-only MEGA Health vs FHH vault SHA-256 reconciliation |
| `hub watch install\|uninstall\|start\|stop\|status` | Single-instance MEGA Health toast watcher |
| `hub recent` / `hub logs <id>` / `hub retry <id>` | Inspect full persisted operation logs and retry failed runs |

## Building & Testing

```powershell
.\build_launcher.bat                                         # Compile native HubLauncher.exe
.venv\Scripts\python.exe -m unittest discover -s tests -v    # Run v1 + v2 + v3 test suite
```

All state (`catalog.db`, `operations.db`, `logs/`, `daemon.json`, `health_index.json`) lives in `%LOCALAPPDATA%\Hub\`.
