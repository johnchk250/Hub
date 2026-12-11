import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from hubcore import catalog, config, mcp_server, operations, server, util
from hubcore.adapters import base as adapter_base


class V3ControlPlaneTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="hub-v3-"))
        self.old_config = config.CONFIG_PATH
        self.old_data = config.DATA_DIR
        config.CONFIG_PATH = self.root / "config.json"
        config.DATA_DIR = self.root / "data"
        config.invalidate_cache()
        catalog._schema_ready_path = None
        operations._schema_ready_path = None

        proj_dir = self.root / "projects" / "demo"
        proj_dir.mkdir(parents=True)
        (proj_dir / "README.md").write_text("# Demo Project\nFast local control plane.\n", encoding="utf-8")
        (self.root / "health").mkdir()
        (self.root / "vault").mkdir()
        (self.root / "sync").mkdir()
        (self.root / "archives").mkdir()

        raw = {
            "config_version": 3,
            "variables": {"DEV_ROOT": str(self.root)},
            "discovery": {"roots": [str(self.root / "projects")]},
            "ports": {"hub_daemon": 0},
            "projects": {
                "demo": {
                    "path": str(proj_dir),
                    "tasks": {"build": [sys.executable, "-c", "print('hello-stream-line')"]},
                }
            },
            "apps": {},
            "backup_root": str(self.root / "archives"),
            "archive_dirname": "Hub Archives",
            "health_watch_dir": str(self.root / "health"),
            "fhh_vault_medical_files": str(self.root / "vault"),
            "fhh_data_home": str(self.root / "fhh"),
            "cloud_sync_dir": str(self.root / "sync"),
            "routines": {"check": {"steps": [{"action": "doctor"}]}},
        }
        config.save_raw(raw)

    def tearDown(self):
        config.CONFIG_PATH = self.old_config
        config.DATA_DIR = self.old_data
        config.invalidate_cache()
        catalog._schema_ready_path = None
        operations._schema_ready_path = None
        shutil.rmtree(self.root, ignore_errors=True)

    def test_streaming_operation_log_capture(self):
        op_id = operations.start("task", project="demo", task="echo")
        rc = util.run([sys.executable, "-c", "print('captured-stdout-42')"], operation_id=op_id)
        operations.finish(op_id, rc)
        self.assertEqual(rc, 0)
        entry = operations.get(op_id)
        log_text = Path(entry["log_path"]).read_text(encoding="utf-8")
        self.assertIn("captured-stdout-42", log_text)
        self.assertIn("FINISH exit=0", log_text)

    def test_catalog_fts5_search_and_single_connection_overview(self):
        catalog.save_adapter_snapshot("projects", {
            "projects": [{
                "id": "demo", "name": "Demo App", "path": str(self.root / "projects" / "demo"),
                "domain": "core", "stack": "python", "configured": True, "exists": True,
                "is_repo": True, "branch": "main", "dirty": 2, "deploy_drift": True,
            }],
            "actions": [{
                "id": "act-1", "severity": "warn", "domain": "core", "category": "deploy",
                "title": "Demo App deploy drift", "detail": "Source newer than binary",
            }],
            "summary": "1 project",
        }, 12)
        catalog.save_adapter_snapshot("knowledge", {
            "knowledge": [{
                "id": "k1", "title": "Kolkata Medical Trip Handoff", "kind": "handoff",
                "domain": "personal", "path": str(self.root / "projects" / "demo" / "README.md"),
                "rel_display": "Desktop / handoff.md", "size_bytes": 120,
                "modified_at": "2026-12-11 08:00", "snippet": "Important visa checklist and clinic details",
            }],
            "summary": "1 doc",
        }, 8)

        ov = catalog.get_overview()
        self.assertEqual(ov["schema_version"], 3)
        self.assertEqual(ov["summary"]["projects_total"], 1)
        self.assertEqual(ov["summary"]["projects_drift"], 1)
        self.assertEqual(ov["summary"]["inbox_total"], 1)

        res = catalog.search_all("kolkata")
        self.assertEqual(len(res["knowledge"]), 1)
        self.assertEqual(res["knowledge"][0]["id"], "k1")

    def test_http_server_auth_and_inline_boot_hydration(self):
        catalog.save_adapter_snapshot("projects", {"projects": [], "summary": "ok"}, 1)
        srv = server.create_server(0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # Ping is open
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=2) as r:
                ping = json.loads(r.read().decode("utf-8"))
                self.assertTrue(ping["ok"])
                self.assertEqual(ping["version"], 3)

            # Overview requires token
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/overview", timeout=2)
            self.assertEqual(ctx.exception.code, 401)
            ctx.exception.close()

            # Overview succeeds with token
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/overview",
                headers={"X-Hub-Token": srv.api_token},
            )
            with urllib.request.urlopen(req, timeout=2) as r:
                ov = json.loads(r.read().decode("utf-8"))
                self.assertEqual(ov["schema_version"], 3)

            # Index HTML pre-inlines __HUB_BOOT__ for 0ms first paint
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
                html = r.read().decode("utf-8")
                self.assertIn("window.__HUB_BOOT__=", html)
                self.assertIn(srv.api_token, html)
        finally:
            srv.stop_background()
            srv.shutdown()
            srv.server_close()

    def test_mcp_stdio_protocol_handlers(self):
        catalog.save_adapter_snapshot("projects", {"projects": [], "summary": "ok"}, 1)
        init_resp = mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "hub-control-plane")

        list_resp = mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = [t["name"] for t in list_resp["result"]["tools"]]
        self.assertIn("hub_overview", tool_names)
        self.assertIn("hub_search", tool_names)

        call_resp = mcp_server.handle_message({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "hub_overview", "arguments": {}},
        })
        self.assertFalse(call_resp["result"]["isError"])
        payload = json.loads(call_resp["result"]["content"][0]["text"])
        self.assertIn("summary", payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
