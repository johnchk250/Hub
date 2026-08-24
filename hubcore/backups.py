import zipfile
from pathlib import Path

from . import config, util


def _excluded_parts(cfg):
    return {e.lower() for e in cfg.get("backup_excludes", [])}


def _iter_source_files(root, excludes):
    root = Path(root)
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part.lower() in excludes for part in rel.parts):
            continue
        if p.is_file():
            yield p, rel


def create_backup(name):
    _, proj = config.project(name)
    cfg = config.load()
    dest_dir = config.archive_root(name)
    dest_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dest_dir / f"{util.timestamp()}.zip"
    excludes = _excluded_parts(cfg)
    gi = util.git_info(proj["path"])
    count = 0
    print(f"[hub] Backing up {name} -> {zip_path}")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        manifest_lines = [
            f"project: {name}",
            f"source: {proj['path']}",
            f"created: {util.timestamp()}",
            f"branch: {gi['branch'] if gi else 'n/a'}",
            f"last_commit: {gi['commit_date'] if gi else 'n/a'}",
            f"dirty_files: {gi['dirty'] if gi else 'n/a'}",
        ]
        z.writestr("_hub_manifest.txt", "\n".join(manifest_lines) + "\n")
        for p, rel in _iter_source_files(proj["path"], excludes):
            z.write(p, str(rel))
            count += 1
    size_mb = zip_path.stat().st_size / (1 << 20)
    print(f"[hub] Archived {count} files ({size_mb:.1f} MB)")
    _prune(name, int(cfg.get("keep_backups", 5)))
    util.record("backups", name)
    return 0


def _prune(name, keep):
    archives = sorted(config.archive_root(name).glob("*.zip"), reverse=True)
    for old in archives[keep:]:
        print(f"[hub] Pruning old backup {old.name}")
        old.unlink()


def list_backups(name=None):
    names = [name] if name and name != "all" else list(config.load()["projects"].keys())
    for n in names:
        root = config.archive_root(n)
        archives = sorted(root.glob("*.zip"), reverse=True) if root.exists() else []
        print(f"{n}: {len(archives)} archive(s)")
        for a in archives[:5]:
            mb = a.stat().st_size / (1 << 20)
            print(f"  {a.stem}  {mb:.1f} MB")
