"""Unified SQLite + FTS5 workstation catalog for Hub v3.

All UI reads hit this local WAL database (<5 ms) so the homepage paints
immediately with zero blocking on git subprocesses or disk scans. Background
adapters refresh tables asynchronously and notify connected clients.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import config

_schema_lock = threading.Lock()
_schema_ready_path = None


def db_path() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "catalog.db"


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path()), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA busy_timeout=10000")
    return con


@contextmanager
def _db():
    con = _connect()
    try:
        with con:
            yield con
    finally:
        con.close()


def _ensure_schema():
    global _schema_ready_path
    current = str(db_path().resolve())
    if _schema_ready_path == current:
        return
    with _schema_lock:
        if _schema_ready_path == current:
            return
        with _db() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL,
                    domain TEXT NOT NULL DEFAULT 'core',
                    lifecycle TEXT NOT NULL DEFAULT 'active',
                    stack TEXT NOT NULL DEFAULT 'unknown',
                    configured INTEGER NOT NULL DEFAULT 0,
                    exists_flag INTEGER NOT NULL DEFAULT 1,
                    is_repo INTEGER NOT NULL DEFAULT 0,
                    branch TEXT DEFAULT '',
                    commit_hash TEXT DEFAULT '',
                    commit_date TEXT DEFAULT '',
                    commit_subject TEXT DEFAULT '',
                    dirty INTEGER NOT NULL DEFAULT 0,
                    dirty_sample_json TEXT DEFAULT '[]',
                    ahead INTEGER NOT NULL DEFAULT 0,
                    behind INTEGER NOT NULL DEFAULT 0,
                    remote_url TEXT DEFAULT '',
                    deploy_path TEXT DEFAULT '',
                    deploy_mtime TEXT DEFAULT '',
                    deploy_drift INTEGER NOT NULL DEFAULT 0,
                    last_build TEXT DEFAULT 'never',
                    last_backup TEXT DEFAULT 'never',
                    backup_count INTEGER NOT NULL DEFAULT 0,
                    cache_bytes INTEGER NOT NULL DEFAULT 0,
                    total_bytes INTEGER NOT NULL DEFAULT 0,
                    ports_json TEXT DEFAULT '[]',
                    tasks_json TEXT DEFAULT '{}',
                    docs_json TEXT DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS vaults (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL,
                    domain TEXT NOT NULL DEFAULT 'personal',
                    ownership TEXT NOT NULL DEFAULT 'read-only-external',
                    status TEXT NOT NULL DEFAULT 'healthy',
                    file_count INTEGER NOT NULL DEFAULT 0,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    latest_write TEXT DEFAULT '',
                    latest_file TEXT DEFAULT '',
                    sla_days INTEGER DEFAULT 0,
                    age_days REAL DEFAULT 0,
                    detail TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pipelines (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    source_label TEXT NOT NULL,
                    target_label TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    domain TEXT NOT NULL DEFAULT 'personal',
                    status TEXT NOT NULL DEFAULT 'healthy',
                    last_run TEXT DEFAULT '',
                    last_verify TEXT DEFAULT '',
                    pending_count INTEGER NOT NULL DEFAULT 0,
                    trash_count INTEGER NOT NULL DEFAULT 0,
                    detail TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS knowledge_items (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    domain TEXT NOT NULL DEFAULT 'dev',
                    project_id TEXT DEFAULT '',
                    path TEXT NOT NULL,
                    rel_display TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    modified_at TEXT DEFAULT '',
                    snippet TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                    id UNINDEXED,
                    title,
                    kind,
                    domain,
                    rel_display,
                    snippet
                );

                CREATE TABLE IF NOT EXISTS services_apps (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    domain TEXT NOT NULL DEFAULT 'dev',
                    target TEXT NOT NULL,
                    args_json TEXT DEFAULT '[]',
                    port INTEGER DEFAULT 0,
                    running INTEGER NOT NULL DEFAULT 0,
                    exists_flag INTEGER NOT NULL DEFAULT 1,
                    conflict_with TEXT DEFAULT '',
                    detail TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS action_items (
                    id TEXT PRIMARY KEY,
                    severity TEXT NOT NULL,
                    domain TEXT NOT NULL DEFAULT 'dev',
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT DEFAULT '',
                    action_type TEXT DEFAULT '',
                    action_payload_json TEXT DEFAULT '{}',
                    source_adapter TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS drives (
                    letter TEXT PRIMARY KEY,
                    root TEXT NOT NULL,
                    total_bytes INTEGER NOT NULL DEFAULT 0,
                    used_bytes INTEGER NOT NULL DEFAULT 0,
                    free_bytes INTEGER NOT NULL DEFAULT 0,
                    pct_used REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'healthy',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS devices (
                    device_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    platform TEXT NOT NULL DEFAULT 'android',
                    connected INTEGER NOT NULL DEFAULT 0,
                    battery_pct INTEGER,
                    power_state TEXT DEFAULT 'unknown',
                    storage_free_gb REAL,
                    storage_total_gb REAL,
                    folder_pairs_count INTEGER NOT NULL DEFAULT 0,
                    last_seen TEXT DEFAULT 'never',
                    last_sync TEXT DEFAULT 'never',
                    pairs_json TEXT DEFAULT '[]',
                    recent_files_json TEXT DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS adapter_runs (
                    adapter_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    summary TEXT DEFAULT '',
                    error TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ui_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)
        _schema_ready_path = current


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def get_meta(key: str, default=None):
    _ensure_schema()
    with _db() as con:
        row = con.execute("SELECT value FROM ui_meta WHERE key=?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except Exception:
        return default


def set_meta(key: str, value) -> None:
    _ensure_schema()
    with _db() as con:
        con.execute(
            "INSERT OR REPLACE INTO ui_meta(key, value) VALUES (?, ?)",
            (key, json.dumps(value, ensure_ascii=False)),
        )


def save_adapter_snapshot(adapter_id: str, snapshot: dict, duration_ms: int,
                          error: str = "") -> None:
    """Atomically replace records owned by this adapter snapshot."""
    _ensure_schema()
    now = _now()
    with _db() as con:
        if "projects" in snapshot and snapshot["projects"] is not None:
            con.execute("DELETE FROM projects")
            for p in snapshot["projects"]:
                con.execute("""
                    INSERT OR REPLACE INTO projects (
                        id, name, path, domain, lifecycle, stack, configured, exists_flag,
                        is_repo, branch, commit_hash, commit_date, commit_subject,
                        dirty, dirty_sample_json, ahead, behind, remote_url,
                        deploy_path, deploy_mtime, deploy_drift, last_build, last_backup,
                        backup_count, cache_bytes, total_bytes, ports_json, tasks_json,
                        docs_json, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    p["id"], p["name"], p["path"], p.get("domain", "core"),
                    p.get("lifecycle", "active"), p.get("stack", "unknown"),
                    int(bool(p.get("configured"))), int(bool(p.get("exists", True))),
                    int(bool(p.get("is_repo"))), p.get("branch", ""),
                    p.get("commit_hash", ""), p.get("commit_date", ""),
                    p.get("commit_subject", ""), int(p.get("dirty", 0)),
                    json.dumps(p.get("dirty_sample", []), ensure_ascii=False),
                    int(p.get("ahead", 0)), int(p.get("behind", 0)),
                    p.get("remote_url", ""), p.get("deploy_path", ""),
                    p.get("deploy_mtime", ""), int(bool(p.get("deploy_drift"))),
                    p.get("last_build", "never"), p.get("last_backup", "never"),
                    int(p.get("backup_count", 0)), int(p.get("cache_bytes", 0)),
                    int(p.get("total_bytes", 0)),
                    json.dumps(p.get("ports", []), ensure_ascii=False),
                    json.dumps(p.get("tasks", {}), ensure_ascii=False),
                    json.dumps(p.get("docs", []), ensure_ascii=False),
                    now,
                ))

        if "vaults" in snapshot and snapshot["vaults"] is not None:
            ids_to_clear = snapshot.get("replace_vault_prefix")
            if ids_to_clear == "*":
                con.execute("DELETE FROM vaults")
            elif ids_to_clear:
                con.execute("DELETE FROM vaults WHERE id LIKE ?", (ids_to_clear + "%",))
            for v in snapshot["vaults"]:
                con.execute("""
                    INSERT OR REPLACE INTO vaults (
                        id, name, path, domain, ownership, status, file_count,
                        size_bytes, latest_write, latest_file, sla_days, age_days,
                        detail, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    v["id"], v["name"], v["path"], v.get("domain", "personal"),
                    v.get("ownership", "read-only-external"), v.get("status", "healthy"),
                    int(v.get("file_count", 0)), int(v.get("size_bytes", 0)),
                    v.get("latest_write", ""), v.get("latest_file", ""),
                    int(v.get("sla_days", 0)), float(v.get("age_days", 0.0)),
                    v.get("detail", ""), now,
                ))

        if "pipelines" in snapshot and snapshot["pipelines"] is not None:
            prefix = snapshot.get("replace_pipeline_prefix")
            if prefix == "*":
                con.execute("DELETE FROM pipelines")
            elif prefix:
                con.execute("DELETE FROM pipelines WHERE id LIKE ?", (prefix + "%",))
            for pl in snapshot["pipelines"]:
                con.execute("""
                    INSERT OR REPLACE INTO pipelines (
                        id, name, source_label, target_label, provider, domain,
                        status, last_run, last_verify, pending_count, trash_count,
                        detail, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    pl["id"], pl["name"], pl["source_label"], pl["target_label"],
                    pl["provider"], pl.get("domain", "personal"),
                    pl.get("status", "healthy"), pl.get("last_run", ""),
                    pl.get("last_verify", ""), int(pl.get("pending_count", 0)),
                    int(pl.get("trash_count", 0)), pl.get("detail", ""), now,
                ))

        if "knowledge" in snapshot and snapshot["knowledge"] is not None:
            con.execute("DELETE FROM knowledge_items")
            con.execute("DELETE FROM knowledge_fts")
            for k in snapshot["knowledge"]:
                con.execute("""
                    INSERT OR REPLACE INTO knowledge_items (
                        id, title, kind, domain, project_id, path, rel_display,
                        size_bytes, modified_at, snippet, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    k["id"], k["title"], k["kind"], k.get("domain", "dev"),
                    k.get("project_id", ""), k["path"], k["rel_display"],
                    int(k.get("size_bytes", 0)), k.get("modified_at", ""),
                    k.get("snippet", ""), now,
                ))
                con.execute("""
                    INSERT INTO knowledge_fts (id, title, kind, domain, rel_display, snippet)
                    VALUES (?,?,?,?,?,?)
                """, (
                    k["id"], k["title"], k["kind"], k.get("domain", "dev"),
                    k["rel_display"], k.get("snippet", ""),
                ))

        if "services" in snapshot and snapshot["services"] is not None:
            con.execute("DELETE FROM services_apps")
            for s in snapshot["services"]:
                con.execute("""
                    INSERT OR REPLACE INTO services_apps (
                        id, name, kind, domain, target, args_json, port, running,
                        exists_flag, conflict_with, detail, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    s["id"], s["name"], s["kind"], s.get("domain", "dev"),
                    s["target"], json.dumps(s.get("args", []), ensure_ascii=False),
                    int(s.get("port", 0)), int(bool(s.get("running"))),
                    int(bool(s.get("exists", True))), s.get("conflict_with", ""),
                    s.get("detail", ""), now,
                ))

        if "drives" in snapshot and snapshot["drives"] is not None:
            con.execute("DELETE FROM drives")
            for d in snapshot["drives"]:
                con.execute("""
                    INSERT OR REPLACE INTO drives (
                        letter, root, total_bytes, used_bytes, free_bytes,
                        pct_used, status, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?)
                """, (
                    d["letter"], d["root"], int(d["total_bytes"]),
                    int(d["used_bytes"]), int(d["free_bytes"]),
                    float(d["pct_used"]), d.get("status", "healthy"), now,
                ))

        if "devices" in snapshot and snapshot["devices"] is not None:
            con.execute("DELETE FROM devices")
            for dev in snapshot["devices"]:
                con.execute("""
                    INSERT OR REPLACE INTO devices (
                        device_id, name, platform, connected, battery_pct,
                        power_state, storage_free_gb, storage_total_gb,
                        folder_pairs_count, last_seen, last_sync, pairs_json,
                        recent_files_json, updated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    dev["device_id"], dev["name"], dev.get("platform", "android"),
                    int(bool(dev.get("connected"))), dev.get("battery_pct"),
                    dev.get("power_state", "unknown"), dev.get("storage_free_gb"),
                    dev.get("storage_total_gb"), int(dev.get("folder_pairs_count", 0)),
                    dev.get("last_seen", "never"), dev.get("last_sync", "never"),
                    json.dumps(dev.get("pairs", []), ensure_ascii=False),
                    json.dumps(dev.get("recent_files", []), ensure_ascii=False),
                    now,
                ))

        # Action items are scoped strictly per adapter so each adapter owns its alerts.
        con.execute("DELETE FROM action_items WHERE source_adapter=?", (adapter_id,))
        for act in snapshot.get("actions", []):
            con.execute("""
                INSERT OR REPLACE INTO action_items (
                    id, severity, domain, category, title, detail,
                    action_type, action_payload_json, source_adapter, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
            """, (
                act["id"], act.get("severity", "info"), act.get("domain", "dev"),
                act.get("category", "general"), act["title"], act.get("detail", ""),
                act.get("action_type", ""),
                json.dumps(act.get("action_payload", {}), ensure_ascii=False),
                adapter_id, now,
            ))

        con.execute("""
            INSERT OR REPLACE INTO adapter_runs (
                adapter_id, status, duration_ms, summary, error, updated_at
            ) VALUES (?,?,?,?,?,?)
        """, (
            adapter_id, "error" if error else "ok", int(duration_ms),
            snapshot.get("summary", ""), error, now,
        ))


def _decode_project(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["configured"] = bool(d["configured"])
    d["exists"] = bool(d.pop("exists_flag"))
    d["is_repo"] = bool(d["is_repo"])
    d["deploy_drift"] = bool(d["deploy_drift"])
    d["dirty_sample"] = json.loads(d.pop("dirty_sample_json") or "[]")
    d["ports"] = json.loads(d.pop("ports_json") or "[]")
    d["tasks"] = json.loads(d.pop("tasks_json") or "{}")
    d["docs"] = json.loads(d.pop("docs_json") or "[]")
    return d


def _decode_service(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["args"] = json.loads(d.pop("args_json") or "[]")
    d["running"] = bool(d["running"])
    d["exists"] = bool(d.pop("exists_flag"))
    return d


def _decode_device(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["connected"] = bool(d["connected"])
    d["pairs"] = json.loads(d.pop("pairs_json") or "[]")
    d["recent_files"] = json.loads(d.pop("recent_files_json") or "[]")
    return d


def _decode_action(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["action_payload"] = json.loads(d.pop("action_payload_json") or "{}")
    return d


def list_projects(domain: str | None = None, query: str | None = None) -> list[dict]:
    _ensure_schema()
    sql = "SELECT * FROM projects"
    clauses, args = [], []
    if domain and domain != "all":
        clauses.append("domain = ?")
        args.append(domain)
    if query:
        like = f"%{query.strip().lower()}%"
        clauses.append("(LOWER(name) LIKE ? OR LOWER(id) LIKE ? OR LOWER(stack) LIKE ? OR LOWER(path) LIKE ?)")
        args.extend([like, like, like, like])
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY configured DESC, dirty DESC, deploy_drift DESC, LOWER(name) ASC"
    with _db() as con:
        return [_decode_project(r) for r in con.execute(sql, args).fetchall()]


def get_project(project_id: str) -> dict | None:
    _ensure_schema()
    with _db() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    return _decode_project(row) if row else None


def list_vaults(domain: str | None = None) -> list[dict]:
    _ensure_schema()
    sql = "SELECT * FROM vaults"
    args = []
    if domain and domain != "all":
        sql += " WHERE domain = ?"
        args.append(domain)
    sql += " ORDER BY CASE status WHEN 'critical' THEN 0 WHEN 'warn' THEN 1 WHEN 'stale' THEN 2 ELSE 3 END, LOWER(name) ASC"
    with _db() as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def list_pipelines(domain: str | None = None) -> list[dict]:
    _ensure_schema()
    sql = "SELECT * FROM pipelines"
    args = []
    if domain and domain != "all":
        sql += " WHERE domain = ?"
        args.append(domain)
    sql += " ORDER BY LOWER(name) ASC"
    with _db() as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def list_inbox(domain: str | None = None) -> list[dict]:
    _ensure_schema()
    sql = "SELECT * FROM action_items"
    args = []
    if domain and domain != "all":
        sql += " WHERE domain = ?"
        args.append(domain)
    sql += " ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, LOWER(title) ASC"
    with _db() as con:
        return [_decode_action(r) for r in con.execute(sql, args).fetchall()]


def list_knowledge(kind: str | None = None, query: str | None = None, limit: int = 120) -> list[dict]:
    _ensure_schema()
    limit = max(1, min(int(limit), 500))
    with _db() as con:
        if query and query.strip():
            # Build safe FTS5 prefix tokens
            tokens = [t for t in "".join(ch if ch.isalnum() or ch in "_-" else " " for ch in query).split() if t]
            if tokens:
                fts_expr = " AND ".join(f'"{t}"*' for t in tokens)
                sql = """
                    SELECT k.* FROM knowledge_fts f
                    JOIN knowledge_items k ON k.id = f.id
                    WHERE knowledge_fts MATCH ?
                """
                args = [fts_expr]
                if kind and kind != "all":
                    sql += " AND k.kind = ?"
                    args.append(kind)
                sql += " ORDER BY rank LIMIT ?"
                args.append(limit)
                try:
                    return [dict(r) for r in con.execute(sql, args).fetchall()]
                except sqlite3.OperationalError:
                    pass
            like = f"%{query.strip().lower()}%"
            sql = "SELECT * FROM knowledge_items WHERE (LOWER(title) LIKE ? OR LOWER(rel_display) LIKE ? OR LOWER(snippet) LIKE ?)"
            args = [like, like, like]
            if kind and kind != "all":
                sql += " AND kind = ?"
                args.append(kind)
            sql += " ORDER BY modified_at DESC LIMIT ?"
            args.append(limit)
            return [dict(r) for r in con.execute(sql, args).fetchall()]

        sql = "SELECT * FROM knowledge_items"
        args = []
        if kind and kind != "all":
            sql += " WHERE kind = ?"
            args.append(kind)
        sql += " ORDER BY modified_at DESC, LOWER(title) ASC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def list_services(kind: str | None = None) -> list[dict]:
    _ensure_schema()
    sql = "SELECT * FROM services_apps"
    args = []
    if kind and kind != "all":
        sql += " WHERE kind = ?"
        args.append(kind)
    sql += " ORDER BY CASE kind WHEN 'service' THEN 0 WHEN 'mode' THEN 1 WHEN 'app' THEN 2 ELSE 3 END, LOWER(name) ASC"
    with _db() as con:
        return [_decode_service(r) for r in con.execute(sql, args).fetchall()]


def list_drives() -> list[dict]:
    _ensure_schema()
    with _db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM drives ORDER BY letter ASC").fetchall()]


def list_devices() -> list[dict]:
    _ensure_schema()
    with _db() as con:
        return [_decode_device(r) for r in con.execute("SELECT * FROM devices ORDER BY connected DESC, LOWER(name) ASC").fetchall()]


def list_adapter_runs() -> list[dict]:
    _ensure_schema()
    with _db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM adapter_runs ORDER BY adapter_id ASC").fetchall()]


def search_all(query: str, limit: int = 30) -> dict:
    """Unified Ctrl+K search across projects, vaults, knowledge FTS5, services/apps, and inbox."""
    q = (query or "").strip().lower()
    if not q:
        return {
            "projects": list_projects()[:8],
            "knowledge": list_knowledge(limit=8),
            "services": list_services()[:8],
            "vaults": list_vaults()[:6],
            "inbox": list_inbox()[:6],
        }
    projects = list_projects(query=q)[:limit]
    knowledge = list_knowledge(query=q, limit=limit)
    services = [s for s in list_services() if q in s["name"].lower() or q in s["target"].lower() or q in s["kind"].lower()][:limit]
    vaults = [v for v in list_vaults() if q in v["name"].lower() or q in v["path"].lower() or q in v["detail"].lower()][:limit]
    inbox = [a for a in list_inbox() if q in a["title"].lower() or q in a["detail"].lower() or q in a["category"].lower()][:limit]
    return {
        "projects": projects,
        "knowledge": knowledge,
        "services": services,
        "vaults": vaults,
        "inbox": inbox,
    }


def has_cached_data() -> bool:
    _ensure_schema()
    with _db() as con:
        row = con.execute("SELECT COUNT(*) AS c FROM adapter_runs").fetchone()
    return bool(row and row["c"] > 0)


def get_overview() -> dict:
    """Fast single-connection snapshot (<5 ms) used to inline-hydrate the UI homepage."""
    from . import operations, watcher
    _ensure_schema()
    with _db() as con:
        projects = [_decode_project(r) for r in con.execute(
            "SELECT * FROM projects ORDER BY configured DESC, dirty DESC, deploy_drift DESC, LOWER(name) ASC"
        ).fetchall()]
        vaults = [dict(r) for r in con.execute(
            "SELECT * FROM vaults ORDER BY CASE status WHEN 'critical' THEN 0 WHEN 'warn' THEN 1 WHEN 'stale' THEN 2 ELSE 3 END, LOWER(name) ASC"
        ).fetchall()]
        pipelines = [dict(r) for r in con.execute(
            "SELECT * FROM pipelines ORDER BY LOWER(name) ASC"
        ).fetchall()]
        inbox = [_decode_action(r) for r in con.execute(
            "SELECT * FROM action_items ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, LOWER(title) ASC"
        ).fetchall()]
        drives = [dict(r) for r in con.execute(
            "SELECT * FROM drives ORDER BY letter ASC"
        ).fetchall()]
        devices = [_decode_device(r) for r in con.execute(
            "SELECT * FROM devices ORDER BY connected DESC, LOWER(name) ASC"
        ).fetchall()]
        services = [_decode_service(r) for r in con.execute(
            "SELECT * FROM services_apps ORDER BY CASE kind WHEN 'service' THEN 0 WHEN 'mode' THEN 1 WHEN 'app' THEN 2 ELSE 3 END, LOWER(name) ASC"
        ).fetchall()]
        adapters = [dict(r) for r in con.execute(
            "SELECT * FROM adapter_runs ORDER BY adapter_id ASC"
        ).fetchall()]
        knowledge_counts = {
            r["kind"]: r["c"]
            for r in con.execute("SELECT kind, COUNT(*) AS c FROM knowledge_items GROUP BY kind").fetchall()
        }
        knowledge_top = [dict(r) for r in con.execute(
            "SELECT * FROM knowledge_items ORDER BY modified_at DESC, LOWER(title) ASC LIMIT 120"
        ).fetchall()]
    recent_ops = operations.recent(25)
    watcher_pid = watcher._watcher_pid()
    raw_cfg = config.load_raw()
    errors, warnings = config.validate(raw_cfg)
    routines = []
    for name, routine in raw_cfg.get("routines", {}).items():
        steps = routine.get("steps", []) if isinstance(routine, dict) else routine
        routines.append({"name": name, "step_count": len(steps) if isinstance(steps, list) else 0, "steps": steps})

    last_refresh = max((a["updated_at"] for a in adapters if a.get("updated_at")), default="")
    return {
        "schema_version": 3,
        "generated_at": _now(),
        "last_refresh": last_refresh,
        "watcher_running": watcher_pid is not None,
        "watcher_pid": watcher_pid or 0,
        "summary": {
            "projects_total": len(projects),
            "projects_configured": sum(1 for p in projects if p["configured"]),
            "projects_dirty": sum(1 for p in projects if p["dirty"] > 0),
            "projects_drift": sum(1 for p in projects if p["deploy_drift"]),
            "vaults_total": len(vaults),
            "vaults_attention": sum(1 for v in vaults if v["status"] in ("critical", "warn", "stale")),
            "inbox_total": len(inbox),
            "inbox_critical": sum(1 for a in inbox if a["severity"] == "critical"),
            "inbox_warn": sum(1 for a in inbox if a["severity"] == "warn"),
            "knowledge_counts": knowledge_counts,
        },
        "projects": projects,
        "vaults": vaults,
        "pipelines": pipelines,
        "inbox": inbox,
        "drives": drives,
        "devices": devices,
        "services": services,
        "knowledge": knowledge_top,
        "routines": routines,
        "recent_operations": recent_ops,
        "adapters": adapters,
        "config_health": {"errors": errors, "warnings": warnings},
    }
