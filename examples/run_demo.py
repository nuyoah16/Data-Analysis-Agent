#!/usr/bin/env python3
"""Run reproducible experiment or anomaly workflows through all artifact stages."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUN_MANAGER = PROJECT_ROOT / "data-analysis" / "scripts" / "run_manager.py"
ROUTER = PROJECT_ROOT / "data-analysis" / "scripts" / "route_plan.py"
REVIEW_GATE = PROJECT_ROOT / "data-analysis" / "scripts" / "review_gate.py"
QUERY_RUNNER = PROJECT_ROOT / "skills" / "data-analyst" / "scripts" / "run_query.py"
QUALITY_PROFILER = PROJECT_ROOT / "skills" / "data-quality" / "scripts" / "profile_csv.py"
EXPERIMENT_ANALYZER = (
    PROJECT_ROOT / "skills" / "experiment-analysis" / "scripts" / "analyze_experiment.py"
)
ANOMALY_ANALYZER = (
    PROJECT_ROOT / "skills" / "anomaly-attribution" / "scripts" / "analyze_anomaly.py"
)
REPORT_RENDERER = (
    PROJECT_ROOT / "skills" / "report-generation" / "scripts" / "render_report.py"
)


class DemoError(RuntimeError):
    """Raised when an end-to-end demo stage fails."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a deterministic analysis demo")
    parser.add_argument("--scenario", choices=("experiment", "anomaly"), required=True)
    parser.add_argument("--runs-dir", type=Path)
    parser.add_argument("--run-id")
    return parser.parse_args()


def run_command(
    arguments: list[str],
    *,
    environment: dict[str, str],
    capture_json: bool = False,
) -> dict[str, Any] | None:
    result = subprocess.run(
        arguments,
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )
    if result.returncode != 0:
        raise DemoError(
            f"Command failed ({' '.join(arguments)}): {result.stderr.strip()}"
        )
    if capture_json:
        try:
            value = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise DemoError(f"Command did not return JSON: {result.stdout}") from error
        if not isinstance(value, dict):
            raise DemoError("Command JSON output must be an object")
        return value
    return None


def emit_progress(progress_path: Path, stage: str, actor: str, message: str) -> None:
    event = {
        "timestamp": utc_now(),
        "stage": stage,
        "actor": actor,
        "message": message,
    }
    with progress_path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def setup_database(database: Path, scenario: str) -> None:
    with sqlite3.connect(database) as connection:
        if scenario == "experiment":
            connection.execute(
                "CREATE TABLE task_assignment_events ("
                "event_date TEXT, user_id INTEGER, experiment_group TEXT, "
                "task_completed_24h INTEGER, task_category TEXT)"
            )
            start_date = datetime.now(timezone.utc).date() - timedelta(days=14)
            categories = ("content_review", "quality_check", "catalog_enrichment")
            rows = []
            for group_offset, (group_name, completed_count) in enumerate(
                (("fixed_rule", 360), ("algorithm", 430))
            ):
                for index in range(2000):
                    rows.append(
                        (
                            (start_date + timedelta(days=index % 14)).isoformat(),
                            group_offset * 2000 + index + 1,
                            group_name,
                            int((index * 997) % 2000 < completed_count),
                            categories[index % len(categories)],
                        )
                    )
            connection.executemany(
                "INSERT INTO task_assignment_events VALUES (?, ?, ?, ?, ?)", rows
            )
        else:
            connection.execute(
                "CREATE TABLE content_revenue_daily ("
                "period TEXT, event_date TEXT, region TEXT, channel TEXT, revenue_yuan REAL)"
            )
            current_week_start = datetime.now(timezone.utc).date() - timedelta(days=7)
            daily_values = {
                "baseline": {
                    ("north", "organic"): 100000,
                    ("north", "paid"): 70000,
                    ("south", "organic"): 50000,
                    ("south", "paid"): 30000,
                },
                "current": {
                    ("north", "organic"): 80000,
                    ("north", "paid"): 68000,
                    ("south", "organic"): 48000,
                    ("south", "paid"): 29000,
                },
            }
            rows = []
            for period, offset in (("baseline", -7), ("current", 0)):
                for day_index in range(7):
                    event_date = current_week_start + timedelta(days=offset + day_index)
                    for (region, channel), revenue in daily_values[period].items():
                        rows.append(
                            (period, event_date.isoformat(), region, channel, revenue)
                        )
            connection.executemany(
                "INSERT INTO content_revenue_daily VALUES (?, ?, ?, ?, ?)", rows
            )


