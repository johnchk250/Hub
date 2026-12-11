"""BIFPCL / CHP workflow adapter (CHP 3D, CHP Daily Staging Bridge, Shift Open Issues)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .. import util


def collect(cfg: dict) -> dict:
    dev_root = Path(cfg.get("variables", {}).get("DEV_ROOT", r"D:\Developer"))
    handoff_dir = dev_root / "Projects" / "CHP-Automation-Handoff"
    workflow_cfg_path = handoff_dir / "WORKFLOW-CONFIG.json"
    desktop_staging = Path.home() / "Desktop" / "Staging files"
    pipelines = []
    actions = []

    wf = {}
    if workflow_cfg_path.exists():
        try:
            wf = json.loads(workflow_cfg_path.read_text(encoding="utf-8"))
        except Exception:
            wf = {}

    staging_files = []
    if desktop_staging.is_dir():
        staging_files = [p for p in desktop_staging.iterdir() if p.is_file() and not p.name.startswith(".")]

    bridge_pkg = Path(wf.get("local_package_path", "")) if wf.get("local_package_path") else None
    bridge_age = "never"
    if bridge_pkg and bridge_pkg.exists():
        bridge_age = util.human_age(datetime.fromtimestamp(bridge_pkg.stat().st_mtime))

    pipelines.append({
        "id": "chp-daily-staging-bridge",
        "name": "CHP Staging → OneDrive Bridge",
        "source_label": "Desktop\\Staging files",
        "target_label": "OneDrive CHP Bridge",
        "provider": "chp-bridge",
        "domain": "work",
        "status": "warn" if staging_files else "healthy",
        "last_run": bridge_age,
        "last_verify": "",
        "pending_count": len(staging_files),
        "trash_count": 0,
        "detail": (f"{len(staging_files)} input file(s) staged · latest package {bridge_age}"
                   if staging_files else f"Staging folder clean · latest package {bridge_age}"),
    })

    chp_port = int((cfg.get("ports") or {}).get("chp_3d", 8765))
    shift_port = int((cfg.get("ports") or {}).get("shift_issues", 8766))
    chp_up = util.tcp_port_open(chp_port)
    shift_up = util.tcp_port_open(shift_port)

    return {
        "pipelines": pipelines,
        "replace_pipeline_prefix": "chp-",
        "actions": actions,
        "summary": f"staging={len(staging_files)}, chp:{chp_port}={'up' if chp_up else 'off'}, shift:{shift_port}={'up' if shift_up else 'off'}",
    }
