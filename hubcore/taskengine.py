import json
import shutil
from pathlib import Path

from . import backups, builds, config, locks, operations, status, util


def _task_command(task):
    if isinstance(task, str):
        return task, None, None, {}, []
    if isinstance(task, list):
        return [str(v) for v in task], False, None, {}, []
    if not isinstance(task, dict):
        raise ValueError("Task must be a command string, argument list, or object.")
    command = task.get("command")
    if isinstance(command, list):
        command = [str(v) for v in command]
    elif not isinstance(command, str):
        raise ValueError("Structured task requires 'command'.")
    timeout = task.get("timeout_minutes")
    timeout_seconds = float(timeout) * 60 if timeout else None
    return (command, bool(task.get("shell", isinstance(command, str))),
            timeout_seconds, task.get("env", {}), task.get("outputs", []))


def _check_requirements(task):
    if not isinstance(task, dict):
        return []
    return [str(command) for command in task.get("requires", [])
            if shutil.which(str(command)) is None]


def run_project_task(project_name, task_name):
    _, project = config.project(project_name)
    tasks = project.get("tasks", {})
    if task_name not in tasks:
        print(f"[hub] Unknown task '{task_name}' for {project_name}. "
              f"Known: {', '.join(tasks) or '(none)'}")
        return 1
    task = tasks[task_name]
    operation_id = operations.start(
        "task", project=project_name, task=task_name,
        request={"project": project_name, "task": task_name},
    )
    try:
        with locks.resource_lock(f"project-{project_name}"):
            missing = _check_requirements(task)
            if missing:
                raise RuntimeError("Missing required commands: " + ", ".join(missing))
            command, shell, timeout, env, outputs = _task_command(task)
            operations.update(operation_id, phase="run",
                              message=f"Running task {task_name}")
            rc = util.run(command, cwd=project["path"], shell=shell,
                          timeout=timeout, env=env, operation_id=operation_id)
            if rc == 0:
                missing_outputs = [
                    output for output in outputs
                    if not (Path(project["path"]) / str(output)).exists()
                ]
                if missing_outputs:
                    print("[hub] Required task outputs missing: " +
                          ", ".join(str(v) for v in missing_outputs))
                    rc = 1
            operations.finish(operation_id, rc)
            return rc
    except locks.ResourceBusy as exc:
        print(f"[hub] {exc}")
        operations.finish(operation_id, 2, str(exc))
        return 2
    except Exception as exc:
        print(f"[hub] TASK FAILED: {exc}")
        operations.finish(operation_id, 1, str(exc))
        return 1


def _run_routine_step(step):
    if not isinstance(step, dict):
        print(f"[hub] Invalid routine step: {step!r}")
        return 1
    action = step.get("action")
    project = step.get("project")
    if action == "build":
        return builds.build(project or "all", apk=bool(step.get("apk")))
    if action == "backup":
        names = list(config.load()["projects"]) if project in (None, "all") else [project]
        results = [backups.create_backup(name) for name in names]
        return 0 if all(rc == 0 for rc in results) else 1
    if action == "task":
        return run_project_task(project, step.get("task"))
    if action == "sync":
        return status.sync(apply=bool(step.get("apply", False)))
    if action == "doctor":
        return status.doctor()
    print(f"[hub] Unknown routine action: {action}")
    return 1


def run_routine(name):
    routine = config.load().get("routines", {}).get(name)
    if routine is None:
        known = ", ".join(config.load().get("routines", {})) or "(none)"
        print(f"[hub] Unknown routine '{name}'. Known: {known}")
        return 1
    if isinstance(routine, dict):
        steps = routine.get("steps", [])
        continue_on_error = bool(routine.get("continue_on_error", False))
    else:
        steps = routine
        continue_on_error = False
    if not isinstance(steps, list) or not steps:
        print(f"[hub] Routine '{name}' has no steps.")
        return 1
    operation_id = operations.start("routine", task=name,
                                    request={"routine": name})
    failures = 0
    for index, step in enumerate(steps, 1):
        operations.update(operation_id, phase=f"step-{index}",
                          message=f"Routine {name}: step {index}/{len(steps)}")
        print(f"\n===== Routine {name}: step {index}/{len(steps)} =====")
        rc = _run_routine_step(step)
        if rc != 0:
            failures += 1
            if not continue_on_error:
                break
    rc = 0 if failures == 0 else 1
    operations.finish(operation_id, rc,
                      None if rc == 0 else f"{failures} step(s) failed")
    return rc


def retry(operation_id):
    operation = operations.get(operation_id)
    if not operation:
        print(f"[hub] Operation {operation_id} not found.")
        return 1
    try:
        request = json.loads(operation.get("request_json") or "{}")
    except json.JSONDecodeError:
        request = {}
    kind = operation.get("kind")
    if kind == "build":
        return builds.build(request.get("project"), apk=bool(request.get("apk")))
    if kind == "backup":
        return backups.create_backup(request.get("project"))
    if kind == "task":
        return run_project_task(request.get("project"), request.get("task"))
    if kind == "routine":
        return run_routine(request.get("routine"))
    if kind == "sync":
        return status.sync(apply=bool(request.get("apply")))
    print(f"[hub] Operation type '{kind}' is not retryable.")
    return 1
