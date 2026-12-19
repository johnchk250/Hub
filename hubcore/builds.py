import os
import shutil
import subprocess
import threading
import uuid
import zipfile
from pathlib import Path

from . import backups, config, locks, operations, util

_op_ctx = threading.local()


def _java_env_setup():
    if os.environ.get("JAVA_HOME"):
        return
    candidates = [
        Path(r"C:\Program Files\Android\Android Studio\jbr\bin\java.exe"),
        Path(r"C:\Program Files\Android\Android Studio\jre\bin\java.exe"),
        Path(r"C:\Program Files\Java"),
        Path(r"C:\Program Files\Eclipse Adoptium"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            java_home = candidate.parent.parent
        elif candidate.is_dir():
            java = next(candidate.glob("*/bin/java.exe"), None)
            if not java:
                continue
            java_home = java.parent.parent
        else:
            continue
        os.environ["JAVA_HOME"] = str(java_home)
        os.environ["PATH"] = str(java_home) + os.pathsep + os.environ["PATH"]
        return


def _release_root(name, deploy_dir):
    return Path(deploy_dir).parent / "Hub Releases" / name


def _zip_folder(folder, zip_path):
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = zip_path.with_name(f".{zip_path.name}.{uuid.uuid4().hex}.partial")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for p in sorted(Path(folder).rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(folder))
        with zipfile.ZipFile(tmp, "r") as z:
            bad = z.testzip()
            if bad:
                raise RuntimeError(f"Release archive CRC failure: {bad}")
        os.replace(tmp, zip_path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _archive_release(name, deploy_dir, *, label="release"):
    release_root = _release_root(name, deploy_dir)
    release_root.mkdir(parents=True, exist_ok=True)
    archive = release_root / f"{util.timestamp()}_{label}_{uuid.uuid4().hex[:8]}.zip"
    _zip_folder(Path(deploy_dir), archive)
    return archive


def _prune_releases(name, deploy_dir):
    keep = max(1, int(config.load().get("keep_releases", 3)))
    archives = sorted(_release_root(name, deploy_dir).glob("*.zip"), reverse=True)
    for old in archives[keep:]:
        try:
            old.unlink()
        except OSError as exc:
            print(f"[hub] WARNING: could not prune release {old.name}: {exc}")


def _validate_release(folder, proj):
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"Build output directory missing: {folder}")
    exe_name = str(proj.get("deploy_exe", "")).strip()
    if exe_name and not (folder / exe_name).is_file():
        raise FileNotFoundError(f"Required build output missing: {folder / exe_name}")
    if not any(p.is_file() for p in folder.rglob("*")):
        raise RuntimeError(f"Build output is empty: {folder}")


def _swap_directory(name, deploy_dir, stage):
    deploy_dir = Path(deploy_dir)
    stage = Path(stage)
    parent = deploy_dir.parent
    old = parent / f".{name}.hub-old-{uuid.uuid4().hex}"
    had_current = deploy_dir.exists()
    try:
        if had_current:
            deploy_dir.rename(old)
        try:
            stage.rename(deploy_dir)
        except Exception:
            if had_current and old.exists() and not deploy_dir.exists():
                old.rename(deploy_dir)
            raise
        if old.exists():
            try:
                shutil.rmtree(old)
            except OSError as exc:
                print(f"[hub] WARNING: deployed successfully but could not clean {old}: {exc}")
    except Exception:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise


def _deploy(name, proj, deploy_dir):
    source = Path(proj["path"]) / proj["build_output"]
    _validate_release(source, proj)
    deploy_dir = Path(deploy_dir)
    deploy_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = deploy_dir.parent / f".{name}.hub-stage-{uuid.uuid4().hex}"
    shutil.copytree(source, stage)
    try:
        _validate_release(stage, proj)
        if deploy_dir.exists():
            archive = _archive_release(name, deploy_dir)
            print(f"[hub] Verified previous release -> {archive}")
        _swap_directory(name, deploy_dir, stage)
        _prune_releases(name, deploy_dir)
        print(f"[hub] Atomically deployed {name} -> {deploy_dir}")
        return 0
    except Exception:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise


def _task_command(task):
    if isinstance(task, str):
        return task, None, None, {}, [], []
    if isinstance(task, list):
        return [str(v) for v in task], False, None, {}, [], []
    if isinstance(task, dict):
        command = task.get("command")
        if isinstance(command, list):
            command = [str(v) for v in command]
        elif not isinstance(command, str):
            raise ValueError("Structured task requires a string or list 'command'.")
        timeout = task.get("timeout_minutes")
        timeout_seconds = float(timeout) * 60 if timeout else None
        return (command, bool(task.get("shell", isinstance(command, str))),
                timeout_seconds, task.get("env", {}), task.get("outputs", []),
                task.get("requires", []))
    raise ValueError(f"Unsupported task definition: {task!r}")


def _run_task(task_name, task, proj):
    operation_id = getattr(_op_ctx, "operation_id", None)
    command, shell, timeout, env, outputs, requires = _task_command(task)
    missing_tools = [str(tool) for tool in requires if shutil.which(str(tool)) is None]
    if missing_tools:
        msg = f"[hub] Missing required commands: {', '.join(missing_tools)}"
        print(msg)
        if operation_id:
            operations.append_log(operation_id, msg)
        return 1
    print(f"[hub] task: {task_name}")
    rc = util.run(command, cwd=proj["path"], shell=shell,
                  timeout=timeout, env=env, operation_id=operation_id)
    if rc == 0:
        missing_outputs = [str(output) for output in outputs
                           if not (Path(proj["path"]) / str(output)).exists()]
        if missing_outputs:
            msg = f"[hub] Required task outputs missing: {', '.join(missing_outputs)}"
            print(msg)
            if operation_id:
                operations.append_log(operation_id, msg)
            return 1
    return rc


def _resolve_flutter_dependencies(project_path):
    flutter_bin = shutil.which("flutter") or "flutter"
    try:
        result = subprocess.run(
            [flutter_bin, "pub", "get"],
            cwd=str(project_path),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as exc:
        print(f"[hub] Flutter dependency resolution failed: {exc}")
        return 127
    if result.returncode != 0:
        output = "\n".join(part.rstrip() for part in
                           (result.stdout, result.stderr) if part)
        if output:
            print(output)
        print(f"[hub] Flutter dependency resolution failed with exit code {result.returncode}.")
    return result.returncode


def _run_build_steps(name, proj, apk=False, operation_id=None):
    tasks = proj.get("tasks", {})
    _java_env_setup()
    prev_op = getattr(_op_ctx, "operation_id", None)
    _op_ctx.operation_id = operation_id
    try:
        if proj.get("type") == "flutter":
            operations.update(operation_id, phase="dependencies",
                              message="Resolving Flutter dependencies")
            rc = _resolve_flutter_dependencies(proj["path"])
            if rc != 0:
                return rc

        operations.update(operation_id, phase="build", message="Running primary build")
        if "build" in tasks:
            rc = _run_task("build", tasks["build"], proj)
        elif proj.get("type") == "flutter":
            rc = util.run([shutil.which("flutter") or "flutter", "build", "windows", "--release", "--no-pub"],
                          cwd=proj["path"], operation_id=operation_id)
        elif proj.get("type") == "pyinstaller":
            script_name = proj.get("build_script", "Build-Windows-EXE.ps1")
            script = Path(proj["path"]) / script_name
            if not script.exists():
                print(f"[hub] Build script missing: {script}")
                return 1
            rc = util.run([
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
            ], cwd=proj["path"], operation_id=operation_id)
        else:
            print(f"[hub] No build task or supported type configured for {name}.")
            return 1
        if rc != 0:
            return rc

        if apk:
            operations.update(operation_id, phase="build-apk",
                              message="Running additional Android build")
            apk_task = tasks.get("build:apk") or tasks.get("build_apk")
            if apk_task:
                rc = _run_task("build:apk", apk_task, proj)
            elif proj.get("type") == "flutter":
                rc = util.run([shutil.which("flutter") or "flutter", "build", "apk", "--release", "--no-pub"],
                              cwd=proj["path"], operation_id=operation_id)
            else:
                print(f"[hub] {name} has no Android build task; primary build completed.")
                rc = 0
            if rc != 0:
                return rc

        operations.update(operation_id, phase="deploy", message="Deploying verified release")
        deploy_task = tasks.get("deploy")
        if deploy_task:
            rc = _run_task("deploy", deploy_task, proj)
            if rc != 0:
                return rc
        elif proj.get("deploy_dir") and proj.get("build_output"):
            return _deploy(name, proj, proj["deploy_dir"])
        return 0
    finally:
        _op_ctx.operation_id = prev_op


def build(name, apk=False):
    cfg = config.load()
    targets = list(cfg["projects"].keys()) if name == "all" else [config.project(name)[0]]
    results = []
    for target in targets:
        _, proj = config.project(target)
        operation_id = operations.start(
            "build", project=target, task="build",
            request={"project": target, "apk": bool(apk)},
        )
        print(f"\n===== Building {target} =====")
        try:
            with locks.resource_lock(f"project-{target}"):
                rc = _run_build_steps(target, proj, apk=apk, operation_id=operation_id)
                if rc == 0:
                    util.record("builds", target)
                    print(f"[hub] {target}: build and deploy OK")
                    operations.update(operation_id, phase="backup",
                                      message="Creating verified source backup")
                    backup_rc = backups.create_backup(target, acquire_lock=False)
                    if backup_rc != 0:
                        print(f"[hub] {target}: build OK, required backup FAILED")
                        rc = 3
        except locks.ResourceBusy as exc:
            print(f"[hub] {exc}")
            rc = 2
        except Exception as exc:
            print(f"[hub] {target}: BUILD FAILED: {exc}")
            rc = 1
        operations.finish(operation_id, rc)
        if rc != 0:
            print(f"[hub] {target}: WORKFLOW FAILED (code {rc})")
        results.append((target, rc))

    print("\n===== Build summary =====")
    ok = True
    for target, rc in results:
        mark = "OK " if rc == 0 else "FAIL"
        ok = ok and rc == 0
        print(f"  [{mark}] {target}")
    return 0 if ok else 1


def _safe_extract_release(archive, destination):
    destination = Path(destination)
    root = destination.resolve()
    with zipfile.ZipFile(archive, "r") as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError(f"Release archive CRC failure: {bad}")
        for member in z.infolist():
            target = (destination / member.filename).resolve()
            if target != root and root not in target.parents:
                raise RuntimeError(f"Unsafe release member: {member.filename}")
        z.extractall(destination)


def rollback(name, archive=None):
    _, proj = config.project(name)
    deploy_dir = proj.get("deploy_dir")
    if not deploy_dir:
        print(f"[hub] {name} has no deploy_dir; nothing to roll back.")
        return 1
    deploy_dir = Path(deploy_dir)
    release_root = _release_root(name, deploy_dir)
    if archive:
        source_archive = Path(archive)
        if not source_archive.is_absolute():
            source_archive = release_root / source_archive
    else:
        archives = sorted(release_root.glob("*.zip"), reverse=True)
        if archives:
            source_archive = archives[0]
        else:
            legacy = deploy_dir.parent / f"{name}_release_prev.zip"
            source_archive = legacy if legacy.exists() else None
    if not source_archive or not source_archive.exists():
        print(f"[hub] No verified rollback release found for {name}.")
        return 1

    operation_id = operations.start("rollback", project=name,
                                    request={"archive": str(source_archive)})
    stage = deploy_dir.parent / f".{name}.hub-rollback-{uuid.uuid4().hex}"
    try:
        with locks.resource_lock(f"project-{name}"):
            operations.update(operation_id, phase="extract",
                              message=f"Preparing {source_archive.name}")
            stage.mkdir(parents=True)
            _safe_extract_release(source_archive, stage)
            _validate_release(stage, proj)
            if deploy_dir.exists():
                current_archive = _archive_release(name, deploy_dir, label="pre-rollback")
                print(f"[hub] Current release preserved -> {current_archive}")
            _swap_directory(name, deploy_dir, stage)
            _prune_releases(name, deploy_dir)
            print(f"[hub] Rollback complete -> {source_archive.name}")
            operations.finish(operation_id, 0)
            return 0
    except locks.ResourceBusy as exc:
        print(f"[hub] {exc}")
        operations.finish(operation_id, 2, str(exc))
        return 2
    except Exception as exc:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        print(f"[hub] ROLLBACK FAILED: {exc}")
        operations.finish(operation_id, 1, str(exc))
        return 1
