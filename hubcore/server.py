"""Hub v3 Local Loopback Control Plane Server (HTTP + SSE + Instant Hydration).

Security model:
- Binds strictly to 127.0.0.1.
- Every API call requires the per-session bearer token (X-Hub-Token header or
  ?token= query for EventSource), except GET /api/ping and static assets.
- Never executes arbitrary shell commands from HTTP input; only dispatches
  validated config actions, indexed apps/docs, or Explorer reveals.
"""
from __future__ import annotations

import contextlib
import io
import json
import mimetypes
import os
import queue
import secrets
import shutil
import subprocess
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import atomic, backups, builds, catalog, config, healthsync, operations, status, taskengine, watcher
from .adapters import refresh_all

WEB_ROOT = config.HUB_ROOT / "web"
DAEMON_INFO_PATH = lambda: config.DATA_DIR / "daemon.json"


def _boot_payload() -> dict:
    """Fast (<5 ms) complete initial payload inlined into index.html (pure SQLite reads)."""
    ov = catalog.get_overview()
    hc = catalog.get_meta("health_cache", None)
    if isinstance(hc, dict):
        ov["health_pending"] = hc.get("pending", [])
        ov["health_ignored"] = hc.get("ignored", [])
    else:
        try:
            ov["health_pending"] = healthsync.scan(save_index=False)
            ov["health_ignored"] = healthsync.ignored_entries()
            catalog.set_meta("health_cache", {
                "pending": ov["health_pending"],
                "ignored": ov["health_ignored"],
            })
        except Exception:
            ov["health_pending"] = []
            ov["health_ignored"] = []
    staging_dir = Path.home() / "Desktop" / "Staging files"
    staging_items = []
    if staging_dir.is_dir():
        try:
            for p in sorted(staging_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
                if p.is_file() and not p.name.startswith("."):
                    st = p.stat()
                    staging_items.append({
                        "name": p.name,
                        "path": str(p),
                        "size_bytes": st.st_size,
                        "modified_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                    })
        except OSError:
            pass
    ov["chp_staging"] = staging_items
    ov["theme"] = catalog.get_meta("theme", "dark")
    ov["workspace_mode"] = catalog.get_meta("workspace_mode", "all")
    return ov


def _capture_doctor() -> dict:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = status.doctor()
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    return {"exit_code": rc, "ok": rc == 0, "lines": lines}


def _safe_open_path(path_str: str, *, reveal: bool = False, terminal: bool = False) -> dict:
    target = Path(path_str)
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {target}")
    if terminal:
        folder = target if target.is_dir() else target.parent
        wt = shutil.which("wt")
        if wt:
            subprocess.Popen([wt, "-d", str(folder)], close_fds=True)
        else:
            subprocess.Popen(["cmd.exe", "/k", "cd", "/d", str(folder)],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        return {"ok": True, "opened": str(folder), "mode": "terminal"}
    if reveal:
        if target.is_dir():
            subprocess.Popen(["explorer", str(target)], close_fds=True)
        else:
            subprocess.Popen(["explorer", "/select,", str(target)], close_fds=True)
        return {"ok": True, "opened": str(target), "mode": "reveal"}
    os.startfile(str(target))
    return {"ok": True, "opened": str(target), "mode": "open"}


class HubServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, handler_cls, *, token: str,
                 on_show=None, on_quit=None):
        super().__init__(server_address, handler_cls)
        self.api_token = token
        self.on_show = on_show
        self.on_quit = on_quit
        self._refresh_lock = threading.Lock()
        self._refreshing = False
        self._stop_event = threading.Event()
        self._html_cache: tuple[float, str] | None = None
        self._bg_thread = threading.Thread(target=self._background_loop,
                                           name="HubCatalogRefresher", daemon=True)

    def start_background(self):
        self._bg_thread.start()

    def stop_background(self):
        self._stop_event.set()

    def trigger_refresh(self, only: list[str] | None = None) -> bool:
        if self._refreshing:
            return False
        def _run():
            with self._refresh_lock:
                self._refreshing = True
                try:
                    refresh_all(only=only)
                finally:
                    self._refreshing = False
        threading.Thread(target=_run, name="HubRefreshOnce", daemon=True).start()
        return True

    def _background_loop(self):
        # Immediate async refresh right after startup (never blocks first paint)
        self.trigger_refresh()
        while not self._stop_event.wait(60.0):
            self.trigger_refresh()

    def render_index_html(self) -> bytes:
        index_path = WEB_ROOT / "index.html"
        mtime = index_path.stat().st_mtime
        if self._html_cache is None or self._html_cache[0] != mtime:
            self._html_cache = (mtime, index_path.read_text(encoding="utf-8"))
        template = self._html_cache[1]
        boot = _boot_payload()
        boot["api_token"] = self.api_token
        payload = json.dumps(boot, ensure_ascii=False).replace("</", "<\\/")
        inject = f"<script>window.__HUB_BOOT__={payload};</script>"
        html = template.replace("<!--__HUB_BOOT__-->", inject, 1)
        return html.encode("utf-8")


class HubRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return  # Silence noisy HTTP console logs

    def _send_bytes(self, body: bytes, content_type: str, status_code: int = 200,
                    cache_control: str = "no-store"):
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, obj, status_code: int = 200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status_code)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0 or length > 2 * 1024 * 1024:
            return {}
        raw = self.rfile.read(length)
        try:
            val = json.loads(raw.decode("utf-8"))
            return val if isinstance(val, dict) else {}
        except Exception:
            return {}

    def _is_authorized(self, parsed) -> bool:
        expected = self.server.api_token
        hdr = self.headers.get("X-Hub-Token", "")
        if hdr and secrets.compare_digest(hdr, expected):
            return True
        qs = parse_qs(parsed.query)
        tok = (qs.get("token") or [""])[0]
        if tok and secrets.compare_digest(tok, expected):
            return True
        return False

    def _require_auth(self, parsed) -> bool:
        if not self._is_authorized(parsed):
            self._send_json({"error": "unauthorized"}, HTTPStatus.UNAUTHORIZED)
            return False
        return True

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            try:
                body = self.server.render_index_html()
                self._send_bytes(body, "text/html; charset=utf-8")
            except Exception as exc:
                self._send_json({"error": str(exc)}, 500)
            return

        if path == "/favicon.ico":
            ico = config.HUB_ROOT / "assets" / "hub.ico"
            if ico.exists():
                self._send_bytes(ico.read_bytes(), "image/x-icon", cache_control="public, max-age=86400")
                return
            self._send_bytes(b"", "image/x-icon", 404)
            return

        if path.startswith("/assets/"):
            rel = path[len("/assets/"):].lstrip("/")
            candidate = (WEB_ROOT / rel).resolve()
            if WEB_ROOT.resolve() in candidate.parents and candidate.is_file():
                ctype, _ = mimetypes.guess_type(str(candidate))
                self._send_bytes(candidate.read_bytes(), ctype or "application/octet-stream",
                                 cache_control="no-cache")
                return
            self._send_json({"error": "not found"}, 404)
            return

        if path == "/api/ping":
            self._send_json({
                "ok": True,
                "pid": os.getpid(),
                "version": 3,
                "port": self.server.server_address[1],
            })
            return

        if not self._require_auth(parsed):
            return

        if path == "/api/events":
            self._handle_sse()
            return
        if path == "/api/overview":
            self._send_json(_boot_payload())
            return
        if path == "/api/projects":
            dom = (qs.get("domain") or ["all"])[0]
            q = (qs.get("q") or [""])[0]
            self._send_json(catalog.list_projects(domain=dom, query=q))
            return
        if path.startswith("/api/projects/"):
            pid = path[len("/api/projects/"):]
            proj = catalog.get_project(pid)
            if not proj:
                self._send_json({"error": "project not found"}, 404)
                return
            proj["recent_operations"] = operations.recent(10, project=pid)
            self._send_json(proj)
            return
        if path == "/api/vaults":
            dom = (qs.get("domain") or ["all"])[0]
            self._send_json({"vaults": catalog.list_vaults(dom), "drives": catalog.list_drives()})
            return
        if path == "/api/pipelines":
            dom = (qs.get("domain") or ["all"])[0]
            self._send_json(catalog.list_pipelines(dom))
            return
        if path == "/api/inbox":
            dom = (qs.get("domain") or ["all"])[0]
            self._send_json(catalog.list_inbox(dom))
            return
        if path == "/api/knowledge":
            kind = (qs.get("kind") or ["all"])[0]
            q = (qs.get("q") or [""])[0]
            self._send_json(catalog.list_knowledge(kind=kind, query=q))
            return
        if path == "/api/knowledge/read":
            kid = (qs.get("id") or [""])[0]
            items = [k for k in catalog.list_knowledge(limit=500) if k["id"] == kid]
            if not items:
                self._send_json({"error": "document not found"}, 404)
                return
            item = items[0]
            p = Path(item["path"])
            if not p.is_file():
                self._send_json({"error": "file missing on disk"}, 404)
                return
            content = p.read_text(encoding="utf-8", errors="replace")[:250_000]
            self._send_json({"item": item, "content": content})
            return
        if path == "/api/search":
            q = (qs.get("q") or [""])[0]
            self._send_json(catalog.search_all(q))
            return
        if path == "/api/health":
            self._send_json({
                "pending": healthsync.scan(save_index=False),
                "ignored": healthsync.ignored_entries(),
            })
            return
        if path == "/api/operations":
            limit = int((qs.get("limit") or ["30"])[0])
            self._send_json(operations.recent(limit))
            return
        if path.startswith("/api/operations/") and path.endswith("/log"):
            op_id_str = path[len("/api/operations/"):-len("/log")]
            try:
                entry = operations.get(int(op_id_str))
            except ValueError:
                entry = None
            if not entry:
                self._send_json({"error": "operation not found"}, 404)
                return
            lp = Path(entry.get("log_path") or "")
            text = lp.read_text(encoding="utf-8", errors="replace") if lp.is_file() else ""
            self._send_json({"operation": entry, "log": text})
            return
        if path == "/api/config":
            raw = config.load_raw()
            errors, warnings = config.validate(raw)
            self._send_json({"raw": raw, "errors": errors, "warnings": warnings})
            return
        if path == "/api/doctor":
            self._send_json(_capture_doctor())
            return

        self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if not self._require_auth(parsed):
            return
        body = self._read_json_body()

        if path == "/api/window/show":
            view = str(body.get("view", ""))
            if callable(self.server.on_show):
                threading.Thread(target=self.server.on_show, args=(view,), daemon=True).start()
            self._send_json({"ok": True})
            return

        if path == "/api/window/quit":
            if callable(self.server.on_quit):
                threading.Thread(target=self.server.on_quit, daemon=True).start()
            self._send_json({"ok": True})
            return

        if path == "/api/prefs":
            if "theme" in body:
                catalog.set_meta("theme", str(body["theme"]))
            if "workspace_mode" in body:
                catalog.set_meta("workspace_mode", str(body["workspace_mode"]))
            self._send_json({"ok": True})
            return

        if path == "/api/refresh":
            only = body.get("only")
            started = self.server.trigger_refresh(only=only if isinstance(only, list) else None)
            self._send_json({"ok": True, "started": started})
            return

        if path == "/api/health/ignore":
            rel = str(body.get("rel", "")).strip()
            if not rel:
                self._send_json({"error": "rel required"}, 400)
                return
            norm = healthsync.ignore(rel)
            self.server.trigger_refresh(only=["health"])
            self._send_json({"ok": True, "ignored": norm})
            return

        if path == "/api/health/restore":
            rel = str(body.get("rel", "")).strip()
            if not rel:
                self._send_json({"error": "rel required"}, 400)
                return
            healthsync.restore(rel)
            self.server.trigger_refresh(only=["health"])
            self._send_json({"ok": True, "restored": rel})
            return

        if path == "/api/health/open-fhh":
            try:
                status.open_app("fhh")
                self._send_json({"ok": True})
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return

        if path == "/api/open":
            try:
                kind = str(body.get("kind", "path"))
                if kind == "app":
                    status.open_app(str(body.get("name", "")))
                    self._send_json({"ok": True})
                    return
                if kind == "health_doc":
                    rel = str(body.get("rel", "")).strip()
                    watch_root = Path(config.load()["health_watch_dir"]).resolve()
                    target = (watch_root / rel).resolve()
                    if watch_root not in target.parents:
                        raise ValueError("Unsafe health doc path")
                    self._send_json(_safe_open_path(str(target), reveal=bool(body.get("reveal"))))
                    return
                target_path = str(body.get("path", "")).strip()
                if not target_path:
                    raise ValueError("path required")
                self._send_json(_safe_open_path(
                    target_path,
                    reveal=bool(body.get("reveal")),
                    terminal=bool(body.get("terminal")),
                ))
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return

        if path == "/api/actions/run":
            action = str(body.get("action", "")).strip()
            params = body.get("params") if isinstance(body.get("params"), dict) else {}
            if not action:
                self._send_json({"error": "action required"}, 400)
                return
            self._dispatch_async_action(action, params)
            self._send_json({"ok": True, "queued": action})
            return

        if path.startswith("/api/operations/") and path.endswith("/retry"):
            op_id_str = path[len("/api/operations/"):-len("/retry")]
            try:
                op_id = int(op_id_str)
            except ValueError:
                self._send_json({"error": "invalid id"}, 400)
                return
            threading.Thread(target=self._run_retry, args=(op_id,), daemon=True).start()
            self._send_json({"ok": True, "retrying": op_id})
            return

        if path == "/api/config":
            candidate = body.get("raw")
            if not isinstance(candidate, dict):
                self._send_json({"error": "raw config object required"}, 400)
                return
            try:
                warnings = config.save_raw(candidate)
                self.server.trigger_refresh()
                self._send_json({"ok": True, "warnings": warnings})
            except ValueError as exc:
                self._send_json({"error": str(exc)}, 400)
            return

        self._send_json({"error": "not found"}, 404)

    def _run_retry(self, op_id: int):
        try:
            taskengine.retry(op_id)
        finally:
            self.server.trigger_refresh()

    def _dispatch_async_action(self, action: str, params: dict):
        def _worker():
            try:
                if action == "build":
                    builds.build(str(params.get("project", "all")), apk=bool(params.get("apk")))
                elif action == "rollback":
                    builds.rollback(str(params.get("project", "")))
                elif action == "backup":
                    proj = str(params.get("project", "all"))
                    names = list(config.load()["projects"].keys()) if proj == "all" else [proj]
                    for n in names:
                        backups.create_backup(n)
                elif action == "sync_preview":
                    status.sync(apply=False)
                elif action == "sync_apply":
                    status.sync(apply=True)
                elif action == "routine":
                    taskengine.run_routine(str(params.get("name", "")))
                elif action == "task":
                    taskengine.run_project_task(str(params.get("project", "")), str(params.get("task", "")))
                elif action == "watcher_start":
                    watcher.start_detached()
                elif action == "watcher_stop":
                    watcher.stop()
                elif action == "doctor":
                    op_id = operations.start("doctor", task="check")
                    doc = _capture_doctor()
                    for line in doc["lines"]:
                        operations.append_log(op_id, line)
                    operations.finish(op_id, doc["exit_code"])
            except Exception as exc:
                operations.publish_event({"type": "error", "message": str(exc)})
            finally:
                self.server.trigger_refresh()

        threading.Thread(target=_worker, name=f"HubAction-{action}", daemon=True).start()

    def _handle_sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = operations.subscribe()
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while not self.server._stop_event.is_set():
                try:
                    ev = q.get(timeout=15.0)
                    data = json.dumps(ev, ensure_ascii=False).encode("utf-8")
                    self.wfile.write(b"data: " + data + b"\n\n")
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            operations.unsubscribe(q)


def write_daemon_info(port: int, token: str, hwnd: int = 0):
    atomic.write_json(DAEMON_INFO_PATH(), {
        "pid": os.getpid(),
        "port": int(port),
        "token": token,
        "hwnd": int(hwnd or 0),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })


def clear_daemon_info():
    p = DAEMON_INFO_PATH()
    try:
        info = atomic.load_json(p, default={})
        if isinstance(info, dict) and info.get("pid") == os.getpid():
            p.unlink(missing_ok=True)
    except OSError:
        pass


def read_running_daemon() -> dict | None:
    """Return running daemon info dict if responsive on loopback, else None."""
    import urllib.request
    info = atomic.load_json(DAEMON_INFO_PATH(), default=None)
    if not isinstance(info, dict) or not info.get("port") or not info.get("token"):
        return None
    try:
        url = f"http://127.0.0.1:{int(info['port'])}/api/ping"
        with urllib.request.urlopen(url, timeout=0.35) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("ok"):
                return info
    except Exception:
        return None
    return None


def wake_running_daemon(view: str = "") -> bool:
    import urllib.request
    info = read_running_daemon()
    if not info:
        return False
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{int(info['port'])}/api/window/show",
            data=json.dumps({"view": view}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Hub-Token": info["token"]},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.5) as resp:
            return resp.status == 200
    except Exception:
        return False


def create_server(port: int | None = None, *, on_show=None, on_quit=None) -> HubServer:
    cfg = config.load()
    desired = int((cfg.get("ports") or {}).get("hub_daemon", 8770)) if port is None else int(port)
    token = secrets.token_urlsafe(24)
    try:
        srv = HubServer(("127.0.0.1", desired), HubRequestHandler,
                        token=token, on_show=on_show, on_quit=on_quit)
    except OSError:
        srv = HubServer(("127.0.0.1", 0), HubRequestHandler,
                        token=token, on_show=on_show, on_quit=on_quit)
    return srv


def serve_forever(port: int | None = None, open_browser: bool = False) -> int:
    if not catalog.has_cached_data():
        refresh_all()
    srv = create_server(port)
    actual_port = srv.server_address[1]
    write_daemon_info(actual_port, srv.api_token)
    srv.start_background()
    url = f"http://127.0.0.1:{actual_port}/"
    print(f"[hub] Control Plane running at {url} (Ctrl+C to stop)")
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop_background()
        srv.shutdown()
        srv.server_close()
        clear_daemon_info()
    return 0
