import shutil
import sys
from pathlib import Path

from . import config, status, util, watcher


def _csc_path():
    candidates = [
        Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
        Path(r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"),
    ]
    return next((path for path in candidates if path.exists()), None)


def run(*, apply=False, install_watcher=False):
    root = config.HUB_ROOT
    venv_python = root / ".venv" / "Scripts" / "python.exe"
    checks = {
        "Python": Path(sys.executable).exists(),
        "Git": shutil.which("git") is not None,
        "PowerShell": shutil.which("powershell") is not None,
        ".NET Framework compiler": _csc_path() is not None,
        "Virtual environment": venv_python.exists(),
        "Configuration": not config.validate(config.load_raw())[0],
    }
    for label, ok in checks.items():
        print(f"  [{'OK  ' if ok else 'MISS'}] {label}")
    if not apply:
        print("[hub] Bootstrap audit only. Use --apply to repair the local runtime.")
        return 0 if all(checks.values()) else 1

    if not venv_python.exists():
        rc = util.run([sys.executable, "-m", "venv", str(root / ".venv")])
        if rc != 0:
            return rc
    rc = util.run([str(venv_python), "-m", "pip", "install", "-r",
                   str(root / "requirements.txt")], cwd=root)
    if rc != 0:
        return rc
    rc = util.run(["cmd", "/c", str(root / "build_gui.bat")], cwd=root)
    if rc != 0:
        return rc
    if install_watcher:
        # Use the repaired venv for future watcher startup even if bootstrap was
        # launched by another Python interpreter.
        original = sys.executable
        try:
            sys.executable = str(venv_python)
            rc = watcher.install_task()
        finally:
            sys.executable = original
        if rc != 0:
            return rc
    print("[hub] Bootstrap complete; running doctor.")
    return status.doctor()
