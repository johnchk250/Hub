import fnmatch
import os
import uuid
import zipfile
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path

from . import config, locks, operations, util


DEFAULT_SENSITIVE_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.p12", "*.pfx", "*.key", "*.keystore", "*.jks",
    "key.properties", "keystore.properties",
    "id_rsa", "id_ed25519", "credentials.json", "secrets.json",
)


def _excluded_parts(cfg, project_cfg=None):
    values = list(cfg.get("backup_excludes", []))
    if project_cfg:
        values.extend(project_cfg.get("backup_excludes", []))
    return {str(e).lower() for e in values}


def _iter_source_files(root, excludes):
    root = Path(root)
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part.lower() in excludes for part in rel.parts):
            continue
        if p.is_file():
            yield p, rel


def _sensitive(rel, patterns):
    name = Path(rel).name.lower()
    rel_text = str(rel).replace("\\", "/").lower()
    return any(fnmatch.fnmatch(name, p.lower()) or
               fnmatch.fnmatch(rel_text, p.lower()) for p in patterns)


def verify_archive(path):
    path = Path(path)
    try:
        with zipfile.ZipFile(path, "r") as z:
            bad = z.testzip()
            if bad:
                return False, f"CRC verification failed at {bad}"
            if "_hub_manifest.txt" not in z.namelist():
                return False, "Hub manifest is missing"
        return True, "verified"
    except (OSError, zipfile.BadZipFile) as exc:
        return False, str(exc)


def create_backup(name, *, acquire_lock=True):
    _, proj = config.project(name)
    cfg = config.load()
    operation_id = operations.start("backup", project=name,
                                    request={"project": name})
    partial = None
    try:
        guard = locks.resource_lock(f"project-{name}") if acquire_lock else nullcontext()
        with guard:
            source = Path(proj["path"])
            if not source.is_dir():
                raise FileNotFoundError(f"Project source is missing: {source}")
            dest_dir = config.archive_root(name)
            dest_dir.mkdir(parents=True, exist_ok=True)
            zip_path = dest_dir / f"{util.timestamp()}_{operation_id}.zip"
            partial = dest_dir / f".{zip_path.name}.{uuid.uuid4().hex}.partial"
            excludes = _excluded_parts(cfg, proj)
            gi = util.git_info(source)
            count = 0
            sensitive = []
            patterns = tuple(cfg.get("backup_sensitive_patterns",
                                     DEFAULT_SENSITIVE_PATTERNS))
            policy = str(cfg.get("backup_sensitive_policy", "warn")).lower()
            print(f"[hub] Backing up {name} -> {zip_path}")
            operations.update(operation_id, phase="archiving")
            with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED,
                                 allowZip64=True) as z:
                manifest_lines = [
                    "format_version: 2",
                    f"project: {name}",
                    f"source: {source}",
                    f"created: {util.now_iso()}",
                    f"branch: {gi['branch'] if gi else 'n/a'}",
                    f"last_commit: {gi['commit_date'] if gi else 'n/a'}",
                    f"dirty_files: {gi['dirty'] if gi else 'n/a'}",
                    f"operation_id: {operation_id}",
                ]
                z.writestr("_hub_manifest.txt", "\n".join(manifest_lines) + "\n")
                for p, rel in _iter_source_files(source, excludes):
                    if _sensitive(rel, patterns):
                        sensitive.append(str(rel))
                        if policy == "exclude":
                            continue
                    z.write(p, str(rel))
                    count += 1
            ok, detail = verify_archive(partial)
            if not ok:
                raise RuntimeError(f"Backup verification failed: {detail}")
            os.replace(partial, zip_path)
            partial = None
            size_mb = zip_path.stat().st_size / (1 << 20)
            print(f"[hub] Archived and verified {count} files ({size_mb:.1f} MB)")
            if sensitive and policy == "warn":
                preview = ", ".join(sensitive[:5])
                more = f" (+{len(sensitive) - 5} more)" if len(sensitive) > 5 else ""
                print(f"[hub] WARNING: archive contains sensitive-looking files: {preview}{more}")
            _prune(name, int(cfg.get("keep_backups", 5)))
            util.record("backups", name)
            operations.finish(operation_id, 0, f"verified {count} files")
            return 0
    except locks.ResourceBusy as exc:
        print(f"[hub] {exc}")
        operations.finish(operation_id, 2, str(exc))
        return 2
    except Exception as exc:
        if partial and partial.exists():
            try:
                partial.unlink()
            except OSError:
                pass
        print(f"[hub] BACKUP FAILED: {exc}")
        operations.finish(operation_id, 1, str(exc))
        return 1


