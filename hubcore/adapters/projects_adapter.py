"""Project discovery, git telemetry, and ground-truth deploy/backup drift adapter."""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

from .. import config, util

CACHE_DIR_NAMES = {
    "build", "dist", ".dart_tool", ".gradle", ".venv", ".venv-cad",
    ".buildvenv", "node_modules", "obj", "bin", "__pycache__", "tmp",
    ".pytest_cache", ".kotlin",
}

CODE_SKIP_DIRS = CACHE_DIR_NAMES | {
    ".git", ".vscode", ".idea", "shots", "screenshots",
    "docs", "release", "releases", ".github", "test", "tests",
}

CODE_EXTS = {
    ".py", ".pyw", ".dart", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".css", ".html", ".htm", ".cs", ".xaml", ".csproj", ".sln",
    ".ps1", ".psm1", ".bat", ".cmd", ".vbs",
    ".kt", ".kts", ".java", ".yaml", ".yml", ".toml", ".spec",
}

CODE_FILENAMES = {"requirements.txt", "pubspec.yaml", "package.json"}

DOC_NAMES = {
    "README.md", "AGENTS.md", "ARCHITECTURE.md", "HANDOFF.md",
    "CURRENT-STATE.md", "Roadmap.md", "CHANGELOG.md",
}

PORT_HINTS = {
    "chp-knowledge-builder-3d": [8765],
    "shift-open-issue": [8766],
    "hub": [8770],
}

DOMAIN_HINTS = {
    "hub": "core",
    "conduit": "core",
    "conduit-synced": "core",
    "fhh": "core",
    "familyhealthhub": "core",
    "finance": "core",
    "finance-os": "core",
    "cloud-sync": "core",
    "chp-knowledge-builder-3d": "work",
    "chp-automation-handoff": "work",
    "shift-open-issue": "work",
    "videocut-joiner": "media",
    "video-unifier-pro": "media",
    "qcy-arcbuds-studio": "media",
    "voltpulse": "mobile",
    "expensetracker": "mobile",
    "folio-audio": "mobile",
    "batterypulse": "utilities",
}


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return s or "project"


def _detect_stack(path: Path, explicit_type: str = "") -> str:
    if explicit_type:
        return explicit_type
    if (path / "pubspec.yaml").exists():
        return "flutter"
    if (path / "build.gradle.kts").exists() or (path / "build.gradle").exists():
        return "android-gradle"
    if any(path.glob("*.csproj")):
        return "csharp-wpf"
    if (path / "hub.py").exists() and (path / "gui").exists():
        return "python-desktop"
    if (path / "app.py").exists() or (path / "requirements.txt").exists() or any(path.glob("*.py")):
        return "python"
    if any(path.glob("*.ps1")) and any(path.glob("*.html")):
        return "html-powershell"
    if any(path.glob("*.ps1")):
        return "powershell-wpf"
    if any(path.glob("*.html")):
        return "static-html"
    if (path / "WORKFLOW-CONFIG.json").exists():
        return "automation"
    return "folder"


