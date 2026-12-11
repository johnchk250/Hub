r"""Read-only Vaults, Backup SLA freshness, and Drive headroom adapter.

Strictly read-only: NEVER writes inside MEGA\Documents, FamilyHealthHub mirror,
OneDrive, Google Drive, or any external app vault.
"""
from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

from .. import util


def _scan_folder_stats(root: Path, *, max_depth: int = 4, skip_dirs: set[str] | None = None) -> tuple[int, int, float, str]:
    """Fast os.scandir traversal returning (file_count, size_bytes, latest_mtime, latest_name)."""
    if not root.exists():
        return 0, 0, 0.0, ""
    skip = skip_dirs or {".syncversions", ".cloud_sync_trash", ".git"}
    count = 0
    total_size = 0
    latest_ts = 0.0
    latest_name = ""
    stack = [(str(root), 0)]
    while stack:
        cur, depth = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if depth < max_depth and entry.name.lower() not in skip:
                                stack.append((entry.path, depth + 1))
                        else:
                            if entry.name.startswith(".") or entry.name.startswith("~$"):
                                continue
                            st = entry.stat(follow_symlinks=False)
                            count += 1
                            total_size += st.st_size
                            if st.st_mtime > latest_ts:
                                latest_ts = st.st_mtime
                                latest_name = entry.name
                    except OSError:
                        continue
        except OSError:
            continue
    return count, total_size, latest_ts, latest_name


def _collect_drives() -> tuple[list[dict], list[dict]]:
    drives = []
    actions = []
    for letter in ("C", "D", "G"):
        root = f"{letter}:\\"
        if not Path(root).exists():
            continue
        try:
            usage = shutil.disk_usage(root)
            pct = round((usage.used / usage.total) * 100.0, 1) if usage.total else 0.0
            free_gb = usage.free / (1024 ** 3)
            if free_gb < 15 or pct >= 92:
                status = "critical"
            elif free_gb < 35 or pct >= 85:
                status = "warn"
            else:
                status = "healthy"
            drives.append({
                "letter": letter,
                "root": root,
                "total_bytes": usage.total,
                "used_bytes": usage.used,
                "free_bytes": usage.free,
                "pct_used": pct,
                "status": status,
            })
            if status in ("critical", "warn"):
                actions.append({
                    "id": f"drive-space-{letter.lower()}",
                    "severity": "critical" if status == "critical" else "warn",
                    "domain": "dev",
                    "category": "storage",
                    "title": f"Drive {letter}: low headroom ({free_gb:.1f} GB free, {pct:.0f}% used)",
                    "detail": f"{util.human_size(usage.used)} used of {util.human_size(usage.total)}",
                    "action_type": "open_folder",
                    "action_payload": {"path": root},
                })
        except OSError:
            continue
    return drives, actions