def _prune(name, keep):
    archives = sorted(config.archive_root(name).glob("*.zip"), reverse=True)
    policy = config.load().get("backup_retention", {})
    recent_count = max(1, int(policy.get("recent", keep)))
    daily_count = max(0, int(policy.get("daily", 0)))
    weekly_count = max(0, int(policy.get("weekly", 0)))
    monthly_count = max(0, int(policy.get("monthly", 0)))
    retained = set(archives[:recent_count])
    days, weeks, months = set(), set(), set()
    for archive in archives:
        try:
            created = datetime.strptime(archive.name[:15], "%Y%m%d_%H%M%S")
        except ValueError:
            retained.add(archive)
            continue
        day = created.date().isoformat()
        iso = created.isocalendar()
        week = (iso.year, iso.week)
        month = (created.year, created.month)
        if len(days) < daily_count and day not in days:
            days.add(day)
            retained.add(archive)
        if len(weeks) < weekly_count and week not in weeks:
            weeks.add(week)
            retained.add(archive)
        if len(months) < monthly_count and month not in months:
            months.add(month)
            retained.add(archive)
    for old in archives:
        if old in retained:
            continue
        print(f"[hub] Pruning old verified backup {old.name}")
        old.unlink()


def list_backups(name=None):
    names = [name] if name and name != "all" else list(config.load()["projects"].keys())
    for n in names:
        root = config.archive_root(n)
        archives = sorted(root.glob("*.zip"), reverse=True) if root.exists() else []
        print(f"{n}: {len(archives)} archive(s)")
        for a in archives[:10]:
            mb = a.stat().st_size / (1 << 20)
            ok, _ = verify_archive(a)
            print(f"  {a.name}  {mb:.1f} MB  {'verified' if ok else 'INVALID'}")


def restore_to(name, archive, destination):
    """Restore an archive into a new, empty destination directory."""
    _, proj = config.project(name)
    archive = Path(archive)
    if not archive.is_absolute():
        archive = config.archive_root(name) / archive
    destination = Path(destination).resolve()
    source = Path(proj["path"]).resolve()
    if destination == source or source in destination.parents:
        print("[hub] Refusing to restore over or inside the live project source.")
        return 1
    ok, detail = verify_archive(archive)
    if not ok:
        print(f"[hub] Archive is invalid: {detail}")
        return 1
    destination_existed = destination.exists()
    if destination_existed and any(destination.iterdir()):
        print(f"[hub] Restore destination must be empty: {destination}")
        return 1
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = destination.parent / f".{destination.name}.hub-restore-{uuid.uuid4().hex}"
    stage.mkdir()
    operation_id = operations.start("restore", project=name,
                                    request={"archive": str(archive),
                                             "destination": str(destination)})
    try:
        with zipfile.ZipFile(archive, "r") as z:
            root = stage.resolve()
            for member in z.infolist():
                target = (stage / member.filename).resolve()
                if target != root and root not in target.parents:
                    raise RuntimeError(f"Unsafe archive member: {member.filename}")
            z.extractall(stage)
        if destination_existed:
            destination.rmdir()
        stage.rename(destination)
        print(f"[hub] Restored {archive.name} -> {destination}")
        operations.finish(operation_id, 0)
        return 0
    except Exception as exc:
        if stage.exists():
            import shutil
            shutil.rmtree(stage, ignore_errors=True)
        print(f"[hub] RESTORE FAILED: {exc}")
        operations.finish(operation_id, 1, str(exc))
        return 1