def _dir_size_fast(path: Path, max_files: int = 8000) -> int:
    total = 0
    seen = 0
    stack = [str(path)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                            seen += 1
                            if seen >= max_files:
                                return total
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _cache_size(root: Path) -> int:
    total = 0
    try:
        with os.scandir(root) as it:
            for entry in it:
                if entry.is_dir(follow_symlinks=False) and entry.name.lower() in CACHE_DIR_NAMES:
                    total += _dir_size_fast(Path(entry.path), max_files=6000)
    except OSError:
        pass
    return total


def _find_deploy_binary(proj_cfg: dict, path: Path) -> tuple[str, float]:
    deploy_dir = proj_cfg.get("deploy_dir")
    deploy_exe = proj_cfg.get("deploy_exe", "")
    if deploy_dir:
        dp = Path(deploy_dir)
        target = (dp / deploy_exe) if deploy_exe else dp
        if target.exists():
            try:
                return str(target), target.stat().st_mtime
            except OSError:
                return str(target), 0.0
        return str(target), 0.0

    # Heuristic ground-truth deploy check for known installed/compiled binaries
    slug = _slug(path.name)
    candidates = []
    if slug == "familyhealthhub":
        local_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "FamilyHealthHub"
        local_entry = local_dir / "desktop.py"
        if local_entry.exists():
            # FHH runs as an installed Python tree, so its deployed freshness is
            # the newest runtime code file in the install dir (not just desktop.py).
            newest = _latest_code_mtime(local_dir, slug)
            if not newest:
                try:
                    newest = local_entry.stat().st_mtime
                except OSError:
                    newest = 0.0
            return str(local_entry), newest
        return "", 0.0
    elif slug == "hub":
        candidates.append(path / "HubLauncher.exe")
        candidates.append(path / "HubGui.exe")
    elif slug == "videocut-joiner":
        candidates.append(path / "dist" / "keyframe-analysis-fix" / "VideoCut Joiner Premium" / "VideoCut Joiner Premium.exe")
    elif slug == "video-unifier-pro":
        candidates.append(path / "dist" / "VideoUnifierPro" / "VideoUnifierPro.exe")
    elif slug == "qcy-arcbuds-studio":
        candidates.append(path / "dist" / "QCY ArcBuds Studio.exe")
    elif slug == "batterypulse":
        candidates.append(path / "BatteryPulse.exe")

    for c in candidates:
        if c.exists():
            try:
                return str(c), c.stat().st_mtime
            except OSError:
                return str(c), 0.0
    return "", 0.0


def _latest_code_mtime(path: Path, slug: str) -> float:
    """Return newest mtime among actual source-code files (ignoring .git, docs, .gitignore, caches)."""
    if slug == "hub":
        # Hub runs Python live from source; only HubLauncher.exe is compiled from gui/HubLauncher.cs
        cs = path / "gui" / "HubLauncher.cs"
        try:
            return cs.stat().st_mtime if cs.exists() else 0.0
        except OSError:
            return 0.0

    newest = 0.0
    try:
        for cur, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d.lower() not in CODE_SKIP_DIRS]
            for fn in files:
                low = fn.lower()
                ext = os.path.splitext(low)[1]
                if ext in CODE_EXTS or low in CODE_FILENAMES:
                    try:
                        mt = os.stat(os.path.join(cur, fn)).st_mtime
                        if mt > newest:
                            newest = mt
                    except OSError:
                        continue
    except OSError:
        pass
    return newest


