#!/usr/bin/env python3
"""Convert an analysis task graph into bounded parallel execution waves."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


ALLOWED_AGENTS = {"main", "planner", "sql", "analyst", "reporter"}


class RoutingError(ValueError):
    """Raised when a plan cannot be routed safely."""


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Route an analysis plan")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-concurrent", type=int, default=4)
    return parser.parse_args()


def load_plan(path: Path) -> dict[str, Any]:
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RoutingError(f"Cannot read plan: {error}") from error
    if not isinstance(plan, dict) or not isinstance(plan.get("tasks"), list):
        raise RoutingError("Plan must be an object containing a tasks array")
    return plan


def route_plan(plan: dict[str, Any], max_concurrent: int) -> dict[str, Any]:
    if max_concurrent < 1:
        raise RoutingError("max-concurrent must be at least 1")
    if not isinstance(plan.get("run_id"), str) or not plan["run_id"]:
        raise RoutingError("Plan needs a non-empty run_id")
    tasks: dict[str, dict[str, Any]] = {}
    for task in plan["tasks"]:
        if not isinstance(task, dict):
            raise RoutingError("Every task must be an object")
        task_id = task.get("task_id")
        agent = task.get("agent")
        dependencies = task.get("dependencies")
        if not isinstance(task_id, str) or not task_id:
            raise RoutingError("Every task needs a non-empty task_id")
        if task_id in tasks:
            raise RoutingError(f"Duplicate task_id: {task_id}")
        if agent not in ALLOWED_AGENTS:
            raise RoutingError(f"Unsupported agent for {task_id}: {agent}")
        if not isinstance(dependencies, list) or not all(
            isinstance(item, str) for item in dependencies
        ):
            raise RoutingError(f"Task {task_id} dependencies must be strings")
        tasks[task_id] = task

    if not tasks:
        raise RoutingError("Plan contains no tasks")
    for task_id, task in tasks.items():
        unknown = sorted(set(task["dependencies"]) - set(tasks))
        if unknown:
            raise RoutingError(
                f"Task {task_id} has unknown dependencies: {', '.join(unknown)}"
            )
        if task_id in task["dependencies"]:
            raise RoutingError(f"Task {task_id} cannot depend on itself")

    remaining = set(tasks)
    completed: set[str] = set()
    waves = []
    wave_index = 0
    while remaining:
        ready = sorted(
            task_id
            for task_id in remaining
            if set(tasks[task_id]["dependencies"]).issubset(completed)
        )
        if not ready:
            raise RoutingError(
                "Task dependency graph contains a cycle involving: "
                + ", ".join(sorted(remaining))
            )
        for offset in range(0, len(ready), max_concurrent):
            batch = ready[offset : offset + max_concurrent]
            waves.append(
                {
                    "wave": wave_index,
                    "tasks": [
                        {
                            "task_id": task_id,
                            "agent": tasks[task_id]["agent"],
                            "action": (
                                "direct" if tasks[task_id]["agent"] == "main" else "spawn"
                            ),
                            "dependencies": tasks[task_id]["dependencies"],
                        }
                        for task_id in batch
                    ],
                }
            )
            wave_index += 1
        remaining.difference_update(ready)
        completed.update(ready)

    delegated_agents = sorted(
        {task["agent"] for task in tasks.values() if task["agent"] != "main"}
    )
    return {
        "schema_version": "1.0",
        "run_id": plan["run_id"],
        "mode": "delegated" if delegated_agents else "direct",
        "max_concurrent": max_concurrent,
        "delegated_agents": delegated_agents,
        "waves": waves,
    }


def main() -> int:
    args = parse_arguments()
    try:
        plan = load_plan(args.input)
        route = route_plan(plan, args.max_concurrent)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(route, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, UnicodeError, RoutingError) as error:
        print(f"Plan routing failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"output": str(args.output), "mode": route["mode"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
