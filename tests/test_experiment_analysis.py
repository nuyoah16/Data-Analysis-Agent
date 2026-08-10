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
    / "experiment-analysis"
    / "scripts"
    / "analyze_experiment.py"
)


class ExperimentAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.input = Path(self.temp_dir.name) / "experiment.csv"
        self.output = Path(self.temp_dir.name) / "analysis.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_rows(self, rows):
        with self.input.open("w", encoding="utf-8", newline="") as output_file:
            writer = csv.writer(output_file)
            writer.writerow(["group", "metric"])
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
                "--group-column",
                "group",
                "--metric-column",
                "metric",
                "--control-value",
                "control",
                "--treatment-value",
                "treatment",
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

    def test_detects_significant_binary_uplift(self):
        self.write_rows(
            [("control", int(index < 4)) for index in range(40)]
            + [("treatment", int(index < 16)) for index in range(40)]
        )
        result = self.command("--randomized", "--metric-name", "conversion_rate")

        self.assertEqual(result.returncode, 0, result.stderr)
        analysis = json.loads(self.output.read_text(encoding="utf-8"))
        effect = analysis["results"]["effect"]
        self.assertEqual(analysis["method"], "two_proportion_z_test")
        self.assertAlmostEqual(effect["absolute_uplift"], 0.3)
        self.assertAlmostEqual(effect["relative_uplift"], 3.0)
        self.assertTrue(effect["significant_at_0_05"])
        self.assertEqual(analysis["limitations"], [])

    def test_marks_non_randomized_small_continuous_analysis_limitations(self):
        self.write_rows(
            [("control", value) for value in (1, 2, 3)]
            + [("treatment", value) for value in (2, 3, 4)]
        )
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        analysis = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(analysis["results"]["metric_type"], "continuous")
        self.assertEqual(len(analysis["limitations"]), 3)
        self.assertTrue(any("associational" in item for item in analysis["limitations"]))

    def test_rejects_identical_group_values(self):
        self.write_rows([("control", 0), ("control", 1)])
        result = self.command("--treatment-value", "control")

        self.assertEqual(result.returncode, 2)
        self.assertIn("must identify different groups", result.stderr)
        self.assertFalse(self.output.exists())

    def test_rejects_missing_columns(self):
        self.input.write_text("wrong,value\ncontrol,1\n", encoding="utf-8")
        result = self.command()

        self.assertEqual(result.returncode, 2)
        self.assertIn("missing required columns", result.stderr)


if __name__ == "__main__":
    unittest.main()
