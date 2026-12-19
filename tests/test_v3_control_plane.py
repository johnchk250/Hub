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

    def test_vaults_adapter_excludes_hub_source_archives(self):
        from hubcore.adapters import vaults_adapter

        snap = vaults_adapter.collect(config.load())
        vault_ids = {v["id"] for v in snap["vaults"]}
        self.assertNotIn("hub-archives", vault_ids)

    def test_fhh_deploy_drift_checks_full_installed_tree(self):
        import os
        from unittest import mock
        from hubcore.adapters import projects_adapter

        fake_local = self.root / "localappdata"
        inst = fake_local / "Programs" / "FamilyHealthHub"
        (inst / "services").mkdir(parents=True)
        (inst / "desktop.py").write_text("# old launcher\n", encoding="utf-8")
        (inst / "services" / "mirror.py").write_text("# updated runtime\n", encoding="utf-8")

        repo = self.root / "projects" / "FamilyHealthHub"
        (repo / "services").mkdir(parents=True)
        (repo / "tests").mkdir(parents=True)
        (repo / "desktop.py").write_text("# old launcher\n", encoding="utf-8")
        (repo / "services" / "mirror.py").write_text("# updated runtime\n", encoding="utf-8")
        (repo / "tests" / "test_mirror.py").write_text("# test file\n", encoding="utf-8")

        # Make desktop.py old, installed mirror.py fresh, and repo test file even newer.
        os.utime(inst / "desktop.py", (1_700_000_000, 1_700_000_000))
        os.utime(repo / "desktop.py", (1_700_000_000, 1_700_000_000))
        os.utime(repo / "services" / "mirror.py", (1_700_500_000, 1_700_500_000))
        os.utime(inst / "services" / "mirror.py", (1_700_500_000, 1_700_500_000))
        os.utime(repo / "tests" / "test_mirror.py", (1_700_900_000, 1_700_900_000))

        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(fake_local)}):
            dep_path, dep_ts = projects_adapter._find_deploy_binary({}, repo)
            code_ts = projects_adapter._latest_code_mtime(repo, "familyhealthhub")

        self.assertEqual(Path(dep_path), inst / "desktop.py")
        self.assertAlmostEqual(dep_ts, 1_700_500_000, delta=2)
        self.assertAlmostEqual(code_ts, 1_700_500_000, delta=2)
        self.assertFalse(code_ts > dep_ts + 120)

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

    @unittest.skipUnless(sys.platform == "win32", "Windows-only taskbar icon test")
    def test_desktop_taskbar_identity_and_icon(self):
        import ctypes
        from ctypes import wintypes
        import desktop

        ico_path = config.HUB_ROOT / "assets" / "hub.ico"
        self.assertTrue(ico_path.exists(), f"Missing icon asset: {ico_path}")
        self.assertTrue(desktop._set_process_app_user_model_id())

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL

        hwnd = user32.CreateWindowExW(0, "STATIC", "HubIconTest", 0, 0, 0, 10, 10, None, None, None, None)
        self.assertTrue(hwnd)
        try:
            desktop._apply_win32_chrome(hwnd, dark=True, icon_path=ico_path)
            u32 = desktop._win32_apis()["user32"]
            WM_GETICON = 0x007F
            big = u32.SendMessageW(hwnd, WM_GETICON, desktop.ICON_BIG, 0)
            small = u32.SendMessageW(hwnd, WM_GETICON, desktop.ICON_SMALL, 0)
            self.assertNotEqual(big, 0)
            self.assertNotEqual(small, 0)

            ppv = ctypes.c_void_p()
            hr = desktop._win32_apis()["shell32"].SHGetPropertyStoreForWindow(
                hwnd, ctypes.byref(desktop._IID_IPROPERTYSTORE), ctypes.byref(ppv)
            )
            self.assertEqual(hr, 0)
            self.assertTrue(ppv.value)
            vtable_ptr = ctypes.cast(ppv, ctypes.POINTER(ctypes.c_void_p)).contents.value
            vtable = ctypes.cast(vtable_ptr, ctypes.POINTER(ctypes.c_void_p))
            get_val = ctypes.WINFUNCTYPE(
                ctypes.c_long, ctypes.c_void_p,
                ctypes.POINTER(desktop._PROPERTYKEY), ctypes.POINTER(desktop._PROPVARIANT),
            )(vtable[5])
            release_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
            ole32 = ctypes.WinDLL("ole32")
            ole32.PropVariantClear.argtypes = [ctypes.POINTER(desktop._PROPVARIANT)]
            try:
                pv = desktop._PROPVARIANT()
                self.assertGreaterEqual(get_val(ppv, ctypes.byref(desktop._PKEY_APPUSERMODEL_ID), ctypes.byref(pv)), 0)
                self.assertEqual(pv.vt, desktop.VT_LPWSTR)
                self.assertEqual(ctypes.wstring_at(pv.pwszVal), desktop.APP_USER_MODEL_ID)
                ole32.PropVariantClear(ctypes.byref(pv))

                pv_icon = desktop._PROPVARIANT()
                self.assertGreaterEqual(get_val(ppv, ctypes.byref(desktop._PKEY_APPUSERMODEL_RELAUNCH_ICON), ctypes.byref(pv_icon)), 0)
                self.assertEqual(pv_icon.vt, desktop.VT_LPWSTR)
                self.assertEqual(Path(ctypes.wstring_at(pv_icon.pwszVal)).resolve(), ico_path.resolve())
                ole32.PropVariantClear(ctypes.byref(pv_icon))
            finally:
                release_fn(ppv)
        finally:
            desktop._release_icon_handles()
            user32.DestroyWindow(hwnd)


if __name__ == "__main__":
    unittest.main(verbosity=2)
