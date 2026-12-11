import json
import os
import re
from pathlib import Path

from . import atomic

HUB_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(os.environ.get("HUB_CONFIG_PATH", str(HUB_ROOT / "config.json")))
DATA_DIR = Path(os.environ.get(
    "HUB_DATA_DIR",
    str(Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Hub"),
))
CONFIG_VERSION = 3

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


def _resolved_variables(raw_vars):
    resolved = {}

    def resolve_one(name, trail):
        if name in resolved:
            return resolved[name]
        if name in trail:
            chain = " -> ".join(trail + [name])
            raise ValueError(f"Variable reference cycle: {chain}")
        value = raw_vars.get(name)
        if not isinstance(value, str):
            resolved[name] = value
            return value
        pattern = re.compile(r'\$\{([A-Za-z0-9_]+)\}|%([A-Za-z0-9_]+)%')

        def repl(match):
            dep = match.group(1) or match.group(2)
            if dep in raw_vars:
                return str(resolve_one(dep, trail + [name]))
            if dep in os.environ:
                return os.environ[dep]
            return match.group(0)

        value = value
        for _ in range(max(5, len(raw_vars) + 1)):
            new_value = pattern.sub(repl, value)
            if new_value == value:
                break
            value = new_value
        value = os.path.expandvars(os.path.expanduser(value))
        resolved[name] = value
        return value

    for key in raw_vars:
        resolve_one(key, [])
    return resolved


def _expand_path(value, vars_dict):
    if isinstance(value, str):
        return Path(_resolve_vars(value, vars_dict))
    if isinstance(value, list):
        return [_expand_path(v, vars_dict) for v in value]
    return value


def _resolve_deep(value, vars_dict):
    if isinstance(value, str):
        return _resolve_vars(value, vars_dict)
    if isinstance(value, list):
        return [_resolve_deep(item, vars_dict) for item in value]
    if isinstance(value, dict):
        return {key: _resolve_deep(item, vars_dict)
                for key, item in value.items()}
    return value


def load_raw():
    raw = atomic.load_json(CONFIG_PATH, default=None, use_last_good=True)
    if not isinstance(raw, dict):
        raise ValueError(f"Hub configuration is missing or invalid: {CONFIG_PATH}")
    return raw


def validate(raw):
    errors = []
    warnings = []
    if not isinstance(raw, dict):
        return ["Configuration root must be an object."], warnings
    version = raw.get("config_version", 1)
    if not isinstance(version, int) or version < 1 or version > CONFIG_VERSION:
        errors.append(f"Unsupported config_version {version!r}; supported: 1-{CONFIG_VERSION}.")
    variables = raw.get("variables", {})
    if not isinstance(variables, dict):
        errors.append("variables must be an object.")
        variables = {}
    else:
        try:
            resolved = _resolved_variables(variables)
            unresolved = [k for k, v in resolved.items()
                          if isinstance(v, str) and re.search(r'\$\{|%[A-Za-z0-9_]+%', v)]
            if unresolved:
                errors.append("Unresolved variables: " + ", ".join(sorted(unresolved)))
        except ValueError as exc:
            errors.append(str(exc))
    projects = raw.get("projects")
    if not isinstance(projects, dict) or not projects:
        errors.append("projects must be a non-empty object.")
        projects = {}
    for name, project_cfg in projects.items():
        if not isinstance(project_cfg, dict):
            errors.append(f"projects.{name} must be an object.")
            continue
        if not isinstance(project_cfg.get("path"), str) or not project_cfg.get("path"):
            errors.append(f"projects.{name}.path must be a non-empty string.")
        tasks = project_cfg.get("tasks", {})
        if tasks is not None and not isinstance(tasks, dict):
            errors.append(f"projects.{name}.tasks must be an object.")
        elif isinstance(tasks, dict):
            for task_name, task in tasks.items():
                if not isinstance(task, (str, list, dict)):
                    errors.append(
                        f"projects.{name}.tasks.{task_name} must be a string, list, or object."
                    )
    apps = raw.get("apps", {})
    if not isinstance(apps, dict):
        errors.append("apps must be an object.")
    else:
        for name, app in apps.items():
            if not isinstance(app, dict) or not isinstance(app.get("target"), str):
                errors.append(f"apps.{name}.target must be a string.")
    for key in ("backup_root", "health_watch_dir", "fhh_vault_medical_files",
                "cloud_sync_dir"):
        if not isinstance(raw.get(key), str) or not raw.get(key):
            errors.append(f"{key} must be a non-empty string.")
    try:
        if int(raw.get("keep_backups", 5) or 0) < 1:
            errors.append("keep_backups must be at least 1.")
    except (TypeError, ValueError):
        errors.append("keep_backups must be an integer.")
    if not raw.get("routines"):
        warnings.append("No routines are configured; cross-project workflows are unavailable.")
    return errors, warnings


def save_raw(raw):
    errors, warnings = validate(raw)
    if errors:
        raise ValueError("Configuration validation failed: " + " | ".join(errors))
    normalized = dict(raw)
    normalized["config_version"] = CONFIG_VERSION
    atomic.write_json(CONFIG_PATH, normalized, keep_last_good=True)
    invalidate_cache()
    return warnings


def load(reload=False):
    global _cache
    if _cache is None or reload:
        raw = load_raw()
        errors, _ = validate(raw)
        if errors:
            raise ValueError("Configuration validation failed: " + " | ".join(errors))

        # Pre-resolve variables dictionary
        raw_vars = raw.get("variables", {})
        vars_dict = _resolved_variables(raw_vars)

        for p in raw.get("projects", {}).values():
            if "path" in p:
                p["path"] = _expand_path(p["path"], vars_dict)
            for key in ("deploy_dir", "build_output"):
                if key in p:
                    p[key] = _expand_path(p[key], vars_dict)
            if "tasks" in p and isinstance(p["tasks"], dict):
                expanded_tasks = {}
                for tname, tcmd in p["tasks"].items():
                    expanded_tasks[tname] = _resolve_deep(tcmd, vars_dict)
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

        if isinstance(raw.get("discovery"), dict):
            disc = dict(raw["discovery"])
            if isinstance(disc.get("roots"), list):
                disc["roots"] = [_expand_path(r, vars_dict) for r in disc["roots"]]
            raw["discovery"] = disc
        if isinstance(raw.get("knowledge_roots"), list):
            raw["knowledge_roots"] = [_expand_path(r, vars_dict) for r in raw["knowledge_roots"]]
        if isinstance(raw.get("knowledge"), dict):
            kcfg = dict(raw["knowledge"])
            if isinstance(kcfg.get("items"), list):
                expanded_items = []
                for it in kcfg["items"]:
                    if isinstance(it, dict):
                        copy_it = dict(it)
                        if "path" in copy_it:
                            copy_it["path"] = _expand_path(copy_it["path"], vars_dict)
                        expanded_items.append(copy_it)
                kcfg["items"] = expanded_items
            raw["knowledge"] = kcfg
        if isinstance(raw.get("workstation_modes"), dict):
            expanded_modes = {}
            for mname, mcfg in raw["workstation_modes"].items():
                if isinstance(mcfg, dict):
                    item = dict(mcfg)
                    if "target" in item:
                        item["target"] = _expand_path(item["target"], vars_dict)
                    if "args" in item and isinstance(item["args"], list):
                        item["args"] = [_resolve_vars(str(a), vars_dict) for a in item["args"]]
                    expanded_modes[mname] = item
                else:
                    expanded_modes[mname] = mcfg
            raw["workstation_modes"] = expanded_modes
        if isinstance(raw.get("vaults"), dict):
            expanded_vaults = {}
            for vname, vcfg in raw["vaults"].items():
                if isinstance(vcfg, dict):
                    item = dict(vcfg)
                    if "path" in item:
                        item["path"] = _expand_path(item["path"], vars_dict)
                    expanded_vaults[vname] = item
            raw["vaults"] = expanded_vaults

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
