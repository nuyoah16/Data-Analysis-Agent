#!/usr/bin/env python3
"""Create and update traceable analysis run workspaces."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Iterator
import uuid


DATA_ANALYSIS_DIR = Path(__file__).resolve().parents[1]
DEFAULT_RUNS_DIR = DATA_ANALYSIS_DIR / "runs"
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

RUN_TRANSITIONS = {
    "planned": {"running", "failed"},
    "running": {"review", "failed"},
    "review": {"running", "completed", "failed"},
    "completed": set(),
    "failed": set(),
}

ATTEMPT_TRANSITIONS = {
    "planned": {"running", "failed"},
    "running": {"review", "completed", "failed"},
    "review": {"running", "completed", "failed"},
    "completed": set(),
    "failed": set(),
}

ATTEMPT_DIRECTORIES = ("inputs", "sql", "data", "analysis", "report", "logs")


class RunManagerError(ValueError):
    """Raised when a run operation violates the artifact contract."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def generate_run_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}-{uuid.uuid4().hex[:8]}"


def validate_identifier(value: str, label: str) -> str:
    if not IDENTIFIER_PATTERN.fullmatch(value):
        raise RunManagerError(f"Invalid {label}: {value!r}")
    return value


def runs_dir() -> Path:
    return Path(os.getenv("DATA_ANALYSIS_RUNS_DIR", DEFAULT_RUNS_DIR)).expanduser().resolve()


def run_dir(run_id: str) -> Path:
    return runs_dir() / validate_identifier(run_id, "run_id")


