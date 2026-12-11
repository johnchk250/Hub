"""Adapter plugin base contract and parallel runner for Hub v3."""
from __future__ import annotations

import concurrent.futures
import time
from typing import Callable

from .. import catalog, config, operations


class AdapterSpec:
    def __init__(self, adapter_id: str, name: str, collect_fn: Callable[[dict], dict],
                 fast: bool = True):
        self.id = adapter_id
        self.name = name
        self.collect = collect_fn
        self.fast = fast


def run_adapters(adapters: list[AdapterSpec], only: list[str] | None = None) -> list[dict]:
    cfg = config.load(reload=True)
    enabled_map = cfg.get("adapters", {}) if isinstance(cfg.get("adapters"), dict) else {}
    selected = []
    for ad in adapters:
        if only and ad.id not in only:
            continue
        if enabled_map.get(ad.id) is False:
            continue
        selected.append(ad)

    results = []

    def _run_one(ad: AdapterSpec):
        t0 = time.perf_counter()
        try:
            snap = ad.collect(cfg) or {}
            ms = int((time.perf_counter() - t0) * 1000)
            catalog.save_adapter_snapshot(ad.id, snap, ms)
            return {"id": ad.id, "status": "ok", "duration_ms": ms, "summary": snap.get("summary", "")}
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            catalog.save_adapter_snapshot(ad.id, {}, ms, error=str(exc))
            return {"id": ad.id, "status": "error", "duration_ms": ms, "error": str(exc)}

    if not selected:
        return results

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(selected))) as pool:
        futs = [pool.submit(_run_one, ad) for ad in selected]
        for fut in concurrent.futures.as_completed(futs):
            results.append(fut.result())

    operations.publish_event({
        "type": "catalog_updated",
        "adapters": [r["id"] for r in results],
    })
    return results