def _backup_stats(project_id: str, cfg: dict) -> tuple[int, str]:
    try:
        root = Path(cfg["backup_root"]) / cfg.get("archive_dirname", "Hub Archives") / project_id
        if root.exists():
            zips = sorted(root.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
            if zips:
                dt = datetime.fromtimestamp(zips[0].stat().st_mtime)
                return len(zips), util.human_age(dt)
    except OSError:
        pass
    rec = util.last_record("backups", project_id)
    return (0, util.human_age(rec)) if rec else (0, "never")


def _discover_docs(path: Path) -> list[dict]:
    docs = []
    if not path.is_dir():
        return docs
    try:
        for entry in sorted(path.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_file() and (entry.name in DOC_NAMES or "handoff" in entry.name.lower()):
                docs.append({"name": entry.name, "path": str(entry)})
    except OSError:
        pass
    return docs[:12]


def _default_tasks(path: Path, stack: str, configured_tasks: dict) -> dict:
    if configured_tasks:
        return configured_tasks
    tasks = {}
    if stack == "python-desktop" and (path / "tests").is_dir():
        tasks["test"] = ".venv\\Scripts\\python.exe -m unittest discover -s tests -v"
    elif (path / "start.bat").exists():
        tasks["start"] = "start.bat"
    elif (path / "build-apk.ps1").exists():
        tasks["build:apk"] = "powershell -NoProfile -ExecutionPolicy Bypass -File build-apk.ps1"
    elif (path / "build_windows.bat").exists():
        tasks["build"] = "build_windows.bat"
    elif (path / "build.bat").exists():
        tasks["build"] = "build.bat"
    elif (path / "Cloud Sync.vbs").exists():
        tasks["sync:preview"] = "python cloud_sync.py"
        tasks["test"] = "python -m unittest discover -s tests -v"
    return tasks


def collect(cfg: dict) -> dict:
    configured = cfg.get("projects", {})
    by_resolved_path: dict[str, str] = {}
    records: list[dict] = []
    actions: list[dict] = []
    port_cfg = cfg.get("ports", {}) if isinstance(cfg.get("ports"), dict) else {}

    def _inspect_one(pid: str, name: str, path: Path, proj_cfg: dict, is_configured: bool):
        exists = path.exists()
        slug = _slug(path.name if exists else name)
        domain = proj_cfg.get("domain") or DOMAIN_HINTS.get(pid.lower()) or DOMAIN_HINTS.get(slug) or "utilities"
        stack = _detect_stack(path, proj_cfg.get("type", "")) if exists else proj_cfg.get("type", "unknown")
        gi = util.git_info_extended(path) if exists else None
        deploy_path, deploy_ts = _find_deploy_binary(proj_cfg, path) if exists else ("", 0.0)
        deploy_mtime_str = datetime.fromtimestamp(deploy_ts).strftime("%Y-%m-%d %H:%M") if deploy_ts else ""

        # Ground-truth build timestamp: newer of Hub state record or actual deploy binary!
        rec_build = util.last_record("builds", pid)
        build_dt = rec_build
        if deploy_ts:
            dep_dt = datetime.fromtimestamp(deploy_ts)
            if build_dt is None or dep_dt > build_dt:
                build_dt = dep_dt

        # Detect deploy drift: actual source code newer than deployed binary,
        # or uncommitted changes in a compiled/installed project (excludes pure .git/docs commits).
        deploy_drift = False
        latest_code_ts = 0.0
        if deploy_ts:
            latest_code_ts = _latest_code_mtime(path, slug)
            if latest_code_ts and latest_code_ts > deploy_ts + 120:
                deploy_drift = True
            elif slug != "hub" and gi and gi["dirty"] > 0:
                deploy_drift = True

        backup_count, last_backup = _backup_stats(pid, cfg)
        cache_bytes = _cache_size(path) if exists else 0
        docs = _discover_docs(path) if exists else []
        tasks = _default_tasks(path, stack, proj_cfg.get("tasks", {}))
        ports = list(proj_cfg.get("ports", [])) or list(PORT_HINTS.get(slug, []))
        if pid in port_cfg and port_cfg[pid] not in ports:
            ports.append(int(port_cfg[pid]))

        rec = {
            "id": pid,
            "name": name,
            "path": str(path),
            "domain": domain,
            "lifecycle": proj_cfg.get("lifecycle", "active"),
            "stack": stack,
            "configured": is_configured,
            "exists": exists,
            "is_repo": gi is not None,
            "branch": gi["branch"] if gi else "",
            "commit_hash": gi["commit_hash"] if gi else "",
            "commit_date": gi["commit_date"] if gi else "",
            "commit_subject": gi["commit_subject"] if gi else "",
            "dirty": gi["dirty"] if gi else 0,
            "dirty_sample": gi["dirty_sample"] if gi else [],
            "ahead": gi["ahead"] if gi else 0,
            "behind": gi["behind"] if gi else 0,
            "remote_url": gi["remote_url"] if gi else "",
            "deploy_path": deploy_path,
            "deploy_mtime": deploy_mtime_str,
            "deploy_drift": deploy_drift,
            "last_build": util.human_age(build_dt),
            "last_backup": last_backup,
            "backup_count": backup_count,
            "cache_bytes": cache_bytes,
            "total_bytes": 0,
            "ports": ports,
            "tasks": tasks,
            "docs": docs,
        }
        records.append(rec)

        if not exists:
            actions.append({
                "id": f"proj-missing-{pid}",
                "severity": "critical",
                "domain": domain,
                "category": "project",
                "title": f"Project path missing: {name}",
                "detail": f"Configured path does not exist: {path}",
                "action_type": "navigate",
                "action_payload": {"view": "settings"},
            })
        elif deploy_drift:
            dep_age = util.human_age(datetime.fromtimestamp(deploy_ts))
            if gi and gi["dirty"] > 0:
                drift_detail = f"Deployed {dep_age} · {gi['dirty']} uncommitted change(s)"
            elif latest_code_ts:
                drift_detail = f"Deployed {dep_age} · source edited {util.human_age(datetime.fromtimestamp(latest_code_ts))}"
            else:
                drift_detail = f"Deployed {dep_age} · {rec['branch']}"
            actions.append({
                "id": f"proj-drift-{pid}",
                "severity": "warn",
                "domain": domain,
                "category": "deploy",
                "title": f"{name}: deployed build behind source",
                "detail": drift_detail,
                "action_type": "build" if is_configured else "open_folder",
                "action_payload": {"project": pid, "path": str(path)},
            })
        elif gi and gi["dirty"] > 0:
            sample = ", ".join(gi["dirty_sample"][:3]) if gi["dirty_sample"] else gi["commit_date"]
            actions.append({
                "id": f"proj-dirty-{pid}",
                "severity": "info",
                "domain": domain,
                "category": "git",
                "title": f"{name}: {gi['dirty']} uncommitted change(s)",
                "detail": f"{gi['branch']} · {sample}",
                "action_type": "open_folder",
                "action_payload": {"path": str(path)},
            })
        elif gi and gi["ahead"] > 0:
            actions.append({
                "id": f"proj-ahead-{pid}",
                "severity": "info",
                "domain": domain,
                "category": "git",
                "title": f"{name}: {gi['ahead']} unpushed commit(s)",
                "detail": f"{gi['branch']} · {gi['commit_subject'][:72]}",
                "action_type": "open_folder",
                "action_payload": {"path": str(path)},
            })

        if exists and is_configured and (not gi or not gi["remote_url"]) and backup_count == 0 and last_backup == "never":
            actions.append({
                "id": f"proj-nobackup-{pid}",
                "severity": "warn",
                "domain": domain,
                "category": "backup",
                "title": f"{name}: no Git remote or archive backup",
                "detail": "No remote repository or local zip backup found",
                "action_type": "backup",
                "action_payload": {"project": pid},
            })

    # 1. Configured projects first
    for pid, proj_cfg in configured.items():
        p = Path(proj_cfg["path"])
        try:
            by_resolved_path[str(p.resolve()).lower()] = pid
        except OSError:
            by_resolved_path[str(p).lower()] = pid
        display = proj_cfg.get("display_name") or (p.name if p.exists() else pid)
        _inspect_one(pid, display, p, proj_cfg, is_configured=True)

    # 2. Auto-discover sibling projects under discovery roots (default: ${DEV_ROOT}\Projects)
    disc_cfg = cfg.get("discovery", {}) if isinstance(cfg.get("discovery"), dict) else {}
    roots = disc_cfg.get("roots")
    if not roots:
        dev_root = cfg.get("variables", {}).get("DEV_ROOT", r"D:\Developer")
        roots = [Path(dev_root) / "Projects"]
    ignored = {str(x).lower() for x in disc_cfg.get("ignore", [])}

    for root in roots:
        rp = Path(root)
        if not rp.is_dir():
            continue
        try:
            for entry in sorted(rp.iterdir(), key=lambda x: x.name.lower()):
                if not entry.is_dir() or entry.name.startswith("."):
                    continue
                if entry.name.lower() in ignored:
                    continue
                try:
                    key = str(entry.resolve()).lower()
                except OSError:
                    key = str(entry).lower()
                if key in by_resolved_path:
                    continue
                pid = _slug(entry.name)
                if any(r["id"] == pid for r in records):
                    pid = f"{pid}-2"
                by_resolved_path[key] = pid
                _inspect_one(pid, entry.name, entry, {}, is_configured=False)
        except OSError:
            continue

    return {
        "projects": records,
        "actions": actions,
        "summary": f"{len(records)} projects ({sum(1 for r in records if r['configured'])} configured, {sum(1 for r in records if r['dirty'] > 0)} dirty)",
    }
