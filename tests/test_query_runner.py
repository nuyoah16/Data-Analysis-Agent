import csv
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
RUNNER = WORKSPACE / "skills" / "data-analyst" / "scripts" / "run_query.py"


@unittest.skipUnless(shutil.which("sqlite3"), "sqlite3 CLI is required")
class QueryRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "demo.sqlite"
        with sqlite3.connect(self.database) as connection:
            connection.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
            connection.executemany(
                "INSERT INTO users (name) VALUES (?)",
                [("Ada",), ("Grace",), ("Linus",)],
            )

    def tearDown(self):
        self.temp_dir.cleanup()

    def run_query(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(RUNNER),
                "--type",
                "sqlite",
                "--db",
                str(self.database),
                *arguments,
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_executes_read_only_query_with_row_cap(self):
        result = self.run_query("--max-rows", "2", "SELECT id, name FROM users ORDER BY id")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["id,name", "1,Ada", "2,Grace"])

    def test_rejects_write_without_changing_database(self):
        result = self.run_query("UPDATE users SET name = 'changed'")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Query rejected", result.stderr)
        with sqlite3.connect(self.database) as connection:
            names = [row[0] for row in connection.execute("SELECT name FROM users ORDER BY id")]
        self.assertEqual(names, ["Ada", "Grace", "Linus"])

    def test_writes_csv_output(self):
        output = Path(self.temp_dir.name) / "results" / "users.csv"
        result = self.run_query("--output", str(output), "SELECT id, name FROM users ORDER BY id")
        self.assertEqual(result.returncode, 0, result.stderr)
        with output.open(encoding="utf-8", newline="") as output_file:
            rows = list(csv.reader(output_file))
        self.assertEqual(rows[0], ["id", "name"])
        self.assertEqual(len(rows), 4)

    def test_loads_database_settings_from_env_file(self):
        env_file = Path(self.temp_dir.name) / ".env"
        env_file.write_text(
            f"DB_TYPE=sqlite\nDB_CONNECTION={self.database}\nQUERY_MAX_ROWS=1\n",
            encoding="utf-8",
        )
        environment = os.environ.copy()
        for key in ("DB_TYPE", "DB_CONNECTION", "QUERY_MAX_ROWS"):
            environment.pop(key, None)
        environment["DATA_ANALYST_ENV_FILE"] = str(env_file)

        result = subprocess.run(
            [sys.executable, str(RUNNER), "SELECT id, name FROM users ORDER BY id"],
            check=False,
            capture_output=True,
            text=True,
            env=environment,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["id,name", "1,Ada"])

    def test_rejects_invalid_numeric_env_setting_without_traceback(self):
        env_file = Path(self.temp_dir.name) / ".env"
        env_file.write_text("QUERY_MAX_ROWS=not-a-number\n", encoding="utf-8")
        environment = os.environ.copy()
        environment["DATA_ANALYST_ENV_FILE"] = str(env_file)

        result = subprocess.run(
            [sys.executable, str(RUNNER), "--db", str(self.database), "SELECT 1"],
            check=False,
            capture_output=True,
            text=True,
            env=environment,
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("Invalid numeric environment setting", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
