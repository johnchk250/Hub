import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from hubcore import backups, builds, config, healthsync, locks, operations, status


class V2Contracts(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="hub-v2-"))
        self.old_config = config.CONFIG_PATH
        self.old_data = config.DATA_DIR
        config.CONFIG_PATH = self.root / "config.json"
        config.DATA_DIR = self.root / "data"
        config.invalidate_cache()

    def tearDown(self):
        config.CONFIG_PATH = self.old_config
        config.DATA_DIR = self.old_data
        config.invalidate_cache()
        # SQLite may retain a Windows handle briefly; remove the hermetic tree
        # best-effort after restoring module globals.
        shutil.rmtree(self.root, ignore_errors=True)

    def _raw(self, **extra):
        value = {"config_version": 2, "variables": {"B": "${A}/b", "A": "root"},
                 "projects": {"demo": {"path": str(self.root / "project"), "tasks": {"build": "echo build"}}},
                 "apps": {}, "backup_root": str(self.root / "archives"),
                 "health_watch_dir": str(self.root / "health"),
                 "fhh_vault_medical_files": str(self.root / "vault"),
                 "fhh_data_home": str(self.root / "fhh"), "cloud_sync_dir": str(self.root / "sync"),
                 "keep_backups": 2, "archive_dirname": "archives"}
        value.update(extra)
        return value

    def test_variables_are_order_independent_and_cycles_rejected(self):
        self.assertEqual(config._resolved_variables({"B": "${A}/b", "A": "root"})["B"], "root/b")
        with self.assertRaises(ValueError):
            config._resolved_variables({"A": "${B}", "B": "${A}"})

    def test_invalid_config_does_not_replace_active_file(self):
        config.save_raw(self._raw())
        before = config.CONFIG_PATH.read_bytes()
        with self.assertRaises(ValueError):
            config.save_raw(self._raw(projects={}))
        self.assertEqual(config.CONFIG_PATH.read_bytes(), before)

    def test_backup_crc_and_restore_safety(self):
        source = self.root / "project"; source.mkdir()
        (source / "hello.txt").write_text("hello", encoding="utf-8")
        config.save_raw(self._raw())
        rc = backups.create_backup("demo")
        self.assertEqual(rc, 0)
        archive = next((self.root / "archives" / "archives" / "demo").glob("*.zip"))
        self.assertEqual(backups.verify_archive(archive)[0], True)
        self.assertEqual(backups.restore_to("demo", archive, source / "nested"), 1)
        restored = self.root / "restored"
        self.assertEqual(backups.restore_to("demo", archive, restored), 0)
        self.assertEqual((restored / "hello.txt").read_text(encoding="utf-8"), "hello")

    def test_build_runs_primary_then_apk_without_flutter(self):
        events = []
        proj = {"path": self.root / "project", "tasks": {"build": "primary", "build:apk": "apk"}}
        (self.root / "project").mkdir()
        with mock.patch.object(config, "load", return_value={"projects": {"demo": proj}}), \
             mock.patch.object(config, "project", return_value=("demo", proj)), \
             mock.patch.object(builds, "_run_task", side_effect=lambda kind, task, p: events.append(kind) or 0), \
             mock.patch.object(builds.backups, "create_backup", return_value=0):
            self.assertEqual(builds.build("demo", apk=True), 0)
        self.assertEqual(events[:2], ["build", "build:apk"])

    def test_health_ignore_manifest_and_replacement(self):
        watch = self.root / "health" / "Alice"; watch.mkdir(parents=True)
        vault = self.root / "vault"; vault.mkdir()
        config.save_raw(self._raw())
        healthsync.stage_manifest()
        (watch / "report.txt").write_text("one", encoding="utf-8")
        healthsync.stage_manifest()
        healthsync.ignore("Alice\\report.txt")
        healthsync.stage_manifest()
        self.assertEqual(healthsync.scan(), [])
        (watch / "report.txt").write_text("replacement content", encoding="utf-8")
        healthsync.stage_manifest()
        self.assertTrue(healthsync.scan())

    def test_operations_recent_and_resource_lock(self):
        first = operations.start("build", project="demo", request={"x": 1})
        operations.finish(first, 0)
        second = operations.start("backup", project="demo")
        operations.finish(second, 1, "failed")
        rows = operations.recent()
        self.assertEqual(rows[0]["status"], "failed")
        with locks.resource_lock("demo"):
            self.assertTrue(locks.resource_is_locked("demo"))

    def test_status_schema_v2_fields(self):
        raw = self._raw()
        config.save_raw(raw)
        value = status.status_json()
        for key in ("projects", "recent_operations", "watch_interval_seconds", "conduit_devices"):
            self.assertIn(key, value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
