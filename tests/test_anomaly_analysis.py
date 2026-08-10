import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
ANALYZER = (
    WORKSPACE
    / "skills"
    / "anomaly-attribution"
    / "scripts"
    / "analyze_anomaly.py"
)


class AnomalyAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.input = Path(self.temp_dir.name) / "metric.csv"
        self.output = Path(self.temp_dir.name) / "analysis.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_rows(self, rows):
        with self.input.open("w", encoding="utf-8", newline="") as output_file:
            writer = csv.writer(output_file)
            writer.writerow(["period", "region", "revenue"])
            writer.writerows(rows)

    def command(self, *extra_arguments):
        return subprocess.run(
            [
                sys.executable,
                str(ANALYZER),
                "--input",
                str(self.input),
                "--output",
                str(self.output),
                "--period-column",
                "period",
                "--baseline-value",
                "baseline",
                "--current-value",
                "current",
                "--metric-column",
                "revenue",
                "--dimension-column",
                "region",
                "--run-id",
                "test-run",
                "--attempt-id",
                "001",
                *extra_arguments,
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_attributes_additive_metric_decline(self):
        self.write_rows(
            [
                ("baseline", "north", 100),
                ("baseline", "south", 50),
                ("current", "north", 70),
                ("current", "south", 30),
            ]
        )
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        analysis = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(analysis["results"]["absolute_change"], -50)
        leader = analysis["results"]["top_contributions"][0]
        self.assertEqual(leader["dimensions"], {"region": "north"})
        self.assertEqual(leader["delta"], -30)
        self.assertAlmostEqual(leader["contribution_share"], 0.6)

    def test_preserves_offsetting_movements_when_total_is_flat(self):
        self.write_rows(
            [
                ("baseline", "north", 100),
                ("baseline", "south", 50),
                ("current", "north", 80),
                ("current", "south", 70),
            ]
        )
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        analysis = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(analysis["results"]["absolute_change"], 0)
        self.assertIsNone(
            analysis["results"]["top_contributions"][0]["contribution_share"]
        )
        self.assertTrue(any("undefined" in item for item in analysis["limitations"]))

    def test_rejects_identical_period_values(self):
        self.write_rows([("baseline", "north", 100)])
        result = self.command("--current-value", "baseline")

        self.assertEqual(result.returncode, 2)
        self.assertIn("must identify different periods", result.stderr)


if __name__ == "__main__":
    unittest.main()
