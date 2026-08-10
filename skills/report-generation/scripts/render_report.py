#!/usr/bin/env python3
"""Render a structured Markdown report from registered run evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any


class ReportError(ValueError):
    """Raised when registered evidence cannot support a report."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ReportError(f"Cannot read JSON artifact {path}: {error}") from error
    if not isinstance(value, dict):
        raise ReportError(f"JSON artifact must contain an object: {path}")
    return value


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render an evidence-bound report")
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def resolve_artifact(attempt_dir: Path, relative: str) -> Path:
    path = (attempt_dir / relative).resolve()
    try:
        path.relative_to(attempt_dir.resolve())
    except ValueError as error:
        raise ReportError(f"Registered artifact escapes its attempt: {relative}") from error
    if not path.is_file():
        raise ReportError(f"Registered artifact is missing: {path}")
    return path


def latest_completed_attempt(task: dict[str, Any]) -> dict[str, Any] | None:
    for attempt in reversed(task.get("attempts", [])):
        if attempt.get("status") == "completed":
            return attempt
    return None


def format_value(value: Any) -> str:
    if value is None:
        return "not available"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, (str, int)):
        return str(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def flatten(prefix: str, value: Any) -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        rows = []
        for key, child in value.items():
            child_prefix = f"{prefix}.{key}" if prefix else key
            rows.extend(flatten(child_prefix, child))
        return rows
    if isinstance(value, list):
        return [(prefix, value)]
    return [(prefix, value)]


def render(args: argparse.Namespace) -> str:
    run_dir = args.run_dir.expanduser().resolve()
    output = args.output.expanduser().resolve()
    try:
        output.relative_to(run_dir)
    except ValueError as error:
        raise ReportError("Report output must stay inside the run directory") from error

    request = load_object(run_dir / "request.json")
    manifest = load_object(run_dir / "manifest.json")
    plan_path = run_dir / "plan.json"
    plan = load_object(plan_path) if plan_path.is_file() else {}

    evidence = []
    qualities = []
    analyses = []
    for task_id, task in manifest.get("tasks", {}).items():
        attempt = latest_completed_attempt(task)
        if attempt is None:
            continue
        attempt_id = attempt["attempt_id"]
        attempt_dir = run_dir / "tasks" / task_id / "attempts" / attempt_id
        for name, artifact in attempt.get("artifacts", {}).items():
            if artifact.get("kind") in {"review", "report"}:
                continue
            path = resolve_artifact(attempt_dir, artifact["path"])
            expected_hash = artifact.get("sha256")
            if not expected_hash:
                raise ReportError(f"Registered artifact has no checksum: {name}")
            if sha256_file(path) != expected_hash:
                raise ReportError(f"Registered artifact checksum mismatch: {name}")
            item = {
                "task_id": task_id,
                "attempt_id": attempt_id,
                "name": name,
                "kind": artifact.get("kind", "unknown"),
                "path": str(path.relative_to(run_dir)),
                "sha256": artifact.get("sha256", "unavailable"),
            }
            evidence.append(item)
            if item["kind"] == "quality":
                qualities.append(load_object(path))
            elif item["kind"] == "analysis":
                analyses.append(load_object(path))

    if not analyses:
        raise ReportError("No registered analysis artifact is available")
    if not qualities:
        raise ReportError("No registered data quality artifact is available")
    if any(quality.get("status") == "fail" for quality in qualities):
        raise ReportError("A registered data quality artifact has fail status")

    conclusions = []
    limitations = []
    for analysis in analyses:
        conclusions.extend(analysis.get("conclusions", []))
        limitations.extend(analysis.get("limitations", []))

    lines = [
        "# Analysis Report",
        "",
        "## Executive Summary",
        "",
    ]
    for conclusion in conclusions:
        if isinstance(conclusion, dict) and conclusion.get("claim"):
            lines.append(f"- {conclusion['claim']}")
    lines.extend(
        [
            "",
            "## Request and Scope",
            "",
            f"- Request: {request.get('request', 'not available')}",
            f"- Objective: {plan.get('objective', 'not available')}",
            f"- Metrics: {format_value(plan.get('metrics', []))}",
            f"- Dimensions: {format_value(plan.get('dimensions', []))}",
            f"- Assumptions: {format_value(plan.get('assumptions', []))}",
            "",
            "## Data Quality",
            "",
        ]
    )
    if not qualities:
        lines.append("- No quality artifact was registered; treat conclusions as provisional.")
    for quality in qualities:
        lines.append(f"- Overall status: {quality.get('status', 'unknown')}")
        for check in quality.get("checks", []):
            lines.append(
                f"- {check.get('name', 'check')}: {check.get('status', 'unknown')} - {check.get('evidence', '')}"
            )

    lines.extend(["", "## Methods and Results", ""])
    for analysis in analyses:
        lines.append(f"### {analysis.get('method', 'Analysis')}")
        lines.append("")
        results = analysis.get("results", {})
        for key, value in flatten("", results):
            if key == "top_contributions":
                continue
            lines.append(f"- {key}: {format_value(value)}")
        top_contributions = (
            results.get("top_contributions") if isinstance(results, dict) else None
        )
        if isinstance(top_contributions, list) and top_contributions:
            dimension_order = results.get("dimension_columns", [])
            lines.extend(
                [
                    "",
                    "#### Top Contributions",
                    "",
                    "| Dimensions | Baseline | Current | Delta | Contribution |",
                    "| --- | ---: | ---: | ---: | ---: |",
                ]
            )
            for item in top_contributions:
                item_dimensions = item.get("dimensions", {})
                ordered_keys = [
                    key for key in dimension_order if key in item_dimensions
                ] + [key for key in item_dimensions if key not in dimension_order]
                dimensions = ", ".join(
                    f"{key}={item_dimensions[key]}" for key in ordered_keys
                )
                share = item.get("contribution_share")
                share_text = "not available" if share is None else f"{share:.2%}"
                lines.append(
                    f"| {dimensions} | {format_value(item.get('baseline'))} | "
                    f"{format_value(item.get('current'))} | {format_value(item.get('delta'))} | "
                    f"{share_text} |"
                )
        lines.append("")

    lines.extend(["## Evidence", ""])
    for conclusion in conclusions:
        if not isinstance(conclusion, dict):
            continue
        lines.append(f"- Claim: {conclusion.get('claim', 'not available')}")
        for item in conclusion.get("evidence", []):
            lines.append(f"- Evidence: {item}")

    lines.extend(["", "## Limitations", ""])
    unique_limitations = list(dict.fromkeys(str(item) for item in limitations))
    if not unique_limitations:
        lines.append("- No limitations were recorded in the registered analysis artifacts.")
    else:
        lines.extend(f"- {item}" for item in unique_limitations)

    lines.extend(
        [
            "",
            "## Traceability",
            "",
            "| Task | Attempt | Kind | Artifact | SHA-256 |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for item in evidence:
        lines.append(
            f"| {item['task_id']} | {item['attempt_id']} | {item['kind']} | `{item['path']}` | `{item['sha256']}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    args = parse_arguments()
    try:
        content = render(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
    except (OSError, UnicodeError, ReportError) as error:
        print(f"Report rendering failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"output": str(args.output), "status": "completed"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
