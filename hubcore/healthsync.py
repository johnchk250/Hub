import json
import os
from pathlib import Path

from . import config, util


def _index_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "health_index.json"


def _ignored_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "health_ignored.json"


def manifest_path():
    cfg = config.load()
    data_home = cfg.get("fhh_data_home")
    if not data_home:
        return None
    return Path(data_home) / "hub_inbox.json"


def _read_manifest():
    p = manifest_path()
    if p and p.exists():
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                items = data.get("items") if isinstance(data.get("items"), list) else []
                ignored = data.get("ignored") if isinstance(data.get("ignored"), list) else []
                return items, {normalize_rel(r) for r in ignored}
        except (OSError, json.JSONDecodeError):
            pass
    return [], set()


def _write_manifest(items, ignored):
    p = manifest_path()
    if not p:
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format_version": 1,
        "generated": util.now_iso(),
        "items": list(items),
        "ignored": sorted(ignored),
    }
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp, p)


def normalize_rel(rel):
    return str(rel or "").replace("/", "\\")


def load_ignored():
    _, ignored = _read_manifest()
    legacy = _ignored_path()
    if legacy.exists():
        try:
            with open(legacy, "r", encoding="utf-8") as f:
                old = {normalize_rel(r) for r in json.load(f)}
        except (OSError, json.JSONDecodeError, ValueError):
            old = set()
        if old - ignored:
            ignored |= old
            items, _ = _read_manifest()
            _write_manifest(items, ignored)
        legacy.unlink()
    return ignored


def save_ignored(ignored):
    items, _ = _read_manifest()
    _write_manifest(items, {normalize_rel(r) for r in ignored})


def ignore(rel):
    ignored = load_ignored()
    ignored.add(normalize_rel(rel))
    save_ignored(ignored)
    return normalize_rel(rel)


def restore(rel):
    ignored = load_ignored()
    ignored.discard(normalize_rel(rel))
    save_ignored(ignored)


def ignored_entries():
    return sorted(load_ignored())


def _load_index():
    p = _index_path()
    if p.exists():
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"mega": {}, "vault": {}}


def _save_index(index):
    with open(_index_path(), "w", encoding="utf-8") as f:
        json.dump(index, f)


def _scan_hashes(root, section, index):
    root = Path(root)
    hashes = set()
    current = {}
    changed = False
    if not root.exists():
        return hashes, current, changed
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name.startswith("~$") or p.name.startswith("."):
            continue
        rel = str(p.relative_to(root))
        try:
            sig = util.file_signature(p)
        except OSError:
            continue
        current[rel] = sig
        cached_sig = index[section].get(rel)
        if cached_sig == sig:
            cached_hash = index.get(f"{section}_hashes", {}).get(rel)
            if cached_hash:
                hashes.add(cached_hash)
                continue
        try:
            digest = util.sha256(p)
        except OSError:
            continue
        index.setdefault(f"{section}_hashes", {})[rel] = digest
        index[section][rel] = sig
        hashes.add(digest)
        changed = True
    stale = [k for k in list(index[section]) if k not in current]
    for k in stale:
        del index[section][k]
        index.get(f"{section}_hashes", {}).pop(k, None)
        changed = True
    return hashes, current, changed


def scan(save_index=False):
    cfg = config.load()
    index = _load_index()
    mega_hashes, mega_files, m1 = _scan_hashes(cfg["health_watch_dir"], "mega", index)
    vault_hashes, _, m2 = _scan_hashes(cfg["fhh_vault_medical_files"], "vault", index)
    if save_index and (m1 or m2):
        _save_index(index)
    pending = []
    ignored = load_ignored()
    watch_root = Path(cfg["health_watch_dir"])
    for rel, sig in sorted(mega_files.items()):
        rel_hash = index.get("mega_hashes", {}).get(rel)
        if rel_hash and rel_hash not in vault_hashes:
            if normalize_rel(rel) in ignored:
                continue
            person = rel.split("\\")[0].split("/")[0]
            size_mb = None
            p = watch_root / rel
            try:
                size_mb = p.stat().st_size / (1 << 20)
            except OSError:
                pass
            pending.append({"rel": rel, "person": person, "size_mb": size_mb})
    return pending


def stage_manifest():
    pending = scan(save_index=True)
    cfg = config.load()
    watch_root = Path(cfg["health_watch_dir"])
    index = _load_index()
    items = []
    for entry in pending:
        rel = entry["rel"]
        items.append({
            "rel": normalize_rel(rel),
            "person": entry["person"],
            "path": str(watch_root / rel),
            "sha256": index.get("mega_hashes", {}).get(rel, ""),
            "size_mb": entry.get("size_mb"),
        })
    ignored = load_ignored()
    _write_manifest(items, ignored)
    return len(items)


def print_pending(pending=None):
    if pending is None:
        pending = scan()
    if not pending:
        print("Health docs: nothing pending. MEGA Health folder is fully imported.")
        return
    print(f"Health docs: {len(pending)} pending (in MEGA, not yet in FHH vault):")
    by_person = {}
    for item in pending:
        by_person.setdefault(item["person"], []).append(item)
    for person in sorted(by_person):
        print(f"  {person}: {len(by_person[person])} file(s)")
        for item in by_person[person]:
            mb = f" ({item['size_mb']:.1f} MB)" if item["size_mb"] is not None else ""
            print(f"    - {item['rel']}{mb}")
    print("\nImport via Family Health Hub ('hub open fhh'), then re-run 'hub health'.")
