#!/usr/bin/env python3
"""Compute a reproducible two-group experiment summary from row-level CSV data."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from math import erfc, isfinite, sqrt
from pathlib import Path
import statistics
import sys
from typing import Any


Z_95 = 1.959963984540054


class ExperimentAnalysisError(ValueError):
    """Raised when experiment inputs cannot support the requested analysis."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyze a two-group experiment metric")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--group-column", required=True)
    parser.add_argument("--metric-column", required=True)
    parser.add_argument("--control-value", required=True)
    parser.add_argument("--treatment-value", required=True)
    parser.add_argument("--metric-name")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--task-id", default="experiment-analysis")
    parser.add_argument("--attempt-id", required=True)
    parser.add_argument("--randomized", action="store_true")
    return parser.parse_args()


def load_groups(args: argparse.Namespace) -> tuple[dict[str, list[float]], dict[str, int]]:
    groups = {args.control_value: [], args.treatment_value: []}
    counters = {"total_rows": 0, "excluded_other_group": 0, "excluded_missing_metric": 0}

    with args.input.open(encoding="utf-8", newline="") as input_file:
        reader = csv.DictReader(input_file)
        if reader.fieldnames is None:
            raise ExperimentAnalysisError("Input CSV has no header")
        missing_columns = sorted(
            {args.group_column, args.metric_column} - set(reader.fieldnames)
        )
        if missing_columns:
            raise ExperimentAnalysisError(
                "Input CSV is missing required columns: " + ", ".join(missing_columns)
            )

        for row_number, row in enumerate(reader, start=2):
            counters["total_rows"] += 1
            group = row[args.group_column]
            if group not in groups:
                counters["excluded_other_group"] += 1
                continue
            raw_metric = row[args.metric_column]
            if raw_metric is None or not raw_metric.strip():
                counters["excluded_missing_metric"] += 1
                continue
            try:
                value = float(raw_metric)
            except ValueError as error:
                raise ExperimentAnalysisError(
                    f"Metric is not numeric at CSV row {row_number}: {raw_metric!r}"
                ) from error
            if not isfinite(value):
                raise ExperimentAnalysisError(
                    f"Metric is not finite at CSV row {row_number}: {raw_metric!r}"
                )
            groups[group].append(value)

    for group, values in groups.items():
        if len(values) < 2:
            raise ExperimentAnalysisError(
                f"Group {group!r} needs at least two valid observations"
            )
    counters["used_rows"] = sum(len(values) for values in groups.values())
    return groups, counters


def summarize(values: list[float]) -> dict[str, float | int]:
    return {
        "n": len(values),
        "mean": statistics.fmean(values),
        "variance": statistics.variance(values),
        "sum": sum(values),
    }


def two_sided_normal_p_value(z_score: float) -> float:
    return erfc(abs(z_score) / sqrt(2.0))


def analyze(args: argparse.Namespace) -> dict[str, Any]:
    if args.control_value == args.treatment_value:
        raise ExperimentAnalysisError(
            "Control and treatment values must identify different groups"
        )
    groups, counters = load_groups(args)
    control = summarize(groups[args.control_value])
    treatment = summarize(groups[args.treatment_value])
    all_values = groups[args.control_value] + groups[args.treatment_value]
    binary_metric = set(all_values).issubset({0.0, 1.0})

    absolute_uplift = treatment["mean"] - control["mean"]
    relative_uplift = (
        absolute_uplift / control["mean"] if control["mean"] != 0 else None
    )
    standard_error = sqrt(
        treatment["variance"] / treatment["n"]
        + control["variance"] / control["n"]
    )
    confidence_interval = [
        absolute_uplift - Z_95 * standard_error,
        absolute_uplift + Z_95 * standard_error,
    ]

    if binary_metric:
        pooled_rate = (treatment["sum"] + control["sum"]) / (
            treatment["n"] + control["n"]
        )
        null_standard_error = sqrt(
            pooled_rate
            * (1 - pooled_rate)
            * (1 / treatment["n"] + 1 / control["n"])
        )
        method = "two_proportion_z_test"
    else:
        null_standard_error = standard_error
        method = "normal_approximation_difference_in_means"

    if null_standard_error == 0:
        p_value = 1.0 if absolute_uplift == 0 else 0.0
    else:
        p_value = two_sided_normal_p_value(absolute_uplift / null_standard_error)

    metric_name = args.metric_name or args.metric_column
    significant = p_value < 0.05
    direction = "higher" if absolute_uplift > 0 else "lower"
    if significant:
        claim = (
            f"Treatment {metric_name} is statistically significantly {direction} "
            "than control at the 0.05 level."
        )
    else:
        claim = (
            f"No statistically significant treatment-control difference was detected "
            f"for {metric_name} at the 0.05 level."
        )

    limitations: list[str] = []
    if not binary_metric:
        limitations.append(
            "Continuous-metric inference uses a normal approximation rather than an exact small-sample t-test."
        )
    if not args.randomized:
        limitations.append(
            "Groups were not declared randomized; the estimated difference is associational."
        )
    if min(control["n"], treatment["n"]) < 30:
        limitations.append(
            "At least one group has fewer than 30 observations; normal approximations may be unstable."
        )

    return {
        "schema_version": "1.0",
        "run_id": args.run_id,
        "task_id": args.task_id,
        "attempt_id": args.attempt_id,
        "method": method,
        "generated_at": utc_now(),
        "results": {
            "metric": metric_name,
            "metric_type": "binary" if binary_metric else "continuous",
            "control": {"value": args.control_value, **control},
            "treatment": {"value": args.treatment_value, **treatment},
            "effect": {
                "absolute_uplift": absolute_uplift,
                "relative_uplift": relative_uplift,
                "confidence_interval_95": confidence_interval,
                "p_value_two_sided": p_value,
                "significant_at_0_05": significant,
            },
            "data_usage": counters,
        },
        "conclusions": [
            {
                "claim": claim,
                "evidence": [
                    f"control_mean={control['mean']:.6g}",
                    f"treatment_mean={treatment['mean']:.6g}",
                    f"absolute_uplift={absolute_uplift:.6g}",
                    f"p_value={p_value:.6g}",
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
    except (OSError, UnicodeError, ExperimentAnalysisError) as error:
        print(f"Experiment analysis failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"output": str(args.output), "status": "completed"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
