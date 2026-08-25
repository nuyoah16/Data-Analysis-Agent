import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
SCRIPT = WORKSPACE / "examples" / "live_demo_stage.py"


class LiveDemoStageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.runs_dir = Path(self.temp_dir.name) / "runs"

    def tearDown(self):
        self.temp_dir.cleanup()

    def run_stage(self, stage, scenario, run_id=None):
        command = [
            sys.executable,
            str(SCRIPT),
            stage,
            "--scenario",
            scenario,
            "--runs-dir",
            str(self.runs_dir),
        ]
        if run_id:
            command.extend(["--run-id", run_id])
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        return result

    def complete_workflow(self, scenario):
        planned = self.run_stage("plan", scenario)
        self.assertEqual(planned.returncode, 0, planned.stderr)
        plan_result = json.loads(planned.stdout)
        run_id = plan_result["run_id"]
        outputs = [plan_result]
        for stage in ("query", "analyze", "report"):
            completed = self.run_stage(stage, scenario, run_id)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            outputs.append(json.loads(completed.stdout))
        return run_id, outputs

    def test_experiment_stages_complete_traceable_workflow(self):
        run_id, outputs = self.complete_workflow("experiment")

        self.assertEqual([item["stage"] for item in outputs], ["plan", "query", "analyze", "report"])
        self.assertEqual(outputs[1]["row_count"], 80)
        effect = outputs[2]["results"]["effect"]
        self.assertAlmostEqual(effect["absolute_uplift"], 0.3)
        self.assertTrue(effect["significant_at_0_05"])
        run_dir = self.runs_dir / run_id
        self.assertEqual(json.loads((run_dir / "manifest.json").read_text())["status"], "completed")
        self.assertTrue((run_dir / "final" / "report.md").is_file())

    def test_anomaly_stages_complete_traceable_workflow(self):
        _, outputs = self.complete_workflow("anomaly")

        self.assertEqual(outputs[1]["row_count"], 8)
        self.assertEqual(outputs[2]["results"]["absolute_change"], -50)
        top = outputs[2]["results"]["top_contributions"][0]
        self.assertEqual(top["dimensions"], {"region": "north", "channel": "organic"})
        self.assertAlmostEqual(top["contribution_share"], 0.6)

    def test_rejects_out_of_order_stage(self):
        planned = self.run_stage("plan", "experiment")
        run_id = json.loads(planned.stdout)["run_id"]

        rejected = self.run_stage("analyze", "experiment", run_id)

        self.assertEqual(rejected.returncode, 2)
        self.assertIn("Run status must be one of", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
