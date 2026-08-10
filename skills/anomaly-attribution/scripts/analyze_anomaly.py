#!/usr/bin/env python3
"""Decompose an additive metric movement into dimensional contributions."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from math import isfinite
from pathlib import Path
import sys
from typing import Any


class AnomalyAnalysisError(ValueError):
    """Raised when anomaly inputs cannot support a contribution analysis."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Decompose an additive metric change by dimension"
    )
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--period-column", required=True)
    parser.add_argument("--baseline-value", required=True)
    parser.add_argument("--current-value", required=True)
    parser.add_argument("--metric-column", required=True)
    parser.add_argument("--metric-name")
    parser.add_argument("--dimension-column", action="append", required=True)
    parser.add_argument("--top-n", type=int, default=10)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--task-id", default="anomaly-attribution")
    parser.add_argument("--attempt-id", required=True)
    return parser.parse_args()


def read_contributions(
    args: argparse.Namespace,
) -> tuple[dict[tuple[str, ...], dict[str, float]], dict[str, int]]:
    if args.baseline_value == args.current_value:
        raise AnomalyAnalysisError(
            "Baseline and current values must identify different periods"
        )
    if args.top_n < 1:
        raise AnomalyAnalysisError("top-n must be at least 1")
    if len(set(args.dimension_column)) != len(args.dimension_column):
        raise AnomalyAnalysisError("Dimension columns must be unique")

    contributions: dict[tuple[str, ...], dict[str, float]] = {}
    counters = {"total_rows": 0, "used_rows": 0, "excluded_other_period": 0}
    required = {args.period_column, args.metric_column, *args.dimension_column}

    with args.input.open(encoding="utf-8", newline="") as input_file:
        reader = csv.DictReader(input_file)
        if reader.fieldnames is None:
            raise AnomalyAnalysisError("Input CSV has no header")
        missing_columns = sorted(required - set(reader.fieldnames))
        if missing_columns:
            raise AnomalyAnalysisError(
                "Input CSV is missing required columns: " + ", ".join(missing_columns)
            )

        for row_number, row in enumerate(reader, start=2):
            counters["total_rows"] += 1
            period = row[args.period_column]
            if period not in {args.baseline_value, args.current_value}:
                counters["excluded_other_period"] += 1
                continue
            raw_metric = row[args.metric_column]
            if raw_metric is None or not raw_metric.strip():
                raise AnomalyAnalysisError(f"Metric is missing at CSV row {row_number}")
            try:
                metric = float(raw_metric)
            except ValueError as error:
                raise AnomalyAnalysisError(
                    f"Metric is not numeric at CSV row {row_number}: {raw_metric!r}"
                ) from error
            if not isfinite(metric):
                raise AnomalyAnalysisError(
                    f"Metric is not finite at CSV row {row_number}: {raw_metric!r}"
                )
            key = tuple(
                (row[column] or "<missing>").strip() or "<missing>"
                for column in args.dimension_column
            )
            values = contributions.setdefault(key, {"baseline": 0.0, "current": 0.0})
            bucket = "baseline" if period == args.baseline_value else "current"
            values[bucket] += metric
            counters["used_rows"] += 1

    if not counters["used_rows"]:
        raise AnomalyAnalysisError("No rows matched the requested periods")
    return contributions, counters


def analyze(args: argparse.Namespace) -> dict[str, Any]:
    contributions, counters = read_contributions(args)
    baseline_total = sum(values["baseline"] for values in contributions.values())
    current_total = sum(values["current"] for values in contributions.values())
    total_delta = current_total - baseline_total

    rows = []
    for key, values in contributions.items():
        delta = values["current"] - values["baseline"]
        rows.append(
            {
                "dimensions": dict(zip(args.dimension_column, key)),
                "baseline": values["baseline"],
                "current": values["current"],
                "delta": delta,
                "contribution_share": delta / total_delta if total_delta else None,
            }
        )
    rows.sort(
        key=lambda item: (-abs(item["delta"]), tuple(item["dimensions"].values()))
    )
    top_contributions = rows[: args.top_n]

    metric_name = args.metric_name or args.metric_column
    direction = (
        "increased" if total_delta > 0 else "decreased" if total_delta < 0 else "did not change"
    )
    leader = top_contributions[0]
    leader_name = ", ".join(
        f"{column}={value}" for column, value in leader["dimensions"].items()
    )

    limitations = [
        "Contribution decomposition describes where an additive metric changed; it does not establish causality."
    ]
    if total_delta == 0:
        limitations.append(
            "The total metric did not change, so contribution shares are undefined even though dimensions may have offsetting movements."
        )

    return {
        "schema_version": "1.0",
        "run_id": args.run_id,
        "task_id": args.task_id,
        "attempt_id": args.attempt_id,
        "method": "additive_dimensional_contribution",
        "generated_at": utc_now(),
        "results": {
            "metric": metric_name,
            "baseline": {"value": args.baseline_value, "total": baseline_total},
            "current": {"value": args.current_value, "total": current_total},
            "absolute_change": total_delta,
            "relative_change": total_delta / baseline_total if baseline_total else None,
            "dimension_columns": args.dimension_column,
            "top_contributions": top_contributions,
            "data_usage": counters,
        },
        "conclusions": [
            {
                "claim": f"{metric_name} {direction} by {abs(total_delta):.6g} between the selected periods.",
                "evidence": [
                    f"baseline_total={baseline_total:.6g}",
                    f"current_total={current_total:.6g}",
                    f"largest_absolute_contributor={leader_name}, delta={leader['delta']:.6g}",
                ],
            }
        ],
        "limitations": limitations,
    }


def main() -> int:
    args = parse_arguments()
    try:
        result = analyze(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, UnicodeError, AnomalyAnalysisError) as error:
        print(f"Anomaly analysis failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"output": str(args.output), "status": "completed"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
