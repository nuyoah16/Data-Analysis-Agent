import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
DEMO = WORKSPACE / "examples" / "run_demo.py"


@unittest.skipUnless(shutil.which("sqlite3"), "sqlite3 CLI is required")
class EndToEndDemoTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.runs_dir = Path(self.temp_dir.name) / "runs"

    def tearDown(self):
        self.temp_dir.cleanup()

    def run_scenario(self, scenario):
        run_id = f"e2e-{scenario}"
        result = subprocess.run(
            [
                sys.executable,
                str(DEMO),
                "--scenario",
                scenario,
                "--runs-dir",
                str(self.runs_dir),
                "--run-id",
                run_id,
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.runs_dir / run_id

    def assert_completed_run(self, run_dir):
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "completed")
        self.assertEqual(
            {task["status"] for task in manifest["tasks"].values()}, {"completed"}
        )
        self.assertTrue((run_dir / "final" / "report.md").is_file())
        metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
        self.assertEqual(metrics["status"], "completed")
        self.assertEqual(metrics["sql_attempts"], 1)
        progress = [
            json.loads(line)
            for line in (run_dir / "progress.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(progress[0]["stage"], "started")
        self.assertEqual(progress[-1]["stage"], "completed")
        self.assertEqual(
            {event["actor"] for event in progress},
            {"main", "planner", "sql", "analyst", "reporter"},
        )

    def test_experiment_increment_workflow(self):
        run_dir = self.run_scenario("experiment")
        self.assert_completed_run(run_dir)
        analysis = json.loads(
            (
                run_dir
                / "tasks"
                / "analyze-data"
                / "attempts"
                / "001"
                / "analysis"
                / "analysis.json"
            ).read_text(encoding="utf-8")
        )
        self.assertAlmostEqual(analysis["results"]["effect"]["absolute_uplift"], 0.035)
        self.assertTrue(analysis["results"]["effect"]["significant_at_0_05"])
        quality = json.loads(
            (
                run_dir
                / "tasks"
                / "analyze-data"
                / "attempts"
                / "001"
                / "analysis"
                / "quality.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(quality["status"], "pass")
        report = (run_dir / "final" / "report.md").read_text(encoding="utf-8")
        self.assertIn("task_completion_rate_24h", report)

    def test_two_dimension_anomaly_workflow(self):
        run_dir = self.run_scenario("anomaly")
        self.assert_completed_run(run_dir)
        analysis = json.loads(
            (
                run_dir
                / "tasks"
                / "analyze-data"
                / "attempts"
                / "001"
                / "analysis"
                / "analysis.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(analysis["results"]["absolute_change"], -175000)
        leader = analysis["results"]["top_contributions"][0]
        self.assertEqual(
            leader["dimensions"], {"region": "north", "channel": "organic"}
        )
        self.assertAlmostEqual(leader["contribution_share"], 0.8)
        route = json.loads((run_dir / "route.json").read_text(encoding="utf-8"))
        self.assertEqual(len(route["waves"]), 3)
        report = (run_dir / "final" / "report.md").read_text(encoding="utf-8")
        self.assertIn("region=north, channel=organic", report)
        self.assertIn("80.00%", report)


if __name__ == "__main__":
    unittest.main()
