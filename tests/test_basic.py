import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hubcore import backups, config, healthsync, util


class TestHub(unittest.TestCase):
    def test_config_loads_and_expands(self):
        cfg = config.load()
        self.assertIn("conduit", cfg["projects"])
        self.assertIsInstance(cfg["backup_root"], Path)
        self.assertTrue(cfg["health_watch_dir"].is_absolute())

    def test_git_info(self):
        gi = util.git_info(config.load()["projects"]["conduit"]["path"])
        self.assertIsNotNone(gi)
        self.assertTrue(len(gi["branch"]) > 0)

    def test_backup_exclude_filter(self):
        excludes = backups._excluded_parts(config.load())
        self.assertIn(".git", excludes)
        self.assertIn("build", excludes)

    def test_health_scan_runs(self):
        pending = healthsync.scan()
        self.assertIsInstance(pending, list)
    def test_variables_expansion(self):
        cfg = config.load(reload=True)
        self.assertIn("variables", cfg)
        self.assertIn("DEV_ROOT", cfg["variables"])
        # Check that projects paths are expanded
        conduit_path = cfg["projects"]["conduit"]["path"]
        self.assertIsInstance(conduit_path, Path)
        self.assertFalse(str(conduit_path).startswith("${"))

    def test_tasks_configuration(self):
        cfg = config.load()
        self.assertIn("tasks", cfg["projects"]["conduit"])
        self.assertIn("build", cfg["projects"]["conduit"]["tasks"])

    def test_status_json_with_devices(self):
        from hubcore import status
        st = status.status_json()
        self.assertIn("projects", st)
        self.assertIn("conduit_devices", st)
        self.assertIsInstance(st["conduit_devices"], list)
        for dev in st["conduit_devices"]:
            self.assertIn("last_sync", dev)
            self.assertIsInstance(dev["recent_files"], list)
            for f in dev["recent_files"]:
                self.assertIn("name", f)
                self.assertIn("size", f)
                self.assertIn("age", f)


if __name__ == "__main__":
    unittest.main(verbosity=2)

