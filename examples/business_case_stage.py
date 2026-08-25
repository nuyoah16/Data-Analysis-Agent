#!/usr/bin/env python3
"""Execute one role-owned stage of the bundled business analysis workflow."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time
from typing import Any

import run_demo


DEFAULT_REQUESTS = {
    "experiment": run_demo.scenario_definition("experiment")["request"],
    "anomaly": run_demo.scenario_definition("anomaly")["request"],
}


class BusinessCaseError(ValueError):
    """Raised when a business analysis stage is out of order or malformed."""


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one multi-agent business analysis stage")
    parser.add_argument(
        "stage", choices=("plan", "query", "analyze", "report")
    )
    parser.add_argument(
        "--scenario", choices=("experiment", "anomaly"), required=True
    )
    parser.add_argument("--runs-dir", type=Path, default=Path("/runs"))
    parser.add_argument("--run-id")
    parser.add_argument("--request")
    return parser.parse_args()


def make_run_id(scenario: str) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"analysis-{scenario}-{timestamp}-{os.urandom(2).hex()}"


def stage_environment(runs_dir: Path) -> tuple[dict[str, str], Path]:
    resolved = runs_dir.expanduser().resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment["DATA_ANALYSIS_RUNS_DIR"] = str(resolved)
    return environment, resolved


def read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise BusinessCaseError(f"Cannot read required artifact {path}: {error}") from error
    if not isinstance(value, dict):
        raise BusinessCaseError(f"Artifact must contain a JSON object: {path}")
    return value


def require_scenario(run_dir: Path, scenario: str) -> None:
    metadata = read_object(run_dir / "dataset.json")
    if metadata.get("scenario") != scenario:
        raise BusinessCaseError(
            f"Scenario mismatch: run uses {metadata.get('scenario')!r}, got {scenario!r}"
        )


def require_run_status(run_dir: Path, expected: set[str]) -> dict[str, Any]:
    manifest = read_object(run_dir / "manifest.json")
    if manifest.get("status") not in expected:
        raise BusinessCaseError(
            f"Run status must be one of {sorted(expected)}, got {manifest.get('status')!r}"
        )
    return manifest


def make_plan(run_id: str, scenario: str) -> dict[str, Any]:
    definition = run_demo.scenario_definition(scenario)
    return {
        "schema_version": "1.0",
        "run_id": run_id,
        "objective": definition["objective"],
        "metrics": definition["metrics"],
        "dimensions": definition["dimensions"],
        "assumptions": definition["assumptions"],
        "tasks": [
            {
                "task_id": "query-data",
                "agent": "sql",
                "description": "Retrieve approved row-level analysis data",
                "dependencies": [],
            },
            {
                "task_id": "analyze-data",
                "agent": "analyst",
                "description": "Validate data and execute the approved analysis",
                "dependencies": ["query-data"],
            },
            {
                "task_id": "write-report",
                "agent": "reporter",
                "description": "Render an evidence-bound report",
                "dependencies": ["analyze-data"],
            },
        ],
    }


def plan_stage(args: argparse.Namespace, environment: dict[str, str], runs_dir: Path) -> dict[str, Any]:
    run_id = args.run_id or make_run_id(args.scenario)
    request = args.request or DEFAULT_REQUESTS[args.scenario]
    initialized = run_demo.manager_command(
        environment,
        "init",
        "--run-id",
        run_id,
        "--source",
        "feishu",
        "--request",
        request,
    )
    run_dir = Path(initialized["run_dir"])
    progress_path = run_dir / "progress.jsonl"
    run_demo.emit_progress(progress_path, "started", "main", "Business analysis request initialized")

    plan = make_plan(run_id, args.scenario)
    (run_dir / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    route_path = run_dir / "route.json"
    run_demo.run_command(
        [
            sys.executable,
            str(run_demo.ROUTER),
            "--input",
            str(run_dir / "plan.json"),
            "--output",
            str(route_path),
            "--max-concurrent",
            "4",
        ],
        environment=environment,
    )
    metadata = {
        "schema_version": "1.0",
        "scenario": args.scenario,
        "data_classification": "synthetic_business_sample",
        "synthetic_data": True,
        "created_at": run_demo.utc_now(),
    }
    (run_dir / "dataset.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    run_demo.emit_progress(progress_path, "planned", "planner", "Plan and route created")
    return {
        "stage": "plan",
        "status": "completed",
        "scenario": args.scenario,
        "run_id": run_id,
        "run_dir": str(run_dir),
        "next_stage": "query",
        "task_count": len(plan["tasks"]),
        "route": read_object(route_path)["waves"],
    }


def query_stage(args: argparse.Namespace, environment: dict[str, str], runs_dir: Path) -> dict[str, Any]:
    if not args.run_id:
        raise BusinessCaseError("--run-id is required after the plan stage")
    run_dir = runs_dir / args.run_id
    require_scenario(run_dir, args.scenario)
    manifest = require_run_status(run_dir, {"planned"})
    if "query-data" in manifest.get("tasks", {}):
        raise BusinessCaseError("query stage already exists for this run")

    definition = run_demo.scenario_definition(args.scenario)
    attempt = run_demo.create_attempt(environment, args.run_id, "query-data", "sql")
    run_demo.set_run_status(environment, args.run_id, "running")
    run_demo.set_attempt_status(
        environment, args.run_id, "query-data", attempt["attempt_id"], "running", "sql"
    )
    attempt_dir = Path(attempt["attempt_dir"])
    database = attempt_dir / "inputs" / "analytics.sqlite"
    run_demo.setup_database(database, args.scenario)
    sql_path = attempt_dir / "sql" / "query.sql"
    sql_path.write_text(definition["query"] + "\n", encoding="utf-8")
    result_path = attempt_dir / "data" / "result.csv"
    run_demo.run_command(
        [
            sys.executable,
            str(run_demo.QUERY_RUNNER),
            "--type",
            "sqlite",
            "--db",
            str(database),
            "--output",
            str(result_path),
            "--max-rows",
            "5000",
            definition["query"],
        ],
        environment=environment,
    )
    query_manifest_path = attempt_dir / "data" / "query-manifest.json"
    run_demo.write_query_manifest(query_manifest_path, args.scenario, result_path)
    for name, kind, path in (
        ("query", "sql", "sql/query.sql"),
        ("query-result", "data", "data/result.csv"),
        ("query-manifest", "query-manifest", "data/query-manifest.json"),
    ):
        run_demo.register(
            environment,
            args.run_id,
            "query-data",
            attempt["attempt_id"],
            name,
            kind,
            path,
            "sql",
        )
    run_demo.set_attempt_status(
        environment,
        args.run_id,
        "query-data",
        attempt["attempt_id"],
        "completed",
        "sql",
    )
    run_demo.emit_progress(
        run_dir / "progress.jsonl", "data_ready", "sql", "Read-only source query completed"
    )
    query_manifest = read_object(query_manifest_path)
    return {
        "stage": "query",
        "status": "completed",
        "scenario": args.scenario,
        "run_id": args.run_id,
        "attempt_id": attempt["attempt_id"],
        "next_stage": "analyze",
        "database_type": "sqlite",
        "source_tables": query_manifest["source_tables"],
        "row_count": query_manifest["row_count"],
        "read_only_guard": query_manifest["read_only_guard"],
        "data_classification": "synthetic_business_sample",
    }


def analyze_stage(args: argparse.Namespace, environment: dict[str, str], runs_dir: Path) -> dict[str, Any]:
    if not args.run_id:
        raise BusinessCaseError("--run-id is required after the plan stage")
    run_dir = runs_dir / args.run_id
    require_scenario(run_dir, args.scenario)
    manifest = require_run_status(run_dir, {"running"})
    query_task = manifest.get("tasks", {}).get("query-data", {})
    if query_task.get("status") != "completed":
        raise BusinessCaseError("query-data must be completed before analysis")
    if "analyze-data" in manifest.get("tasks", {}):
        raise BusinessCaseError("analyze stage already exists for this run")

    definition = run_demo.scenario_definition(args.scenario)
    query_attempt = query_task["attempts"][-1]
    query_result = (
        run_dir
        / "tasks/query-data/attempts"
        / query_attempt["attempt_id"]
        / "data/result.csv"
    )
    attempt = run_demo.create_attempt(environment, args.run_id, "analyze-data", "analyst")
    run_demo.set_attempt_status(
        environment,
        args.run_id,
        "analyze-data",
        attempt["attempt_id"],
        "running",
        "analyst",
    )
    attempt_dir = Path(attempt["attempt_dir"])
    analysis_input = attempt_dir / "inputs" / "query-result.csv"
    shutil.copy2(query_result, analysis_input)
    quality_path = attempt_dir / "analysis" / "quality.json"
    quality_arguments = [
        sys.executable,
        str(run_demo.QUALITY_PROFILER),
        "--input",
        str(analysis_input),
        "--output",
        str(quality_path),
        "--run-id",
        args.run_id,
        "--task-id",
        "analyze-data",
        "--attempt-id",
        attempt["attempt_id"],
    ]
    for column in definition["required_columns"]:
        quality_arguments.extend(["--required-column", column])
    run_demo.run_command(quality_arguments, environment=environment)

    analysis_path = attempt_dir / "analysis" / "analysis.json"
    if args.scenario == "experiment":
        analysis_arguments = [
            sys.executable,
            str(run_demo.EXPERIMENT_ANALYZER),
            "--input",
            str(analysis_input),
            "--output",
            str(analysis_path),
            "--group-column",
            definition["group_column"],
            "--metric-column",
            definition["metric_column"],
            "--control-value",
            definition["control_value"],
            "--treatment-value",
            definition["treatment_value"],
            "--metric-name",
            definition["metric_name"],
            "--run-id",
            args.run_id,
            "--task-id",
            "analyze-data",
            "--attempt-id",
            attempt["attempt_id"],
            "--randomized",
        ]
    else:
        analysis_arguments = [
            sys.executable,
            str(run_demo.ANOMALY_ANALYZER),
            "--input",
            str(analysis_input),
            "--output",
            str(analysis_path),
            "--period-column",
            "period",
            "--baseline-value",
            "baseline",
            "--current-value",
            "current",
            "--metric-column",
            definition["metric_column"],
            "--dimension-column",
            "region",
            "--dimension-column",
            "channel",
            "--run-id",
            args.run_id,
            "--task-id",
            "analyze-data",
            "--attempt-id",
            attempt["attempt_id"],
        ]
    run_demo.run_command(analysis_arguments, environment=environment)
    for name, kind, path in (
        ("source-data", "input", "inputs/query-result.csv"),
        ("quality", "quality", "analysis/quality.json"),
        ("analysis", "analysis", "analysis/analysis.json"),
    ):
        run_demo.register(
            environment,
            args.run_id,
            "analyze-data",
            attempt["attempt_id"],
            name,
            kind,
            path,
            "analyst",
        )
    run_demo.emit_progress(
        run_dir / "progress.jsonl",
        "analysis_ready",
        "analyst",
        "Quality and analysis artifacts created",
    )
    run_demo.set_attempt_status(
        environment,
        args.run_id,
        "analyze-data",
        attempt["attempt_id"],
        "review",
        "analyst",
    )
    run_demo.set_run_status(environment, args.run_id, "review")
    run_demo.review_and_approve(
        environment=environment,
        run_dir=run_dir,
        run_id=args.run_id,
        task_id="analyze-data",
        attempt_id=attempt["attempt_id"],
        required_kinds=["quality", "analysis"],
    )
    run_demo.emit_progress(
        run_dir / "progress.jsonl", "analysis_approved", "main", "Analysis passed review gate"
    )
    quality = read_object(quality_path)
    analysis = read_object(analysis_path)
    return {
        "stage": "analyze",
        "status": "completed",
        "scenario": args.scenario,
        "run_id": args.run_id,
        "attempt_id": attempt["attempt_id"],
        "next_stage": "report",
        "quality_status": quality["status"],
        "method": analysis["method"],
        "results": analysis["results"],
        "conclusions": analysis["conclusions"],
        "limitations": analysis["limitations"],
    }


def report_stage(args: argparse.Namespace, environment: dict[str, str], runs_dir: Path) -> dict[str, Any]:
    if not args.run_id:
        raise BusinessCaseError("--run-id is required after the plan stage")
    run_dir = runs_dir / args.run_id
    require_scenario(run_dir, args.scenario)
    manifest = require_run_status(run_dir, {"review"})
    analysis_task = manifest.get("tasks", {}).get("analyze-data", {})
    if analysis_task.get("status") != "completed":
        raise BusinessCaseError("analyze-data must pass review before reporting")
    if "write-report" in manifest.get("tasks", {}):
        raise BusinessCaseError("report stage already exists for this run")

    attempt = run_demo.create_attempt(environment, args.run_id, "write-report", "reporter")
    run_demo.set_run_status(environment, args.run_id, "running")
    run_demo.set_attempt_status(
        environment,
        args.run_id,
        "write-report",
        attempt["attempt_id"],
        "running",
        "reporter",
    )
    attempt_dir = Path(attempt["attempt_dir"])
    report_path = attempt_dir / "report" / "report.md"
    run_demo.run_command(
        [
            sys.executable,
            str(run_demo.REPORT_RENDERER),
            "--run-dir",
            str(run_dir),
            "--output",
            str(report_path),
        ],
        environment=environment,
    )
    run_demo.register(
        environment,
        args.run_id,
        "write-report",
        attempt["attempt_id"],
        "report",
        "report",
        "report/report.md",
        "reporter",
    )
    run_demo.emit_progress(
        run_dir / "progress.jsonl", "report_ready", "reporter", "Structured report draft created"
    )
    run_demo.set_attempt_status(
        environment,
        args.run_id,
        "write-report",
        attempt["attempt_id"],
        "review",
        "reporter",
    )
    run_demo.set_run_status(environment, args.run_id, "review")
    run_demo.review_and_approve(
        environment=environment,
        run_dir=run_dir,
        run_id=args.run_id,
        task_id="write-report",
        attempt_id=attempt["attempt_id"],
        required_kinds=["report"],
    )
    final_dir = run_dir / "final"
    final_dir.mkdir(exist_ok=False)
    final_report = final_dir / "report.md"
    shutil.copy2(report_path, final_report)
    run_demo.set_run_status(environment, args.run_id, "completed")

    analysis_attempt = analysis_task["attempts"][-1]
    analysis_path = (
        run_dir
        / "tasks/analyze-data/attempts"
        / analysis_attempt["attempt_id"]
        / "analysis/analysis.json"
    )
    analysis = read_object(analysis_path)
    metrics = {
        "schema_version": "1.0",
        "scenario": args.scenario,
        "status": "completed",
        "sql_attempts": 1,
        "review_retries": 0,
        "token_usage": None,
        "completed_at": run_demo.utc_now(),
    }
    (run_dir / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    run_demo.emit_progress(
        run_dir / "progress.jsonl", "completed", "main", "Final report approved"
    )
    return {
        "stage": "report",
        "status": "completed",
        "scenario": args.scenario,
        "run_id": args.run_id,
        "attempt_id": attempt["attempt_id"],
        "report": str(final_report),
        "quality_status": "pass",
        "method": analysis["method"],
        "results": analysis["results"],
        "conclusions": analysis["conclusions"],
        "limitations": analysis["limitations"],
        "data_classification": "synthetic_business_sample",
    }


def execute(args: argparse.Namespace) -> dict[str, Any]:
    environment, runs_dir = stage_environment(args.runs_dir)
    handlers = {
        "plan": plan_stage,
        "query": query_stage,
        "analyze": analyze_stage,
        "report": report_stage,
    }
    started = time.monotonic()
    result = handlers[args.stage](args, environment, runs_dir)
    result["elapsed_seconds"] = round(time.monotonic() - started, 6)
    return result


def main() -> int:
    args = parse_arguments()
    try:
        result = execute(args)
    except (OSError, UnicodeError, BusinessCaseError, run_demo.DemoError, sqlite3.Error) as error:
        print(f"Business analysis stage failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
