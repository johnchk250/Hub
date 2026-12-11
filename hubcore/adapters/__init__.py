"""Adapter plugin registry for Hub v3."""
from __future__ import annotations

from . import (
    base,
    chp_adapter,
    cloudsync_adapter,
    conduit_adapter,
    health_adapter,
    knowledge_adapter,
    projects_adapter,
    services_adapter,
    vaults_adapter,
)

ALL_ADAPTERS: list[base.AdapterSpec] = [
    base.AdapterSpec("projects", "Projects & Git Drift", projects_adapter.collect, fast=True),
    base.AdapterSpec("vaults", "Vaults, SLAs & Drives", vaults_adapter.collect, fast=True),
    base.AdapterSpec("cloudsync", "Cloud Sync Mirrors", cloudsync_adapter.collect, fast=True),
    base.AdapterSpec("conduit", "Conduit Phone & Pairs", conduit_adapter.collect, fast=True),
    base.AdapterSpec("health", "Family Health Hub Diff", health_adapter.collect, fast=True),
    base.AdapterSpec("chp", "BIFPCL / CHP Workflow", chp_adapter.collect, fast=True),
    base.AdapterSpec("knowledge", "Handoffs, Docs & HTML Tools", knowledge_adapter.collect, fast=True),
    base.AdapterSpec("services", "Apps, Modes, Ports & Startup", services_adapter.collect, fast=True),
]


def refresh_all(only: list[str] | None = None) -> list[dict]:
    return base.run_adapters(ALL_ADAPTERS, only=only)