def collect(cfg: dict) -> dict:
    mega_root = Path(cfg.get("variables", {}).get("MEGA_ROOT", r"D:\Documents\MEGA\Documents"))
    dev_root = Path(cfg.get("variables", {}).get("DEV_ROOT", r"D:\Developer"))
    backup_root = Path(cfg.get("backup_root", mega_root / "Recovery and Backups" / "App Backups"))
    fhh_data = Path(cfg.get("fhh_data_home", Path(os.environ.get("LOCALAPPDATA", "")) / "FamilyHealthHub"))
    desktop = Path.home() / "Desktop"

    specs = [
        ("mega-docs", "MEGA Master Documents", mega_root, "personal", "read-only-external", 0, 4),
        ("fhh-mirror", "FamilyHealthHub Mirror", backup_root / "FamilyHealthHub", "personal", "read-only-external", 14, 3),
        ("fhh-vault", "FamilyHealthHub Live Vault", fhh_data, "personal", "read-only-external", 0, 2),
        ("finance-os-vault", "Finance OS Sync Vault", backup_root / "Finance OS" / "finance-os", "personal", "read-only-external", 30, 3),
        ("my-expense", "My Expense Android Backups", backup_root / "My Expense", "personal", "read-only-external", 7, 2),
        ("aegis-2fa", "Aegis 2FA Backups", backup_root / "Aegis", "personal", "read-only-external", 14, 2),
        ("bitwarden-recovery", "Bitwarden & Recovery Vaults", mega_root / "Recovery and Backups" / "Account Recovery and Vaults", "personal", "read-only-external", 45, 2),
        ("hub-archives", "Hub Source Archives", backup_root / cfg.get("archive_dirname", "Hub Archives"), "dev", "hub-managed", 14, 3),
        ("backup-feeder", "Cloud Sync Feeder Queue", Path(r"D:\Documents\Backup Feeder"), "personal", "staging", 0, 3),
        ("chp-plant-db", "CHP Plant Evidence DB", dev_root / "Projects" / "CHP-Knowledge-Builder 3D" / "data" / "plant", "work", "read-only-external", 0, 2),
        ("chp-staging", "CHP Desktop Staging Inbox", desktop / "Staging files", "work", "staging", 0, 2),
        ("shift-issues", "Shift Open Issues Data", dev_root / "Projects" / "Shift Open issue", "work", "read-only-external", 0, 1),
        ("bifpcl-materials", "CHP Engineering Materials", Path(r"D:\Materials"), "work", "read-only-external", 0, 3),
        ("legacy-docs-d", "Legacy D:\\Documents\\Documents", Path(r"D:\Documents\Documents"), "personal", "legacy", 0, 3),
    ]

    # Merge optional user-defined vaults from config
    for vid, vcfg in (cfg.get("vaults") or {}).items():
        if isinstance(vcfg, dict) and vcfg.get("path"):
            specs.append((
                vid, vcfg.get("name", vid), Path(vcfg["path"]),
                vcfg.get("domain", "personal"), vcfg.get("ownership", "read-only-external"),
                int(vcfg.get("sla_days", 0)), int(vcfg.get("max_depth", 3)),
            ))

    vaults = []
    actions = []
    now_ts = datetime.now().timestamp()

    for vid, name, path, domain, ownership, sla_days, depth in specs:
        exists = path.exists()
        if not exists:
            vaults.append({
                "id": vid, "name": name, "path": str(path), "domain": domain,
                "ownership": ownership, "status": "missing", "file_count": 0,
                "size_bytes": 0, "latest_write": "", "latest_file": "",
                "sla_days": sla_days, "age_days": 0.0, "detail": "Path not found",
            })
            continue

        count, size_bytes, latest_ts, latest_name = _scan_folder_stats(path, max_depth=depth)
        age_days = round(max(0.0, (now_ts - latest_ts) / 86400.0), 1) if latest_ts else 0.0
        latest_str = datetime.fromtimestamp(latest_ts).strftime("%Y-%m-%d %H:%M") if latest_ts else "empty"
        status = "healthy"
        detail = f"{count} files · {util.human_size(size_bytes)}"

        # Special read-only check for Bitwarden export staleness
        if vid == "bitwarden-recovery":
            bw_files = sorted(path.glob("*bitwarden*"), key=lambda p: p.stat().st_mtime, reverse=True)
            if bw_files:
                bw_ts = bw_files[0].stat().st_mtime
                age_days = round(max(0.0, (now_ts - bw_ts) / 86400.0), 1)
                latest_str = datetime.fromtimestamp(bw_ts).strftime("%Y-%m-%d %H:%M")
                latest_name = bw_files[0].name
                detail = f"Latest Bitwarden export: {int(age_days)}d ago ({latest_name})"

        if vid == "chp-staging" and count > 0:
            status = "warn"
            detail = f"{count} staging file(s) ready for CHP daily workflow"
            actions.append({
                "id": "vault-chp-staging",
                "severity": "info",
                "domain": "work",
                "category": "chp",
                "title": f"CHP Staging Inbox has {count} file(s)",
                "detail": f"Latest: {latest_name} ({latest_str})",
                "action_type": "open_folder",
                "action_payload": {"path": str(path)},
            })
        elif vid == "backup-feeder" and count > 0:
            status = "warn"
            detail = f"{count} file(s) waiting in Backup Feeder for Cloud Sync"
            actions.append({
                "id": "vault-feeder-pending",
                "severity": "warn",
                "domain": "personal",
                "category": "sync",
                "title": f"Backup Feeder has {count} file(s) waiting",
                "detail": "Run Cloud Sync preview/apply to ingest into MEGA master.",
                "action_type": "sync_preview",
                "action_payload": {},
            })
        elif sla_days > 0 and (latest_ts == 0.0 or age_days > sla_days):
            status = "stale"
            detail = f"Last updated {int(age_days)}d ago (SLA: {sla_days}d)" if latest_ts else f"Empty (SLA: {sla_days}d)"
            actions.append({
                "id": f"vault-stale-{vid}",
                "severity": "warn",
                "domain": domain,
                "category": "backup",
                "title": f"{name} backup is stale ({int(age_days)}d old)",
                "detail": f"Exceeds {sla_days}d freshness target · {path}",
                "action_type": "backup" if vid == "hub-archives" else "open_folder",
                "action_payload": {"project": "all"} if vid == "hub-archives" else {"path": str(path)},
            })

        vaults.append({
            "id": vid, "name": name, "path": str(path), "domain": domain,
            "ownership": ownership, "status": status, "file_count": count,
            "size_bytes": size_bytes, "latest_write": latest_str,
            "latest_file": latest_name, "sla_days": sla_days,
            "age_days": age_days, "detail": detail,
        })

    drives, drive_actions = _collect_drives()
    actions.extend(drive_actions)
    return {
        "vaults": vaults,
        "replace_vault_prefix": "*",
        "drives": drives,
        "actions": actions,
        "summary": f"{len(vaults)} vaults, {len(drives)} drives",
    }
