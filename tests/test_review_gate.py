import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
REVIEW_GATE = WORKSPACE / "data-analysis" / "scripts" / "review_gate.py"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ReviewGateTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.temp_dir.name) / "test-run"
        self.attempt_dir = (
            self.run_dir / "tasks" / "analysis" / "attempts" / "001"
        )
        (self.attempt_dir / "analysis").mkdir(parents=True)
        self.output = self.attempt_dir / "review" / "gate.json"
        self.quality_path = self.attempt_dir / "analysis" / "quality.json"
        self.analysis_path = self.attempt_dir / "analysis" / "analysis.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_attempt(self, quality_status="pass", claim="Treatment is higher"):
        self.quality_path.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "run_id": "test-run",
                    "task_id": "analysis",
                    "attempt_id": "001",
                    "status": quality_status,
                    "checks": [],
                }
            ),
            encoding="utf-8",
        )
        self.analysis_path.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "run_id": "test-run",
                    "task_id": "analysis",
                    "attempt_id": "001",
                    "conclusions": [
                        {"claim": claim, "evidence": ["p_value=0.01"]}
                    ],
                    "limitations": [
                        "Groups were not randomized; the estimate is associational."
                    ],
                }
            ),
            encoding="utf-8",
        )
        attempt = {
            "attempt_id": "001",
            "task_id": "analysis",
            "status": "review",
            "artifacts": {
                "quality": {
                    "kind": "quality",
                    "path": "analysis/quality.json",
                    "sha256": sha256(self.quality_path),
                },
                "analysis": {
                    "kind": "analysis",
                    "path": "analysis/analysis.json",
                    "sha256": sha256(self.analysis_path),
                },
            },
        }
        (self.attempt_dir / "attempt.json").write_text(
            json.dumps(attempt), encoding="utf-8"
        )

    def command(self):
        return subprocess.run(
            [
                sys.executable,
                str(REVIEW_GATE),
                "--run-dir",
                str(self.run_dir),
                "--task-id",
                "analysis",
                "--attempt-id",
                "001",
                "--require-kind",
                "quality",
                "--require-kind",
                "analysis",
                "--output",
                str(self.output),
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_approves_intact_evidence(self):
        self.write_attempt()
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        review = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(review["decision"], "approve")
        self.assertEqual(review["issues"], [])

    def test_requests_revision_for_failed_quality(self):
        self.write_attempt(quality_status="fail")
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        review = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(review["decision"], "revise")
        self.assertTrue(any("quality" in issue["message"].lower() for issue in review["issues"]))

    def test_requests_revision_when_registered_artifact_changes(self):
        self.write_attempt()
        self.analysis_path.write_text("{}\n", encoding="utf-8")
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        review = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(review["decision"], "revise")
        self.assertTrue(any("checksum" in issue["message"] for issue in review["issues"]))

    def test_rejects_causal_wording_for_associational_analysis(self):
        self.write_attempt(claim="The treatment caused conversion to rise")
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        review = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(review["decision"], "revise")
        self.assertTrue(any("Causal wording" in issue["message"] for issue in review["issues"]))


if __name__ == "__main__":
    unittest.main()