def scenario_definition(scenario: str) -> dict[str, Any]:
    if scenario == "experiment":
        return {
            "request": "请评估最近14个完整自然日的人机协同任务分发实验：算法调度组相较固定规则组是否提升用户24小时任务完成率，并给出显著性结论及后续放量建议。",
            "objective": "评估算法调度策略对24小时任务完成率的增量，支持是否扩大实验流量的决策。",
            "metrics": ["task_completion_rate_24h"],
            "dimensions": ["experiment_group", "event_date", "task_category"],
            "assumptions": [
                "用户在任务曝光前随机分组。",
                "每个用户在分析窗口内仅计入一次，完成结果按24小时口径回收。",
            ],
            "source_table": "task_assignment_events",
            "query": (
                "SELECT event_date, user_id, experiment_group, task_completed_24h, task_category "
                "FROM task_assignment_events ORDER BY event_date, user_id"
            ),
            "required_columns": [
                "event_date",
                "user_id",
                "experiment_group",
                "task_completed_24h",
                "task_category",
            ],
            "group_column": "experiment_group",
            "metric_column": "task_completed_24h",
            "control_value": "fixed_rule",
            "treatment_value": "algorithm",
            "metric_name": "task_completion_rate_24h",
        }
    return {
        "request": "请分析最近一周内容收入较上周下降的主要原因，按区域和渠道拆解下降贡献，并给出优先排查方向。",
        "objective": "定位对近一周内容收入下降贡献最大的区域和渠道组合。",
        "metrics": ["revenue_yuan"],
        "dimensions": ["region", "channel", "event_date"],
        "assumptions": ["收入可在所选区域和渠道维度上加和。"],
        "source_table": "content_revenue_daily",
        "query": (
            "SELECT period, event_date, region, channel, revenue_yuan "
            "FROM content_revenue_daily ORDER BY period, event_date, region, channel"
        ),
        "required_columns": ["period", "event_date", "region", "channel", "revenue_yuan"],
        "metric_column": "revenue_yuan",
    }


def manager_command(environment: dict[str, str], *arguments: str) -> dict[str, Any]:
    value = run_command(
        [sys.executable, str(RUN_MANAGER), *arguments],
        environment=environment,
        capture_json=True,
    )
    assert value is not None
    return value


def register(
    environment: dict[str, str],
    run_id: str,
    task_id: str,
    attempt_id: str,
    name: str,
    kind: str,
    path: str,
    actor: str,
) -> None:
    manager_command(
        environment,
        "register-artifact",
        "--run-id",
        run_id,
        "--task-id",
        task_id,
        "--attempt-id",
        attempt_id,
        "--name",
        name,
        "--kind",
        kind,
        "--path",
        path,
        "--actor",
        actor,
    )


def set_attempt_status(
    environment: dict[str, str],
    run_id: str,
    task_id: str,
    attempt_id: str,
    status: str,
    actor: str,
) -> None:
    manager_command(
        environment,
        "set-attempt-status",
        "--run-id",
        run_id,
        "--task-id",
        task_id,
        "--attempt-id",
        attempt_id,
        "--status",
        status,
        "--actor",
        actor,
    )


def set_run_status(environment: dict[str, str], run_id: str, status: str) -> None:
    manager_command(
        environment,
        "set-run-status",
        "--run-id",
        run_id,
        "--status",
        status,
    )


def create_attempt(
    environment: dict[str, str], run_id: str, task_id: str, agent: str
) -> dict[str, Any]:
    return manager_command(
        environment,
        "create-attempt",
        "--run-id",
        run_id,
        "--task-id",
        task_id,
        "--agent",
        agent,
        "--reason",
        f"Execute {task_id} for analysis run {run_id}",
    )


