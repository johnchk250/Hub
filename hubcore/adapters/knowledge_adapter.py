"""Curated / FTS5 Knowledge & HTML Tools indexer.

Supports two modes via config["knowledge"]:
- mode == "strict": indexes ONLY the explicitly configured items in
  config["knowledge"]["items"] (zero unwanted docs/handoffs/research clutter).
- default (legacy/unconfigured): auto-discovers docs, handoffs, and HTML tools.
"""
from __future__ import annotations

import hashlib
import html as html_lib
import re
from datetime import datetime
from pathlib import Path

DOC_PRIORITY_NAMES = {
    "readme.md", "agents.md", "architecture.md", "handoff.md",
    "current-state.md", "roadmap.md", "changelog.md", "workflow_guideline.md",
}


def _make_id(path: Path) -> str:
    return hashlib.sha1(str(path).lower().encode("utf-8")).hexdigest()[:16]


def _extract_title_and_snippet(path: Path, is_html: bool) -> tuple[str, str]:
    title = path.stem
    snippet = ""
    try:
        raw = path.read_text(encoding="utf-8", errors="ignore")[:4000]
        if is_html:
            m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
            if m:
                clean = html_lib.unescape(re.sub(r"\s+", " ", m.group(1)).strip())
                if clean:
                    title = clean[:120]
            text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
            text = re.sub(r"<[^>]+>", " ", text)
            snippet = html_lib.unescape(re.sub(r"\s+", " ", text).strip())[:280]
        else:
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            for ln in lines[:8]:
                if ln.startswith("#"):
                    cand = ln.lstrip("#").strip()
                    if cand:
                        title = cand[:120]
                        break
            body = " ".join(ln.lstrip("#-*>` ") for ln in lines[:12])
            snippet = re.sub(r"\s+", " ", body).strip()[:280]
    except OSError:
        pass
    return title, snippet


def _infer_domain(path_str: str) -> str:
    low = path_str.lower()
    if any(k in low for k in ("chp", "bifpcl", "shift", "plant", "coal", "bcs")):
        return "work"
    if any(k in low for k in ("health", "medical", "visa", "kolkata", "aminul", "hasina", "rajia", "finance", "tax", "budget", "retirement", "savings", "debt", "investment", "meal", "stock")):
        return "personal"
    return "dev"


def _rel_label(p: Path, mega_root: Path, dev_root: Path) -> str:
    try:
        rel = p.resolve().relative_to(mega_root.resolve())
        return "MEGA / " + str(rel).replace("\\", " / ")
    except Exception:
        pass
    try:
        rel = p.resolve().relative_to((dev_root / "Projects").resolve())
        return str(rel).replace("\\", " / ")
    except Exception:
        pass
    return f"{p.parent.name} / {p.name}"


def collect(cfg: dict) -> dict:
    dev_root = Path(cfg.get("variables", {}).get("DEV_ROOT", r"D:\Developer"))
    mega_root = Path(cfg.get("variables", {}).get("MEGA_ROOT", r"D:\Documents\MEGA\Documents"))
    kcfg = cfg.get("knowledge") if isinstance(cfg.get("knowledge"), dict) else {}

    items: list[dict] = []
    seen_paths: set[str] = set()

    def _add(p: Path, kind: str, rel_display: str, *, project_id: str = "",
             domain: str = "", title_override: str = ""):
        try:
            key = str(p.resolve()).lower()
        except OSError:
            key = str(p).lower()
        if key in seen_paths or not p.is_file():
            return
        seen_paths.add(key)
        try:
            st = p.stat()
        except OSError:
            return
        is_html = p.suffix.lower() in (".html", ".htm")
        extracted_title, snippet = _extract_title_and_snippet(p, is_html)
        title = title_override or extracted_title
        items.append({
            "id": _make_id(p),
            "title": title,
            "kind": kind,
            "domain": domain or _infer_domain(str(p)),
            "project_id": project_id,
            "path": str(p),
            "rel_display": rel_display,
            "size_bytes": st.st_size,
            "modified_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "snippet": snippet,
        })

    # Strict curated mode: index ONLY explicitly configured items
    if str(kcfg.get("mode", "")).lower() == "strict":
        for entry in kcfg.get("items", []):
            if not isinstance(entry, dict) or not entry.get("path"):
                continue
            p = Path(entry["path"])
            _add(
                p,
                str(entry.get("kind", "html_tool")),
                _rel_label(p, mega_root, dev_root),
                project_id=str(entry.get("project_id", "")),
                domain=str(entry.get("domain", "")),
                title_override=str(entry.get("title", "")),
            )
        return {
            "knowledge": items,
            "actions": [],
            "summary": f"{len(items)} curated tool(s) (strict mode)",
        }

    # Auto-discovery fallback mode (when strict mode is not enabled)
    home = Path.home()
    pt_root = mega_root / "Projects and Tools"
    if pt_root.is_dir():
        for folder_name, kind in (
            ("Apps and Calculators", "html_tool"),
            ("Financial Calculators", "html_tool"),
            ("Research and Benchmarks", "research"),
            ("Stock Research", "research"),
            ("Notes and Handoffs", "handoff"),
        ):
            sub = pt_root / folder_name
            if not sub.is_dir():
                continue
            for p in sorted(sub.iterdir(), key=lambda x: x.name.lower()):
                if not p.is_file() or p.name.startswith("."):
                    continue
                if p.suffix.lower() in (".html", ".htm", ".md", ".txt", ".pdf"):
                    actual_kind = "html_tool" if (kind == "html_tool" and p.suffix.lower() in (".html", ".htm")) else kind
                    _add(p, actual_kind, f"MEGA / {folder_name} / {p.name}")

    desktop = home / "Desktop"
    if desktop.is_dir():
        for p in sorted(desktop.iterdir(), key=lambda x: x.name.lower()):
            if not p.is_file() or p.name.startswith("~$"):
                continue
            ext = p.suffix.lower()
            if ext == ".md":
                _add(p, "handoff", f"Desktop / {p.name}")
            elif ext in (".html", ".htm"):
                _add(p, "html_tool", f"Desktop / {p.name}")

    proj_root = dev_root / "Projects"
    if proj_root.is_dir():
        for proj_dir in sorted(proj_root.iterdir(), key=lambda x: x.name.lower()):
            if not proj_dir.is_dir() or proj_dir.name.startswith("."):
                continue
            pid = re.sub(r"[^a-z0-9]+", "-", proj_dir.name.lower()).strip("-")
            try:
                for p in sorted(proj_dir.iterdir(), key=lambda x: x.name.lower()):
                    if not p.is_file():
                        continue
                    low = p.name.lower()
                    if low in DOC_PRIORITY_NAMES or ("handoff" in low and p.suffix.lower() in (".md", ".txt")):
                        _add(p, "handoff" if "handoff" in low else "doc", f"{proj_dir.name} / {p.name}", project_id=pid)
                    elif p.suffix.lower() == ".html" and proj_dir.name.lower().startswith("shift"):
                        _add(p, "html_tool", f"{proj_dir.name} / {p.name}", project_id=pid, domain="work")
            except OSError:
                continue

    return {
        "knowledge": items,
        "actions": [],
        "summary": f"{len(items)} indexed docs/handoffs/tools",
    }
