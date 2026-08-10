import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
PROFILER = WORKSPACE / "skills" / "data-quality" / "scripts" / "profile_csv.py"


class DataQualityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.input = Path(self.temp_dir.name) / "input.csv"
        self.output = Path(self.temp_dir.name) / "quality.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_rows(self, rows):
        with self.input.open("w", encoding="utf-8", newline="") as output_file:
            writer = csv.writer(output_file)
            writer.writerow(["id", "metric"])
            writer.writerows(rows)

    def command(self, *extra_arguments):
        return subprocess.run(
            [
                sys.executable,
                str(PROFILER),
                "--input",
                str(self.input),
                "--output",
                str(self.output),
                "--run-id",
                "test-run",
                "--task-id",
                "quality",
                "--attempt-id",
                "001",
                *extra_arguments,
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_clean_csv_passes(self):
        self.write_rows([(1, 10), (2, 20)])
        result = self.command("--required-column", "metric")

        self.assertEqual(result.returncode, 0, result.stderr)
        quality = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(quality["status"], "pass")

    def test_null_and_duplicate_rows_warn(self):
        self.write_rows([(1, ""), (1, "")])
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        quality = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(quality["status"], "warn")

    def test_missing_required_column_fails(self):
        self.write_rows([(1, 10)])
        result = self.command("--required-column", "group")

        self.assertEqual(result.returncode, 0, result.stderr)
        quality = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(quality["status"], "fail")

    def test_empty_csv_fails_quality_check(self):
        self.write_rows([])
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        quality = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(quality["status"], "fail")


if __name__ == "__main__":
    unittest.main()
