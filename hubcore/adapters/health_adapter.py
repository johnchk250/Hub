"""Family Health Hub adapter wrapping healthsync.py read-only SHA-256 diff."""
from __future__ import annotations

from .. import catalog, healthsync


def collect(cfg: dict) -> dict:
    pending = healthsync.scan(save_index=True)
    ignored = healthsync.ignored_entries()
    catalog.set_meta("health_cache", {"pending": pending, "ignored": ignored})
    persons = sorted({i["person"] for i in pending})
    pipelines = [{
        "id": "health-fhh-handoff",
        "name": "MEGA Health → Family Health Hub",
        "source_label": "MEGA Health",
        "target_label": "FHH Vault",
        "provider": "fhh-handoff",
        "domain": "personal",
        "status": "warn" if pending else "healthy",
        "last_run": "live watch",
        "last_verify": "",
        "pending_count": len(pending),
        "trash_count": len(ignored),
        "detail": (f"{len(pending)} pending ({', '.join(persons)}) · {len(ignored)} ignored"
                   if pending else f"Fully imported · {len(ignored)} ignored"),
    }]
    actions = []
    if pending:
        actions.append({
            "id": "health-pending-docs",
            "severity": "warn",
            "domain": "personal",
            "category": "health",
            "title": f"{len(pending)} health document(s) pending FHH import",
            "detail": f"Family member(s): {', '.join(persons)}",
            "action_type": "navigate",
            "action_payload": {"view": "queues", "subtab": "health"},
        })
    return {
        "pipelines": pipelines,
        "replace_pipeline_prefix": "health-",
        "actions": actions,
        "summary": f"{len(pending)} pending, {len(ignored)} ignored",
    }
