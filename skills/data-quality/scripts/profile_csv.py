#!/usr/bin/env python3
"""Create a deterministic quality profile for a CSV artifact."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys
from typing import Any


class DataQualityError(ValueError):
    """Raised when a CSV cannot be profiled."""


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Profile CSV data quality")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--required-column", action="append", default=[])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--attempt-id", required=True)
    return parser.parse_args()


def profile(args: argparse.Namespace) -> dict[str, Any]:
    with args.input.open(encoding="utf-8", newline="") as input_file:
        reader = csv.DictReader(input_file)
        if reader.fieldnames is None:
            raise DataQualityError("Input CSV has no header")
        columns = list(reader.fieldnames)
        rows = list(reader)

    missing_required = sorted(set(args.required_column) - set(columns))
    null_counts = {
        column: sum(
            row[column] is None or not row[column].strip()
            for row in rows
        )
        for column in columns
    }
    row_signatures = [tuple(row[column] for column in columns) for row in rows]
    duplicate_rows = sum(count - 1 for count in Counter(row_signatures).values() if count > 1)

    checks = [
        {
            "name": "non_empty_dataset",
            "status": "pass" if rows else "fail",
            "evidence": f"row_count={len(rows)}",
        },
        {
            "name": "required_columns",
            "status": "pass" if not missing_required else "fail",
            "evidence": (
                "all required columns present"
                if not missing_required
                else "missing=" + ",".join(missing_required)
            ),
        },
        {
            "name": "missing_values",
            "status": "warn" if any(null_counts.values()) else "pass",
            "evidence": json.dumps(null_counts, ensure_ascii=False, sort_keys=True),
        },
        {
            "name": "duplicate_rows",
            "status": "warn" if duplicate_rows else "pass",
            "evidence": f"duplicate_rows={duplicate_rows}",
        },
    ]
    statuses = {check["status"] for check in checks}
    overall_status = "fail" if "fail" in statuses else "warn" if "warn" in statuses else "pass"
    return {
        "schema_version": "1.0",
        "run_id": args.run_id,
        "task_id": args.task_id,
        "attempt_id": args.attempt_id,
        "status": overall_status,
        "checks": checks,
    }


def main() -> int:
    args = parse_arguments()
    try:
        result = profile(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, UnicodeError, DataQualityError) as error:
        print(f"Data quality profiling failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"output": str(args.output), "status": result["status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
