#!/usr/bin/env python3
"""Run deterministic integrity and evidence checks before Main review."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any


class ReviewGateError(ValueError):
    """Raised when review inputs cannot be inspected safely."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ReviewGateError(f"Cannot read JSON artifact {path}: {error}") from error
    if not isinstance(value, dict):
        raise ReviewGateError(f"JSON artifact must contain an object: {path}")
    return value


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Review registered attempt artifacts")
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--attempt-id", required=True)
    parser.add_argument("--require-kind", action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def add_issue(
    issues: list[dict[str, str]], task_id: str, severity: str, message: str
) -> None:
    issues.append({"task_id": task_id, "severity": severity, "message": message})


def resolve_artifact(attempt_dir: Path, relative: str) -> Path:
    path = (attempt_dir / relative).resolve()
    try:
        path.relative_to(attempt_dir.resolve())
    except ValueError as error:
        raise ReviewGateError(f"Artifact escapes attempt workspace: {relative}") from error
    return path


def inspect_analysis(
    analysis: dict[str, Any], task_id: str, issues: list[dict[str, str]]
) -> None:
    conclusions = analysis.get("conclusions")
    if not isinstance(conclusions, list) or not conclusions:
        add_issue(issues, task_id, "error", "Analysis has no conclusions")
        return
    for index, conclusion in enumerate(conclusions):
        if not isinstance(conclusion, dict) or not conclusion.get("claim"):
            add_issue(issues, task_id, "error", f"Conclusion {index} has no claim")
            continue
        evidence = conclusion.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            add_issue(
                issues,
                task_id,
                "error",
                f"Conclusion {index} has no registered evidence references",
            )

    limitations = " ".join(str(item).lower() for item in analysis.get("limitations", []))
    claims = " ".join(
        str(item.get("claim", "")).lower()
        for item in conclusions
        if isinstance(item, dict)
    )
    associational = "associational" in limitations or "not establish causality" in limitations
    causal_claim = any(marker in claims for marker in (" caused ", " causal ", "导致"))
    if associational and causal_claim:
        add_issue(
            issues,
            task_id,
            "error",
            "Causal wording conflicts with the analysis limitations",
        )


def review(args: argparse.Namespace) -> dict[str, Any]:
    run_dir = args.run_dir.expanduser().resolve()
    attempt_dir = run_dir / "tasks" / args.task_id / "attempts" / args.attempt_id
    attempt = load_object(attempt_dir / "attempt.json")
    issues: list[dict[str, str]] = []
    if attempt.get("status") != "review":
        add_issue(issues, args.task_id, "error", "Attempt is not in review status")
    artifacts = attempt.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        add_issue(issues, args.task_id, "error", "Attempt has no registered artifacts")
        artifacts = {}

    artifacts_by_kind: dict[str, list[tuple[Path, dict[str, Any]]]] = {}
    for name, artifact in artifacts.items():
        if not isinstance(artifact, dict) or not isinstance(artifact.get("path"), str):
            add_issue(issues, args.task_id, "error", f"Artifact {name} has invalid metadata")
            continue
        try:
            path = resolve_artifact(attempt_dir, artifact["path"])
        except ReviewGateError as error:
            add_issue(issues, args.task_id, "error", str(error))
            continue
        if not path.is_file():
            add_issue(issues, args.task_id, "error", f"Artifact {name} is missing")
            continue
        expected_hash = artifact.get("sha256")
        if expected_hash and sha256_file(path) != expected_hash:
            add_issue(
                issues,
                args.task_id,
                "error",
                f"Artifact {name} checksum no longer matches its registration",
            )
        artifacts_by_kind.setdefault(str(artifact.get("kind")), []).append((path, artifact))

    for required_kind in args.require_kind:
        if required_kind not in artifacts_by_kind:
            add_issue(
                issues,
                args.task_id,
                "error",
                f"Required artifact kind is missing: {required_kind}",
            )

    for path, _ in artifacts_by_kind.get("quality", []):
        try:
            quality = load_object(path)
        except ReviewGateError as error:
            add_issue(issues, args.task_id, "error", str(error))
            continue
        if quality.get("status") == "fail":
            add_issue(issues, args.task_id, "error", "Data quality status is fail")
        elif quality.get("status") == "warn":
            add_issue(issues, args.task_id, "warning", "Data quality status is warn")

    for path, _ in artifacts_by_kind.get("analysis", []):
        try:
            inspect_analysis(load_object(path), args.task_id, issues)
        except ReviewGateError as error:
            add_issue(issues, args.task_id, "error", str(error))

    decision = (
        "revise" if any(issue["severity"] == "error" for issue in issues) else "approve"
    )
    return {
        "schema_version": "1.0",
        "run_id": attempt.get("run_id", run_dir.name),
        "task_id": args.task_id,
        "attempt_id": args.attempt_id,
        "decision": decision,
        "reviewer": "deterministic-review-gate",
        "issues": issues,
        "reviewed_at": utc_now(),
    }


def main() -> int:
    args = parse_arguments()
    try:
        result = review(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, UnicodeError, ReviewGateError) as error:
        print(f"Review gate failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"decision": result["decision"], "output": str(args.output)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
