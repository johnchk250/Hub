import json
import os
import re
from pathlib import Path

HUB_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = HUB_ROOT / "config.json"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Hub"

_cache = None


def invalidate_cache():
    global _cache
    _cache = None


def _resolve_vars(val, vars_dict):
    if not isinstance(val, str):
        return val
    pattern = re.compile(r'\$\{([A-Za-z0-9_]+)\}|%([A-Za-z0-9_]+)%')
    def repl(m):
        var_name = m.group(1) or m.group(2)
        if var_name in vars_dict:
            return str(vars_dict[var_name])
        if var_name in os.environ:
            return os.environ[var_name]
        return m.group(0)

    for _ in range(5):
        new_val = pattern.sub(repl, val)
        if new_val == val:
            break
        val = new_val
    return os.path.expandvars(os.path.expanduser(val))


def _expand_path(value, vars_dict):
    if isinstance(value, str):
        return Path(_resolve_vars(value, vars_dict))
    if isinstance(value, list):
        return [_expand_path(v, vars_dict) for v in value]
    return value


def load(reload=False):
    global _cache
    if _cache is None or reload:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)

        # Pre-resolve variables dictionary
        raw_vars = raw.get("variables", {})
        vars_dict = {}
        for k, v in raw_vars.items():
            if isinstance(v, str):
                vars_dict[k] = _resolve_vars(v, os.environ)
            else:
                vars_dict[k] = v

        for p in raw.get("projects", {}).values():
            if "path" in p:
                p["path"] = _expand_path(p["path"], vars_dict)
            for key in ("deploy_dir", "build_output"):
                if key in p:
                    p[key] = _expand_path(p[key], vars_dict)
            if "tasks" in p and isinstance(p["tasks"], dict):
                expanded_tasks = {}
                for tname, tcmd in p["tasks"].items():
                    if isinstance(tcmd, str):
                        expanded_tasks[tname] = _resolve_vars(tcmd, vars_dict)
                    else:
                        expanded_tasks[tname] = tcmd
                p["tasks"] = expanded_tasks

        if "backup_root" in raw:
            raw["backup_root"] = _expand_path(raw["backup_root"], vars_dict)
        if "health_watch_dir" in raw:
            raw["health_watch_dir"] = _expand_path(raw["health_watch_dir"], vars_dict)
        if "fhh_vault_medical_files" in raw:
            raw["fhh_vault_medical_files"] = _expand_path(raw["fhh_vault_medical_files"], vars_dict)
        if "fhh_data_home" in raw:
            raw["fhh_data_home"] = _expand_path(raw["fhh_data_home"], vars_dict)
        if "cloud_sync_dir" in raw:
            raw["cloud_sync_dir"] = _expand_path(raw["cloud_sync_dir"], vars_dict)

        for app in raw.get("apps", {}).values():
            if "target" in app:
                app["target"] = _expand_path(app["target"], vars_dict)
            if "args" in app:
                app["args"] = [_resolve_vars(str(a), vars_dict) for a in app["args"]]

        _cache = raw
    return _cache


def project(name):
    projects = load()["projects"]
    if name not in projects:
        raise SystemExit(f"Unknown project '{name}'. Known: {', '.join(projects)}")
    return name, projects[name]


def archive_root(project_name):
    cfg = load()
    return cfg["backup_root"] / cfg["archive_dirname"] / project_name

