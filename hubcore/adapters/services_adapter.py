"""Services, Apps, Workstation Modes, Startup entries, and Localhost Port Registry adapter."""
from __future__ import annotations

import os
from pathlib import Path

from .. import util, watcher


def collect(cfg: dict) -> dict:
    dev_root = Path(cfg.get("variables", {}).get("DEV_ROOT", r"D:\Developer"))
    services = []
    actions = []

    # 1. Configured Apps
    app_domains = {
        "conduit": "personal",
        "fhh": "personal",
        "finance": "personal",
        "cloudsync": "personal",
        "keyring": "dev",
        "pocket": "personal",
        "antigravity": "dev",
        "opencode": "dev",
        "chatgpt": "dev",
        "batterypulse": "utilities",
        "videocut": "media",
        "videounifier": "media",
    }
    for name, app in (cfg.get("apps") or {}).items():
        target = str(app.get("target", ""))
        exists = Path(target).exists() if target else False
        services.append({
            "id": f"app-{name}",
            "name": name,
            "kind": "app",
            "domain": app_domains.get(name.lower(), "dev"),
            "target": target,
            "args": app.get("args", []),
            "port": 0,
            "running": False,
            "exists": exists,
            "conflict_with": "",
            "detail": target,
        })
        if not exists:
            actions.append({
                "id": f"app-missing-{name}",
                "severity": "warn",
                "domain": app_domains.get(name.lower(), "dev"),
                "category": "app",
                "title": f"App shortcut target missing: {name}",
                "detail": target,
                "action_type": "navigate",
                "action_payload": {"view": "settings"},
            })

    # 2. Workstation Modes (SystemScripts)
    default_modes = {
        "internet_mode": {
            "name": "Internet Mode (BIFPCL Wi-Fi)",
            "target": str(dev_root / "Tools" / "SystemScripts" / "internet_mode.bat"),
            "domain": "work",
            "detail": "Reconnect Wi-Fi to BIFPCL CONNECT",
        },
        "print_mode": {
            "name": "Print Mode (HP LaserJet)",
            "target": str(dev_root / "Tools" / "SystemScripts" / "print_mode.bat"),
            "domain": "work",
            "detail": "Clear print spool & connect to HP M201dw Wi-Fi",
        },
    }
    modes = dict(default_modes)
    for k, v in (cfg.get("workstation_modes") or {}).items():
        if isinstance(v, dict):
            modes[k] = v

    for mid, mcfg in modes.items():
        target = str(mcfg.get("target", ""))
        exists = Path(target).exists() if target else False
        services.append({
            "id": f"mode-{mid}",
            "name": mcfg.get("name", mid),
            "kind": "mode",
            "domain": mcfg.get("domain", "work"),
            "target": target,
            "args": mcfg.get("args", []),
            "port": 0,
            "running": False,
            "exists": exists,
            "conflict_with": "",
            "detail": mcfg.get("detail", target),
        })

    # 3. Registered Local Services & Port Collision Detection
    port_cfg = cfg.get("ports") if isinstance(cfg.get("ports"), dict) else {}
    chp_port = int(port_cfg.get("chp_3d", 8765))
    shift_port = int(port_cfg.get("shift_issues", 8766))
    hub_port = int(port_cfg.get("hub_daemon", 8770))

    reg_services = [
        ("svc-chp-3d", "CHP Knowledge Builder 3D", "work",
         str(dev_root / "Projects" / "CHP-Knowledge-Builder 3D" / "start.bat"), chp_port,
         f"http://127.0.0.1:{chp_port}"),
        ("svc-shift-issues", "Shift Open Issues Backup Server", "work",
         str(dev_root / "Projects" / "Shift Open issue" / "Start_Backup_Server.cmd"), shift_port,
         f"http://127.0.0.1:{shift_port}"),
        ("svc-hub-control", "Hub v3 Control Plane", "core",
         str(dev_root / "Projects" / "Hub" / "desktop.py"), hub_port,
         f"http://127.0.0.1:{hub_port}"),
    ]

    port_owners: dict[int, list[str]] = {}
    for sid, sname, _dom, _tgt, port, _det in reg_services:
        if port:
            port_owners.setdefault(port, []).append(sname)

    for sid, sname, dom, tgt, port, det in reg_services:
        owners = port_owners.get(port, [])
        conflict = ", ".join(o for o in owners if o != sname) if len(owners) > 1 else ""
        running = util.tcp_port_open(port) if port else False
        services.append({
            "id": sid,
            "name": sname,
            "kind": "service",
            "domain": dom,
            "target": tgt,
            "args": [],
            "port": port,
            "running": running,
            "exists": Path(tgt).exists(),
            "conflict_with": conflict,
            "detail": det,
        })
        if conflict:
            actions.append({
                "id": f"port-conflict-{port}",
                "severity": "critical",
                "domain": dom,
                "category": "service",
                "title": f"Localhost port :{port} collision ({sname} & {conflict})",
                "detail": "Assign distinct ports in Hub config to prevent startup failures.",
                "action_type": "navigate",
                "action_payload": {"view": "settings"},
            })

    # 4. Hub Health Watcher service entry
    wpid = watcher._watcher_pid()
    services.append({
        "id": "svc-hub-watcher",
        "name": "Hub Health Watcher",
        "kind": "service",
        "domain": "personal",
        "target": str(dev_root / "Projects" / "Hub" / "watcher_entry.py"),
        "args": [],
        "port": 0,
        "running": wpid is not None,
        "exists": True,
        "conflict_with": "",
        "detail": f"PID {wpid}" if wpid else "Stopped",
    })
    if wpid is None:
        actions.append({
            "id": "watcher-stopped",
            "severity": "warn",
            "domain": "personal",
            "category": "watcher",
            "title": "Hub health-doc watcher is stopped",
            "detail": "Start watcher to receive instant alerts for new MEGA Health docs.",
            "action_type": "watcher_start",
            "action_payload": {},
        })

    # 5. Windows Startup folder inventory (read-only visibility)
    startup_dir = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    if startup_dir.is_dir():
        for entry in sorted(startup_dir.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.lower() == "desktop.ini":
                continue
            services.append({
                "id": f"startup-{entry.stem.lower().replace(' ', '-')}",
                "name": entry.stem,
                "kind": "startup",
                "domain": "dev",
                "target": str(entry),
                "args": [],
                "port": 0,
                "running": False,
                "exists": True,
                "conflict_with": "",
                "detail": f"Windows Startup ({entry.suffix})",
            })

    return {
        "services": services,
        "actions": actions,
        "summary": f"{len(services)} apps/modes/services/startup items",
    }
