"""Read-only Conduit adapter: devices, ALL folder pairs, and transfer history."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .. import status as v2_status


def collect(cfg: dict) -> dict:
    base_devices = v2_status._conduit_devices()
    conduit_cfg_path = Path(os.environ.get("APPDATA", "")) / "Conduit" / "config.json"
    folder_pairs = []
    if conduit_cfg_path.exists():
        try:
            raw = json.loads(conduit_cfg_path.read_text(encoding="utf-8"))
            folder_pairs = raw.get("folderPairs", [])
        except Exception:
            folder_pairs = []

    devices = []
    pipelines = []
    actions = []

    for dev in base_devices:
        dev_id = dev["device_id"]
        dev_pairs = []
        for fp in folder_pairs:
            if fp.get("peerDeviceId") != dev_id:
                continue
            lp = fp.get("localPath", "")
            label = fp.get("label") or (Path(lp).name if lp else "Folder Pair")
            enabled = fp.get("enabled", True)
            dev_pairs.append({
                "id": fp.get("id", ""),
                "label": label,
                "local_path": lp,
                "direction": fp.get("direction", fp.get("syncMode", "two-way")),
                "enabled": enabled,
                "exists": Path(lp).exists() if lp else False,
            })
            pipelines.append({
                "id": f"conduit-pair-{fp.get('id', label)}",
                "name": f"Conduit ↔ {label}",
                "source_label": dev["name"],
                "target_label": label,
                "provider": "conduit",
                "domain": "personal",
                "status": "healthy" if (enabled and (not lp or Path(lp).exists())) else "warn",
                "last_run": dev.get("last_sync", "never"),
                "last_verify": dev.get("last_seen", ""),
                "pending_count": 0,
                "trash_count": 0,
                "detail": f"{lp} ({dev['name']} {'connected' if dev['connected'] else 'offline'})",
            })

        enriched = dict(dev)
        enriched["pairs"] = dev_pairs
        devices.append(enriched)

        if dev.get("battery_pct") is not None and dev["battery_pct"] <= 15 and dev.get("power_state") == "discharging":
            actions.append({
                "id": f"device-battery-{dev_id}",
                "severity": "info",
                "domain": "personal",
                "category": "device",
                "title": f"{dev['name']} battery low ({dev['battery_pct']}%)",
                "detail": f"Connected · {dev.get('storage_free_gb')} GB free",
                "action_type": "open_app",
                "action_payload": {"app": "conduit"},
            })

    return {
        "devices": devices,
        "pipelines": pipelines,
        "replace_pipeline_prefix": "conduit-",
        "actions": actions,
        "summary": f"{len(devices)} device(s), {len(pipelines)} folder pairs",
    }
