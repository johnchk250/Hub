import json
from pathlib import Path

from . import atomic, config, locks, util


def _index_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "health_index.json"


def _ignored_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "health_ignored.json"


def _ignored_meta_path():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR / "health_ignored_hashes.json"


def manifest_path():
    cfg = config.load()
    data_home = cfg.get("fhh_data_home")
    if not data_home:
        return None
    return Path(data_home) / "hub_inbox.json"


def _read_manifest():
    p = manifest_path()
    data = atomic.load_json(p, default={}, use_last_good=True) if p else {}
    if isinstance(data, dict):
        items = data.get("items") if isinstance(data.get("items"), list) else []
        ignored = data.get("ignored") if isinstance(data.get("ignored"), list) else []
        return items, {normalize_rel(r) for r in ignored}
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
    atomic.write_json(p, payload, keep_last_good=True)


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
            with locks.resource_lock("health-manifest"):
                _regenerate_manifest(ignored, _load_ignored_hashes())
        legacy.unlink()
    return ignored


def save_ignored(ignored):
    normalized = {normalize_rel(r) for r in ignored}
    with locks.resource_lock("health-manifest"):
        old_hashes = _load_ignored_hashes()
        hashes = {rel: digest for rel, digest in old_hashes.items()
                  if rel in normalized}
        _regenerate_manifest(normalized, hashes)


def ignore(rel):
    normalized = normalize_rel(rel)
    with locks.resource_lock("health-manifest"):
        _, ignored = _read_manifest()
        ignored_hashes = _load_ignored_hashes()
        ignored.add(normalized)
        index = _load_index()
        digest = index.get("mega_hashes", {}).get(normalized)
        if digest is None:
            digest = index.get("mega_hashes", {}).get(str(rel))
        if digest:
            ignored_hashes[normalized] = digest
        _regenerate_manifest(ignored, ignored_hashes)
    return normalized


def restore(rel):
    normalized = normalize_rel(rel)
    with locks.resource_lock("health-manifest"):
        _, ignored = _read_manifest()
        ignored_hashes = _load_ignored_hashes()
        ignored.discard(normalized)
        ignored_hashes.pop(normalized, None)
        _regenerate_manifest(ignored, ignored_hashes)


def ignored_entries():
    return sorted(load_ignored())


def _load_ignored_hashes():
    value = atomic.load_json(_ignored_meta_path(), default={}, use_last_good=True)
    if not isinstance(value, dict):
        return {}
    return {normalize_rel(k): str(v) for k, v in value.items()}


def _save_ignored_hashes(value):
    atomic.write_json(_ignored_meta_path(), value, keep_last_good=True)


def _load_index():
    p = _index_path()
    value = atomic.load_json(p, default={}, use_last_good=True)
    if not isinstance(value, dict):
        value = {}
    for key in ("mega", "vault", "mega_hashes", "vault_hashes"):
        if not isinstance(value.get(key), dict):
            value[key] = {}
    return value


def _save_index(index):
    atomic.write_json(_index_path(), index, indent=None, keep_last_good=True)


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


def scan(save_index=False, ignored_override=None, ignored_hashes_override=None):
    cfg = config.load()
    index = _load_index()
    mega_hashes, mega_files, m1 = _scan_hashes(cfg["health_watch_dir"], "mega", index)
    vault_hashes, _, m2 = _scan_hashes(cfg["fhh_vault_medical_files"], "vault", index)
    if save_index and (m1 or m2):
        _save_index(index)
    pending = []
    if ignored_override is None:
        _, ignored = _read_manifest()
        ignored_hashes = _load_ignored_hashes()
    else:
        ignored = {normalize_rel(r) for r in ignored_override}
        ignored_hashes = ignored_hashes_override or {}
    watch_root = Path(cfg["health_watch_dir"])
    for rel, sig in sorted(mega_files.items()):
        rel_hash = index.get("mega_hashes", {}).get(rel)
        if rel_hash and rel_hash not in vault_hashes:
            normalized = normalize_rel(rel)
            if normalized in ignored:
                ignored_digest = ignored_hashes.get(normalized)
                if not ignored_digest or ignored_digest == rel_hash:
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


def _regenerate_manifest(ignored, ignored_hashes):
    pending = scan(save_index=True, ignored_override=ignored,
                   ignored_hashes_override=ignored_hashes)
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
    # A replacement file at an ignored path becomes pending again. Remove the
    # stale ignore from the shared list while keeping legacy path-only ignores.
    index_hashes = index.get("mega_hashes", {})
    stale_ignores = []
    for rel, old_digest in list(ignored_hashes.items()):
        current_digest = index_hashes.get(rel)
        if current_digest is None:
            current_digest = index_hashes.get(rel.replace("\\", "/"))
        if current_digest and current_digest != old_digest:
            stale_ignores.append(rel)
    for rel in stale_ignores:
        ignored.discard(rel)
        ignored_hashes.pop(rel, None)
    _save_ignored_hashes({rel: digest for rel, digest in ignored_hashes.items()
                          if rel in ignored})
    _write_manifest(items, ignored)
    return len(items)


def stage_manifest():
    with locks.resource_lock("health-manifest"):
        _, ignored = _read_manifest()
        ignored_hashes = _load_ignored_hashes()
        return _regenerate_manifest(ignored, ignored_hashes)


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