def review_and_approve(
    *,
    environment: dict[str, str],
    run_dir: Path,
    run_id: str,
    task_id: str,
    attempt_id: str,
    required_kinds: list[str],
) -> None:
    attempt_dir = run_dir / "tasks" / task_id / "attempts" / attempt_id
    gate_path = attempt_dir / "review" / "gate.json"
    gate_arguments = [
        sys.executable,
        str(REVIEW_GATE),
        "--run-dir",
        str(run_dir),
        "--task-id",
        task_id,
        "--attempt-id",
        attempt_id,
        "--output",
        str(gate_path),
    ]
    for kind in required_kinds:
        gate_arguments.extend(["--require-kind", kind])
    run_command(gate_arguments, environment=environment)
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    register(
        environment,
        run_id,
        task_id,
        attempt_id,
        "review-gate",
        "review-gate",
        "review/gate.json",
        "main",
    )
    if gate["decision"] != "approve":
        messages = "; ".join(issue["message"] for issue in gate["issues"])
        raise DemoError(f"Deterministic review gate requested revision: {messages}")
    manager_command(
        environment,
        "review-attempt",
        "--run-id",
        run_id,
        "--task-id",
        task_id,
        "--attempt-id",
        attempt_id,
        "--decision",
        "approve",
    )


def write_query_manifest(path: Path, scenario: str, result_path: Path) -> None:
    with result_path.open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source)
        header = next(reader)
        row_count = sum(1 for _ in reader)
    path.write_text(
        json.dumps(
            {
                "scenario": scenario,
                "database_type": "sqlite",
                "source_tables": [scenario_definition(scenario)["source_table"]],
                "columns": header,
                "row_count": row_count,
                "read_only_guard": "passed",
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def execute_demo(args: argparse.Namespace) -> dict[str, Any]:
    started = time.monotonic()
    runs_dir = (
        args.runs_dir.expanduser().resolve()
        if args.runs_dir
        else (PROJECT_ROOT / "data-analysis" / "runs").resolve()
    )
    runs_dir.mkdir(parents=True, exist_ok=True)
    run_id = args.run_id or f"demo-{args.scenario}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    environment = os.environ.copy()
    environment["DATA_ANALYSIS_RUNS_DIR"] = str(runs_dir)
    definition = scenario_definition(args.scenario)

    initialized = manager_command(
        environment,
        "init",
        "--run-id",
        run_id,
        "--source",
        "test",
        "--request",
        definition["request"],
    )
    run_dir = Path(initialized["run_dir"])
    progress_path = run_dir / "progress.jsonl"
    emit_progress(progress_path, "started", "main", "Analysis run initialized")

    plan = {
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
                "description": "Retrieve the approved row-level analysis data",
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
    (run_dir / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    run_command(
        [
            sys.executable,
            str(ROUTER),
            "--input",
            str(run_dir / "plan.json"),
            "--output",
            str(run_dir / "route.json"),
        ],
        environment=environment,
    )
    emit_progress(progress_path, "planned", "planner", "Plan and execution waves created")

    query_attempt = create_attempt(environment, run_id, "query-data", "sql")
    set_run_status(environment, run_id, "running")
    set_attempt_status(
        environment, run_id, "query-data", query_attempt["attempt_id"], "running", "sql"
    )
    query_dir = Path(query_attempt["attempt_dir"])
    database = query_dir / "inputs" / "analytics.sqlite"
    setup_database(database, args.scenario)
    sql_path = query_dir / "sql" / "query.sql"
    sql_path.write_text(definition["query"] + "\n", encoding="utf-8")
    result_path = query_dir / "data" / "result.csv"
    run_command(
        [
            sys.executable,
            str(QUERY_RUNNER),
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
    manifest_path = query_dir / "data" / "query-manifest.json"
    write_query_manifest(manifest_path, args.scenario, result_path)
    register(
        environment,
        run_id,
        "query-data",
        query_attempt["attempt_id"],
        "query",
        "sql",
        "sql/query.sql",
        "sql",
    )
    register(
        environment,
        run_id,
        "query-data",
        query_attempt["attempt_id"],
        "query-result",
        "data",
        "data/result.csv",
        "sql",
    )
    register(
        environment,
        run_id,
        "query-data",
        query_attempt["attempt_id"],
        "query-manifest",
        "query-manifest",
        "data/query-manifest.json",
        "sql",
    )
    set_attempt_status(
        environment, run_id, "query-data", query_attempt["attempt_id"], "completed", "sql"
    )
    emit_progress(progress_path, "data_ready", "sql", "Guarded query completed")

    analysis_attempt = create_attempt(environment, run_id, "analyze-data", "analyst")
    set_attempt_status(
        environment,
        run_id,
        "analyze-data",
        analysis_attempt["attempt_id"],
        "running",
        "analyst",
    )
    analysis_dir = Path(analysis_attempt["attempt_dir"])
    analysis_input = analysis_dir / "inputs" / "query-result.csv"
    shutil.copy2(result_path, analysis_input)
    quality_path = analysis_dir / "analysis" / "quality.json"
    quality_arguments = [
        sys.executable,
        str(QUALITY_PROFILER),
        "--input",
        str(analysis_input),
        "--output",
        str(quality_path),
        "--run-id",
        run_id,
        "--task-id",
        "analyze-data",
        "--attempt-id",
        analysis_attempt["attempt_id"],
    ]
    for column in definition["required_columns"]:
        quality_arguments.extend(["--required-column", column])
    run_command(quality_arguments, environment=environment)
    analysis_path = analysis_dir / "analysis" / "analysis.json"
    if args.scenario == "experiment":
        analysis_arguments = [
            sys.executable,
            str(EXPERIMENT_ANALYZER),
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
            run_id,
            "--task-id",
            "analyze-data",
            "--attempt-id",
            analysis_attempt["attempt_id"],
            "--randomized",
        ]
    else:
        analysis_arguments = [
            sys.executable,
            str(ANOMALY_ANALYZER),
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
            run_id,
            "--task-id",
            "analyze-data",
            "--attempt-id",
            analysis_attempt["attempt_id"],
        ]
    run_command(analysis_arguments, environment=environment)
    register(
        environment,
        run_id,
        "analyze-data",
        analysis_attempt["attempt_id"],
        "source-data",
        "input",
        "inputs/query-result.csv",
        "analyst",
    )
    register(
        environment,
        run_id,
        "analyze-data",
        analysis_attempt["attempt_id"],
        "quality",
        "quality",
        "analysis/quality.json",
        "analyst",
    )
    register(
        environment,
        run_id,
        "analyze-data",
        analysis_attempt["attempt_id"],
        "analysis",
        "analysis",
        "analysis/analysis.json",
        "analyst",
    )
    emit_progress(progress_path, "analysis_ready", "analyst", "Quality and analysis artifacts created")
    set_attempt_status(
        environment,
        run_id,
        "analyze-data",
        analysis_attempt["attempt_id"],
        "review",
        "analyst",
    )
    set_run_status(environment, run_id, "review")
    review_and_approve(
        environment=environment,
        run_dir=run_dir,
        run_id=run_id,
        task_id="analyze-data",
        attempt_id=analysis_attempt["attempt_id"],
        required_kinds=["quality", "analysis"],
    )
    emit_progress(progress_path, "analysis_approved", "main", "Analysis passed review")

    report_attempt = create_attempt(environment, run_id, "write-report", "reporter")
    set_run_status(environment, run_id, "running")
    set_attempt_status(
        environment,
        run_id,
        "write-report",
        report_attempt["attempt_id"],
        "running",
        "reporter",
    )
    report_dir = Path(report_attempt["attempt_dir"])
    report_path = report_dir / "report" / "report.md"
    run_command(
        [
            sys.executable,
            str(REPORT_RENDERER),
            "--run-dir",
            str(run_dir),
            "--output",
            str(report_path),
        ],
        environment=environment,
    )
    register(
        environment,
        run_id,
        "write-report",
        report_attempt["attempt_id"],
        "report",
        "report",
        "report/report.md",
        "reporter",
    )
    emit_progress(progress_path, "report_ready", "reporter", "Structured report draft created")
    set_attempt_status(
        environment,
        run_id,
        "write-report",
        report_attempt["attempt_id"],
        "review",
        "reporter",
    )
    set_run_status(environment, run_id, "review")
    review_and_approve(
        environment=environment,
        run_dir=run_dir,
        run_id=run_id,
        task_id="write-report",
        attempt_id=report_attempt["attempt_id"],
        required_kinds=["report"],
    )
    final_dir = run_dir / "final"
    final_dir.mkdir()
    final_report = final_dir / "report.md"
    shutil.copy2(report_path, final_report)
    set_run_status(environment, run_id, "completed")

    metrics = {
        "schema_version": "1.0",
        "scenario": args.scenario,
        "status": "completed",
        "sql_attempts": 1,
        "review_retries": 0,
        "elapsed_seconds": round(time.monotonic() - started, 6),
        "token_usage": None,
        "completed_at": utc_now(),
    }
    (run_dir / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    emit_progress(progress_path, "completed", "main", "Final report approved")
    return {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "report": str(final_report),
        "scenario": args.scenario,
        "status": "completed",
    }


def main() -> int:
    args = parse_arguments()
    try:
        result = execute_demo(args)
    except (OSError, UnicodeError, DemoError, sqlite3.Error) as error:
        print(f"Demo failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
