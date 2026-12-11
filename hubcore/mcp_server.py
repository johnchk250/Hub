"""Zero-dependency local MCP JSON-RPC 2.0 stdio server (`hub mcp`).

Lets AI agents (Antigravity, Codex, OpenCode) query Hub's live SQLite catalog
for projects, handoffs, vaults, inbox alerts, and doctor checks in milliseconds.
Strictly read-only (no destructive actions exposed over MCP).
"""
from __future__ import annotations

import contextlib
import io
import json
import sys

from . import catalog, status
from .adapters import refresh_all

PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "hub_overview",
        "description": "Return a concise summary of all workstation projects, vaults, sync pipelines, devices, drives, and prioritized inbox alerts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "refresh": {"type": "boolean", "description": "Refresh adapters before returning (default false; uses <5ms SQLite cache)."}
            },
        },
    },
    {
        "name": "hub_projects",
        "description": "List all discovered and configured workstation projects with git status, deploy drift, backup status, stack, and domain.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string", "description": "Optional domain filter: all, core, work, media, mobile, utilities."},
                "query": {"type": "string", "description": "Optional search substring."},
            },
        },
    },
    {
        "name": "hub_search",
        "description": "Instant full-text FTS5 search across projects, markdown handoffs, READMEs, standalone HTML calculators, vaults, apps, and inbox items.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "hub_vaults",
        "description": "List all personal/work data vaults, backup freshness SLAs, sync pipelines, and drive headroom (C:/D:/G:).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "hub_inbox",
        "description": "Return the prioritized workstation Action Inbox (dirty repos, deploy drift, pending health docs, stale backups, staging files).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string", "description": "Optional domain filter."},
            },
        },
    },
    {
        "name": "hub_doctor",
        "description": "Validate all configured Hub paths, tools, and permissions.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _call_tool(name: str, args: dict) -> dict:
    if not catalog.has_cached_data():
        refresh_all()
    if name == "hub_overview":
        if args.get("refresh"):
            refresh_all()
        ov = catalog.get_overview()
        return {
            "last_refresh": ov["last_refresh"],
            "summary": ov["summary"],
            "drives": ov["drives"],
            "devices": ov["devices"],
            "top_inbox": ov["inbox"][:12],
        }
    if name == "hub_projects":
        return {"projects": catalog.list_projects(domain=args.get("domain"), query=args.get("query"))}
    if name == "hub_search":
        return catalog.search_all(str(args.get("query", "")))
    if name == "hub_vaults":
        return {
            "vaults": catalog.list_vaults(),
            "pipelines": catalog.list_pipelines(),
            "drives": catalog.list_drives(),
        }
    if name == "hub_inbox":
        return {"inbox": catalog.list_inbox(domain=args.get("domain"))}
    if name == "hub_doctor":
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = status.doctor()
        return {"exit_code": rc, "ok": rc == 0, "output": buf.getvalue()}
    raise ValueError(f"Unknown tool: {name}")


def handle_message(msg: dict) -> dict | None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "hub-control-plane", "version": "3.0.0"},
            },
        }
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            data = _call_tool(tool_name, arguments)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data, indent=2, ensure_ascii=False)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }
    if req_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def run_stdio() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0
