import os
import shutil
import zipfile
from pathlib import Path

from . import backups, config, util


def _java_env_setup():
    if os.environ.get("JAVA_HOME"):
        return
    candidates = [
        Path(r"C:\Program Files\Android\Android Studio\jbr\bin\java.exe"),
        Path(r"C:\Program Files\Android\Android Studio\jre\bin\java.exe"),
        Path(r"C:\Program Files\Java"),
        Path(r"C:\Program Files\Eclipse Adoptium"),
    ]
    for c in candidates:
        if c.is_file():
            os.environ["JAVA_HOME"] = str(c.parent.parent)
            os.environ["PATH"] = os.environ["JAVA_HOME"] + os.pathsep + os.environ["PATH"]
            return
        elif c.is_dir():
            for sub in c.glob("*/bin/java.exe"):
                os.environ["JAVA_HOME"] = str(sub.parent.parent)
                os.environ["PATH"] = os.environ["JAVA_HOME"] + os.pathsep + os.environ["PATH"]
                return


def _deploy(name, proj, deploy_dir):
    src = Path(proj["path"]) / proj["build_output"]
    exe_name = proj.get("deploy_exe", "")
    new_exe = src / exe_name if exe_name else src
    dst_exe = Path(deploy_dir) / exe_name if exe_name else Path(deploy_dir)
    if exe_name and not new_exe.exists():
        print(f"[hub] Build output missing: {new_exe}")
        return 1
    if dst_exe.exists():
        prev_zip = Path(deploy_dir).parent / f"{name}_release_prev.zip"
        _zip_folder(Path(deploy_dir), prev_zip)
        print(f"[hub] Previous release saved -> {prev_zip}")
    shutil.copytree(src, deploy_dir, dirs_exist_ok=True)
    print(f"[hub] Deployed {name} -> {deploy_dir}")
    return 0


def _zip_folder(folder, zip_path):
    tmp = Path(str(zip_path) + ".tmp")
    if tmp.exists():
        tmp.unlink()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(Path(folder).rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(folder))
    if zip_path.exists():
        zip_path.unlink()
    tmp.rename(zip_path)


def _flutter_windows(name, proj, apk=False):
    _java_env_setup()
    rc = util.run(["flutter", "build", "windows", "--release"], cwd=proj["path"])
    if rc != 0:
        return rc
    if apk:
        rc = util.run(["flutter", "build", "apk", "--release"], cwd=proj["path"])
        if rc != 0:
            return rc
    deploy_dir = proj.get("deploy_dir")
    if deploy_dir:
        rc = _deploy(name, proj, deploy_dir)
        if rc != 0:
            return rc
    return 0


def _pyinstaller(name, proj):
    script_name = proj.get("build_script", "Build-Windows-EXE.ps1")
    script = Path(proj["path"]) / script_name
    if not script.exists():
        print(f"[hub] Build script missing: {script}")
        return 1
    return util.run([
        "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
    ], cwd=proj["path"])


def _run_tasks(name, proj, apk=False):
    tasks = proj.get("tasks", {})
    cwd = proj["path"]
    _java_env_setup()

    build_cmd = None
    if apk and ("build:apk" in tasks or "build_apk" in tasks):
        build_cmd = tasks.get("build:apk") or tasks.get("build_apk")
    elif "build" in tasks:
        build_cmd = tasks["build"]

    if build_cmd:
        rc = util.run(build_cmd, cwd=cwd)
        if rc != 0:
            return rc
    elif apk and proj.get("type") == "flutter":
        rc = util.run(["flutter", "build", "apk", "--release"], cwd=cwd)
        if rc != 0:
            return rc

    deploy_cmd = tasks.get("deploy")
    if deploy_cmd:
        rc = util.run(deploy_cmd, cwd=cwd)
        if rc != 0:
            return rc
    elif proj.get("deploy_dir") and proj.get("build_output"):
        rc = _deploy(name, proj, proj["deploy_dir"])
        if rc != 0:
            return rc

    return 0


def build(name, apk=False):
    cfg = config.load()
    targets = list(cfg["projects"].keys()) if name == "all" else [config.project(name)[0]]
    results = []
    for t in targets:
        _, proj = config.project(t)
        print(f"\n===== Building {t} =====")
        if "tasks" in proj and proj["tasks"]:
            rc = _run_tasks(t, proj, apk=apk)
        elif proj.get("type") == "flutter":
            rc = _flutter_windows(t, proj, apk=apk)
        elif proj.get("type") == "pyinstaller":
            rc = _pyinstaller(t, proj)
        else:
            print(f"[hub] No build task or supported type configured for {t}.")
            rc = 1
        if rc == 0:
            util.record("builds", t)
            print(f"[hub] {t}: build OK")
            brc = backups.create_backup(t)
            if brc != 0:
                print(f"[hub] WARNING: post-build backup failed for {t}")
        else:
            print(f"[hub] {t}: BUILD FAILED (code {rc})")
        results.append((t, rc))
    print("\n===== Build summary =====")
    ok = True
    for t, rc in results:
        mark = "OK " if rc == 0 else "FAIL"
        if rc != 0:
            ok = False
        print(f"  [{mark}] {t}")
    return 0 if ok else 1


def rollback(name):
    _, proj = config.project(name)
    deploy_dir = proj.get("deploy_dir")
    if not deploy_dir:
        print(f"[hub] {name} has no deploy_dir; nothing to roll back.")
        return 1
    prev_zip = Path(deploy_dir).parent / f"{name}_release_prev.zip"
    if not prev_zip.exists():
        print(f"[hub] No rollback archive at {prev_zip}")
        return 1
    print(f"[hub] Restoring {prev_zip} -> {deploy_dir}")
    with zipfile.ZipFile(prev_zip) as z:
        z.extractall(deploy_dir)
    util.record("builds", name)
    print("[hub] Rollback complete.")
    return 0

