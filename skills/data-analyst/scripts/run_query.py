#!/usr/bin/env python3
"""Execute a guarded read-only query through a local database client."""

from __future__ import annotations

import argparse
import csv
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from sql_guard import SQLGuardError, prepare_readonly_sql


SUPPORTED_DATABASES = {"sqlite", "mysql", "postgres", "postgresql"}
WORKSPACE = Path(__file__).resolve().parents[3]


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return

    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"Invalid environment entry at {path}:{line_number}")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or not key.replace("_", "").isalnum() or key[0].isdigit():
            raise ValueError(f"Invalid environment key at {path}:{line_number}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Guarded read-only SQL query runner")
    parser.add_argument("query", nargs="?", help="Inline SQL query")
    parser.add_argument("--file", "-f", type=Path, help="Read SQL from a file")
    parser.add_argument("--output", "-o", type=Path, help="Write results to CSV")
    parser.add_argument("--db", default=os.getenv("DB_CONNECTION"), help="Database path or client connection arguments")
    parser.add_argument("--type", default=os.getenv("DB_TYPE", "sqlite"), help="sqlite, mysql, or postgres")
    parser.add_argument("--max-rows", type=int, default=int(os.getenv("QUERY_MAX_ROWS", "1000")))
    parser.add_argument("--timeout", type=int, default=int(os.getenv("QUERY_TIMEOUT_SECONDS", "30")))
    return parser


def load_query(args: argparse.Namespace) -> str:
    if bool(args.query) == bool(args.file):
        raise ValueError("Provide exactly one inline query or --file")
    if args.file:
        return args.file.read_text(encoding="utf-8")
    return args.query


def build_command(db_type: str, connection: str, query: str) -> tuple[list[str], str]:
    if db_type == "sqlite":
        return ["sqlite3", "-readonly", "-header", "-csv", connection, query], "csv"
    if db_type == "mysql":
        return ["mysql", *shlex.split(connection), "--batch", "--raw", "--execute", query], "tsv"
    return ["psql", connection, "-X", "-v", "ON_ERROR_STOP=1", "--csv", "-c", query], "csv"


def write_output(path: Path, text: str, output_format: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if output_format == "csv":
        path.write_text(text, encoding="utf-8")
        return

    rows = csv.reader(text.splitlines(), delimiter="\t")
    with path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.writer(output_file)
        writer.writerows(rows)


def main() -> int:
    env_file = Path(os.getenv("DATA_ANALYST_ENV_FILE", WORKSPACE / ".env"))
    try:
        load_env_file(env_file)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"Unable to load environment file: {error}", file=sys.stderr)
        return 2

    try:
        parser = build_parser()
    except ValueError as error:
        print(f"Invalid numeric environment setting: {error}", file=sys.stderr)
        return 2
    args = parser.parse_args()
    db_type = args.type.lower()

    if db_type not in SUPPORTED_DATABASES:
        parser.error(f"Unsupported database type: {db_type}")
    if not args.db:
        parser.error("No database configured; set DB_CONNECTION or use --db")
    if args.timeout <= 0:
        parser.error("--timeout must be a positive integer")

    try:
        query = prepare_readonly_sql(load_query(args), max_rows=args.max_rows)
    except (OSError, UnicodeError, ValueError, SQLGuardError) as error:
        print(f"Query rejected: {error}", file=sys.stderr)
        return 2

    command, output_format = build_command(db_type, args.db, query)
    if not shutil.which(command[0]):
        print(f"Database client is not installed: {command[0]}", file=sys.stderr)
        return 3

    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=args.timeout,
        )
    except subprocess.TimeoutExpired:
        print(f"Query timed out after {args.timeout} seconds", file=sys.stderr)
        return 4

    if result.returncode != 0:
        print(result.stderr.strip() or "Database client returned an error", file=sys.stderr)
        return result.returncode

    if args.output:
        write_output(args.output, result.stdout, output_format)
        print(f"Results saved to: {args.output}")
    else:
        print(result.stdout, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
