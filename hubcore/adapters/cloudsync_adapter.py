"""Deep read-only adapter for Cloud Sync (.cloud_sync_config.json & state v2)."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .. import util


def _parse_iso_age(iso_str: str) -> tuple[str, float]:
    if not iso_str:
        return "never", 999.0
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc) if dt.tzinfo else datetime.now()
        delta = max(0.0, (now - dt).total_seconds())
        days = delta / 86400.0
        local_dt = dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt
        return util.human_age(local_dt), round(days, 2)
    except Exception:
        return "unknown", 0.0


def _trash_count(mirror_path: Path) -> int:
    trash = mirror_path / ".cloud_sync_trash"
    if not trash.is_dir():
        return 0
    cnt = 0
    try:
        for _root, _dirs, files in os.walk(trash):
            cnt += len(files)
    except OSError:
        pass
    return cnt


def collect(cfg: dict) -> dict:
    cs_dir = Path(cfg.get("cloud_sync_dir", ""))
    cfg_path = cs_dir / ".cloud_sync_config.json"
    state_path = cs_dir / ".cloud_sync_state_v2.json"
    pipelines = []
    actions = []

    if not cs_dir.is_dir():
        actions.append({
            "id": "cloudsync-missing",
            "severity": "critical",
            "domain": "personal",
            "category": "sync",
            "title": "Cloud Sync directory missing",
            "detail": str(cs_dir),
            "action_type": "navigate",
            "action_payload": {"view": "settings"},
        })
        return {"pipelines": pipelines, "replace_pipeline_prefix": "cloudsync-", "actions": actions, "summary": "missing"}

    cs_cfg = {}
    if cfg_path.exists():
        try:
            cs_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            cs_cfg = {}
    if cs_cfg.get("state_file"):
        cand = Path(cs_cfg["state_file"])
        if cand.exists():
            state_path = cand

    state = {}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    last_run_age, last_run_days = _parse_iso_age(state.get("last_run", ""))
    last_verify_age, _ = _parse_iso_age(state.get("last_full_verify", ""))
    master_files = len(state.get("master", {})) if isinstance(state.get("master"), dict) else 0
    mirrors = cs_cfg.get("mirrors", [])

    for idx, mirror in enumerate(mirrors):
        mp = Path(mirror)
        short = "OneDrive Mirror" if "onedrive" in mirror.lower() else (
            "Google Drive Mirror" if mirror.lower().startswith("g:") or "my drive" in mirror.lower() else mp.name
        )
        exists = mp.exists()
        trash = _trash_count(mp) if exists else 0
        status = "healthy" if exists else "critical"
        if exists and last_run_days > 5:
            status = "stale"
        pipelines.append({
            "id": f"cloudsync-mirror-{idx}",
            "name": f"Cloud Sync → {short}",
            "source_label": "MEGA Documents",
            "target_label": short,
            "provider": "cloud-sync",
            "domain": "personal",
            "status": status,
            "last_run": last_run_age,
            "last_verify": last_verify_age,
            "pending_count": 0,
            "trash_count": trash,
            "detail": f"{master_files} master files · trash: {trash} file(s) · {mirror}",
        })
        if not exists:
            actions.append({
                "id": f"cloudsync-mirror-offline-{idx}",
                "severity": "critical",
                "domain": "personal",
                "category": "sync",
                "title": f"{short} path unavailable",
                "detail": str(mp),
                "action_type": "navigate",
                "action_payload": {"view": "vaults"},
            })

    if last_run_days > 5:
        actions.append({
            "id": "cloudsync-stale",
            "severity": "warn",
            "domain": "personal",
            "category": "sync",
            "title": f"Cloud Sync last ran {last_run_age}",
            "detail": f"{master_files} master files · last full verify {last_verify_age}",
            "action_type": "sync_preview",
            "action_payload": {},
        })

    return {
        "pipelines": pipelines,
        "replace_pipeline_prefix": "cloudsync-",
        "actions": actions,
        "summary": f"{master_files} master files, {len(mirrors)} mirrors ({last_run_age})",
    }
