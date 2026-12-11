import json
import queue
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import config

_schema_lock = threading.Lock()
_schema_ready_path = None
_sub_lock = threading.Lock()
_subscribers: list[queue.Queue] = []


def subscribe():
    q = queue.Queue(maxsize=500)
    with _sub_lock:
        _subscribers.append(q)
    return q


def unsubscribe(q):
    with _sub_lock:
        try:
            _subscribers.remove(q)
        except ValueError:
            pass


def publish_event(event):
    with _sub_lock:
        targets = list(_subscribers)
    for q in targets:
        try:
            q.put_nowait(event)
        except queue.Full:
            try:
                q.get_nowait()
                q.put_nowait(event)
            except Exception:
                pass


def db_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "operations.db"


def _connect():
    con = sqlite3.connect(str(db_path()), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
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
    current_path = str(db_path().resolve())
    if _schema_ready_path == current_path:
        return
    with _schema_lock:
        if _schema_ready_path == current_path:
            return
        with _db() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS operations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    project TEXT,
                    task TEXT,
                    status TEXT NOT NULL,
                    phase TEXT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    duration_ms INTEGER,
                    exit_code INTEGER,
                    message TEXT,
                    log_path TEXT,
                    request_json TEXT
                )
            """)
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_operations_started "
                "ON operations(started_at DESC)"
            )
        _schema_ready_path = current_path


def _log_path(operation_id):
    root = config.DATA_DIR / "logs"
    root.mkdir(parents=True, exist_ok=True)
    return root / f"operation-{operation_id}.log"


def start(kind, *, project=None, task=None, request=None):
    _ensure_schema()
    started = datetime.now().isoformat(timespec="milliseconds")
    with _db() as con:
        cur = con.execute(
            "INSERT INTO operations(kind, project, task, status, phase, started_at, request_json) "
            "VALUES (?, ?, ?, 'running', 'starting', ?, ?)",
            (kind, project, task, started,
             json.dumps(request or {}, ensure_ascii=False)),
        )
        operation_id = cur.lastrowid
        log_path = _log_path(operation_id)
        con.execute("UPDATE operations SET log_path=? WHERE id=?",
                    (str(log_path), operation_id))
    append_log(operation_id, f"START {kind}" + (f" {project}" if project else ""))
    publish_event({
        "type": "op_start",
        "operation_id": operation_id,
        "kind": kind,
        "project": project,
        "task": task,
        "started_at": started,
    })
    return operation_id


def update(operation_id, *, phase=None, message=None):
    if not operation_id:
        return
    _ensure_schema()
    fields = []
    values = []
    if phase is not None:
        fields.append("phase=?")
        values.append(phase)
    if message is not None:
        fields.append("message=?")
        values.append(message)
    if not fields:
        return
    values.append(operation_id)
    with _db() as con:
        con.execute(f"UPDATE operations SET {', '.join(fields)} WHERE id=?", values)
    if message:
        append_log(operation_id, message)
    publish_event({
        "type": "op_update",
        "operation_id": operation_id,
        "phase": phase,
        "message": message,
    })


def finish(operation_id, exit_code, message=None):
    if not operation_id:
        return
    _ensure_schema()
    finished = datetime.now()
    with _db() as con:
        row = con.execute("SELECT started_at FROM operations WHERE id=?",
                          (operation_id,)).fetchone()
        duration_ms = None
        if row:
            try:
                started = datetime.fromisoformat(row["started_at"])
                duration_ms = int((finished - started).total_seconds() * 1000)
            except (ValueError, TypeError):
                pass
        status = "succeeded" if exit_code == 0 else "failed"
        con.execute(
            "UPDATE operations SET status=?, phase='finished', finished_at=?, "
            "duration_ms=?, exit_code=?, message=COALESCE(?, message) WHERE id=?",
            (status, finished.isoformat(timespec="milliseconds"), duration_ms,
             int(exit_code), message, operation_id),
        )
    append_log(operation_id, f"FINISH exit={exit_code}" + (f" {message}" if message else ""))
    publish_event({
        "type": "op_finish",
        "operation_id": operation_id,
        "status": status,
        "exit_code": int(exit_code),
        "duration_ms": duration_ms,
        "message": message,
    })


def append_log(operation_id, message):
    if not operation_id:
        return
    path = _log_path(operation_id)
    timestamp = datetime.now().isoformat(timespec="seconds")
    text = str(message).rstrip("\r\n")
    with open(path, "a", encoding="utf-8", errors="replace") as f:
        f.write(f"{timestamp} {text}\n")
    publish_event({
        "type": "op_log",
        "operation_id": operation_id,
        "timestamp": timestamp,
        "line": text,
    })


def recent(limit=25, *, project=None):
    _ensure_schema()
    limit = max(1, min(int(limit), 200))
    sql = "SELECT * FROM operations"
    args = []
    if project:
        sql += " WHERE project=?"
        args.append(project)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with _db() as con:
        return [dict(row) for row in con.execute(sql, args).fetchall()]


def get(operation_id):
    _ensure_schema()
    with _db() as con:
        row = con.execute("SELECT * FROM operations WHERE id=?",
                          (int(operation_id),)).fetchone()
    return dict(row) if row else None


def mark_abandoned_running():
    """Mark operations left running by a crashed Hub process as interrupted."""
    _ensure_schema()
    now = datetime.now().isoformat(timespec="milliseconds")
    with _db() as con:
        con.execute(
            "UPDATE operations SET status='interrupted', phase='finished', "
            "finished_at=?, message=COALESCE(message, 'Hub process ended unexpectedly') "
            "WHERE status='running'",
            (now,),
        )