def atomic_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False, indent=2, sort_keys=True)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def load_json(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as source:
            value = json.load(source)
    except FileNotFoundError as error:
        raise RunManagerError(f"Required artifact does not exist: {path}") from error
    except json.JSONDecodeError as error:
        raise RunManagerError(f"Invalid JSON artifact: {path}: {error}") from error
    if not isinstance(value, dict):
        raise RunManagerError(f"JSON artifact must contain an object: {path}")
    return value


@contextmanager
def locked_manifest(target_run_dir: Path) -> Iterator[dict[str, Any]]:
    if not target_run_dir.is_dir() or not (target_run_dir / "manifest.json").is_file():
        raise RunManagerError(f"Unknown run directory: {target_run_dir}")
    lock_path = target_run_dir / ".manifest.lock"
    with lock_path.open("a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        manifest_path = target_run_dir / "manifest.json"
        manifest = load_json(manifest_path)
        try:
            yield manifest
            manifest["updated_at"] = utc_now()
            atomic_write_json(manifest_path, manifest)
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def append_event(
    manifest: dict[str, Any],
    *,
    event: str,
    actor: str,
    message: str,
    task_id: str | None = None,
    attempt_id: str | None = None,
) -> None:
    manifest["events"].append(
        {
            "event": event,
            "actor": actor,
            "message": message,
            "task_id": task_id,
            "attempt_id": attempt_id,
            "timestamp": utc_now(),
        }
    )


def initialize_run(args: argparse.Namespace) -> dict[str, Any]:
    run_id = validate_identifier(args.run_id or generate_run_id(), "run_id")
    target = run_dir(run_id)
    target.mkdir(parents=True, exist_ok=False)
    created_at = utc_now()

    request = {
        "schema_version": "1.0",
        "run_id": run_id,
        "request": args.request,
        "source": args.source,
        "requester": args.requester,
        "created_at": created_at,
    }
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "run_id": run_id,
        "status": "planned",
        "created_at": created_at,
        "updated_at": created_at,
        "tasks": {},
        "events": [],
    }
    append_event(manifest, event="run.created", actor=args.actor, message="Analysis run created")
    atomic_write_json(target / "request.json", request)
    atomic_write_json(target / "manifest.json", manifest)
    return {"run_id": run_id, "run_dir": str(target), "status": "planned"}


def get_task(manifest: dict[str, Any], task_id: str) -> dict[str, Any]:
    try:
        return manifest["tasks"][task_id]
    except KeyError as error:
        raise RunManagerError(f"Unknown task_id: {task_id}") from error


def create_attempt(args: argparse.Namespace) -> dict[str, Any]:
    task_id = validate_identifier(args.task_id, "task_id")
    agent = validate_identifier(args.agent, "agent")
    target_run = run_dir(args.run_id)

    with locked_manifest(target_run) as manifest:
        if manifest["status"] in {"completed", "failed"}:
            raise RunManagerError(
                f"Cannot create an attempt for terminal run status {manifest['status']}"
            )
        task = manifest["tasks"].get(task_id)
        if task is None:
            task = {"task_id": task_id, "agent": agent, "status": "planned", "attempts": []}
            manifest["tasks"][task_id] = task
        elif task["agent"] != agent:
            raise RunManagerError(
                f"Task {task_id} is assigned to {task['agent']}, not {agent}"
            )

        attempt_id = f"{len(task['attempts']) + 1:03d}"
        if args.parent_attempt:
            parent_attempt = validate_identifier(args.parent_attempt, "parent_attempt")
            if not any(item["attempt_id"] == parent_attempt for item in task["attempts"]):
                raise RunManagerError(
                    f"Unknown parent attempt {parent_attempt} for task {task_id}"
                )
        else:
            parent_attempt = None

        attempt_dir = target_run / "tasks" / task_id / "attempts" / attempt_id
        attempt_dir.mkdir(parents=True, exist_ok=False)
        for directory in ATTEMPT_DIRECTORIES:
            (attempt_dir / directory).mkdir()

        created_at = utc_now()
        attempt = {
            "attempt_id": attempt_id,
            "task_id": task_id,
            "agent": agent,
            "status": "planned",
            "parent_attempt": parent_attempt,
            "reason": args.reason,
            "created_at": created_at,
            "updated_at": created_at,
            "artifacts": {},
        }
        task["attempts"].append(attempt)
        task["status"] = "planned"
        atomic_write_json(attempt_dir / "attempt.json", attempt)
        append_event(
            manifest,
            event="attempt.created",
            actor=args.actor,
            message=args.reason,
            task_id=task_id,
            attempt_id=attempt_id,
        )

    return {
        "run_id": args.run_id,
        "task_id": task_id,
        "attempt_id": attempt_id,
        "attempt_dir": str(attempt_dir),
        "status": "planned",
    }


def transition_state(current: str, target: str, transitions: dict[str, set[str]], label: str) -> None:
    if target not in transitions.get(current, set()):
        raise RunManagerError(f"Invalid {label} transition: {current} -> {target}")


def set_run_status(args: argparse.Namespace) -> dict[str, Any]:
    target_run = run_dir(args.run_id)
    with locked_manifest(target_run) as manifest:
        current = manifest["status"]
        transition_state(current, args.status, RUN_TRANSITIONS, "run")
        if args.status == "completed":
            incomplete_tasks = sorted(
                task_id
                for task_id, task in manifest["tasks"].items()
                if task["status"] != "completed"
            )
            if not manifest["tasks"]:
                raise RunManagerError("Cannot complete a run without any tasks")
            if incomplete_tasks:
                raise RunManagerError(
                    "Cannot complete a run with incomplete tasks: "
                    + ", ".join(incomplete_tasks)
                )
        manifest["status"] = args.status
        append_event(
            manifest,
            event="run.status_changed",
            actor=args.actor,
            message=args.message or f"Run moved from {current} to {args.status}",
        )
    return {"run_id": args.run_id, "status": args.status}


def find_attempt(task: dict[str, Any], attempt_id: str) -> dict[str, Any]:
    for attempt in task["attempts"]:
        if attempt["attempt_id"] == attempt_id:
            return attempt
    raise RunManagerError(f"Unknown attempt_id: {attempt_id}")


def set_attempt_status(args: argparse.Namespace) -> dict[str, Any]:
    task_id = validate_identifier(args.task_id, "task_id")
    attempt_id = validate_identifier(args.attempt_id, "attempt_id")
    target_run = run_dir(args.run_id)
    with locked_manifest(target_run) as manifest:
        task = get_task(manifest, task_id)
        attempt = find_attempt(task, attempt_id)
        current = attempt["status"]
        transition_state(current, args.status, ATTEMPT_TRANSITIONS, "attempt")
        attempt["status"] = args.status
        attempt["updated_at"] = utc_now()
        task["status"] = args.status
        attempt_path = target_run / "tasks" / task_id / "attempts" / attempt_id / "attempt.json"
        atomic_write_json(attempt_path, attempt)
        append_event(
            manifest,
            event="attempt.status_changed",
            actor=args.actor,
            message=args.message or f"Attempt moved from {current} to {args.status}",
            task_id=task_id,
            attempt_id=attempt_id,
        )
    return {
        "run_id": args.run_id,
        "task_id": task_id,
        "attempt_id": attempt_id,
        "status": args.status,
    }


def register_artifact(args: argparse.Namespace) -> dict[str, Any]:
    task_id = validate_identifier(args.task_id, "task_id")
    attempt_id = validate_identifier(args.attempt_id, "attempt_id")
    artifact_name = validate_identifier(args.name, "artifact name")
    target_run = run_dir(args.run_id)
    attempt_dir = (target_run / "tasks" / task_id / "attempts" / attempt_id).resolve()
    artifact_path = (attempt_dir / args.path).resolve()
    try:
        relative_path = artifact_path.relative_to(attempt_dir)
    except ValueError as error:
        raise RunManagerError("Artifact path must stay inside its attempt workspace") from error
    if not artifact_path.is_file():
        raise RunManagerError(f"Artifact does not exist: {artifact_path}")

    with locked_manifest(target_run) as manifest:
        task = get_task(manifest, task_id)
        attempt = find_attempt(task, attempt_id)
        artifact = {
            "name": artifact_name,
            "kind": args.kind,
            "path": str(relative_path),
            "registered_at": utc_now(),
        }
        attempt["artifacts"][artifact_name] = artifact
        attempt["updated_at"] = utc_now()
        atomic_write_json(attempt_dir / "attempt.json", attempt)
        append_event(
            manifest,
            event="artifact.registered",
            actor=args.actor,
            message=f"Registered artifact {artifact_name}",
            task_id=task_id,
            attempt_id=attempt_id,
        )
    return artifact


def show_run(args: argparse.Namespace) -> dict[str, Any]:
    return load_json(run_dir(args.run_id) / "manifest.json")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage traceable analysis runs")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Create a new analysis run")
    init_parser.add_argument("--request", required=True)
    init_parser.add_argument("--source", choices=("cli", "feishu", "api", "test"), default="cli")
    init_parser.add_argument("--requester")
    init_parser.add_argument("--run-id")
    init_parser.add_argument("--actor", default="main")
    init_parser.set_defaults(handler=initialize_run)

    attempt_parser = subparsers.add_parser("create-attempt", help="Create a task attempt workspace")
    attempt_parser.add_argument("--run-id", required=True)
    attempt_parser.add_argument("--task-id", required=True)
    attempt_parser.add_argument("--agent", required=True)
    attempt_parser.add_argument("--reason", required=True)
    attempt_parser.add_argument("--parent-attempt")
    attempt_parser.add_argument("--actor", default="main")
    attempt_parser.set_defaults(handler=create_attempt)

    run_status_parser = subparsers.add_parser("set-run-status", help="Transition the run status")
    run_status_parser.add_argument("--run-id", required=True)
    run_status_parser.add_argument("--status", choices=tuple(RUN_TRANSITIONS), required=True)
    run_status_parser.add_argument("--message")
    run_status_parser.add_argument("--actor", default="main")
    run_status_parser.set_defaults(handler=set_run_status)

    attempt_status_parser = subparsers.add_parser(
        "set-attempt-status", help="Transition a task attempt status"
    )
    attempt_status_parser.add_argument("--run-id", required=True)
    attempt_status_parser.add_argument("--task-id", required=True)
    attempt_status_parser.add_argument("--attempt-id", required=True)
    attempt_status_parser.add_argument("--status", choices=tuple(ATTEMPT_TRANSITIONS), required=True)
    attempt_status_parser.add_argument("--message")
    attempt_status_parser.add_argument("--actor", default="main")
    attempt_status_parser.set_defaults(handler=set_attempt_status)

    artifact_parser = subparsers.add_parser("register-artifact", help="Register an attempt artifact")
    artifact_parser.add_argument("--run-id", required=True)
    artifact_parser.add_argument("--task-id", required=True)
    artifact_parser.add_argument("--attempt-id", required=True)
    artifact_parser.add_argument("--name", required=True)
    artifact_parser.add_argument("--kind", required=True)
    artifact_parser.add_argument("--path", required=True)
    artifact_parser.add_argument("--actor", default="main")
    artifact_parser.set_defaults(handler=register_artifact)

    show_parser = subparsers.add_parser("show", help="Print a run manifest")
    show_parser.add_argument("--run-id", required=True)
    show_parser.set_defaults(handler=show_run)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        result = args.handler(args)
    except (OSError, RunManagerError) as error:
        print(f"Run operation failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
