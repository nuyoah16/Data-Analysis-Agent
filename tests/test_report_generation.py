import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
RENDERER = (
    WORKSPACE
    / "skills"
    / "report-generation"
    / "scripts"
    / "render_report.py"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ReportGenerationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.temp_dir.name) / "test-run"
        self.attempt_dir = (
            self.run_dir / "tasks" / "analysis" / "attempts" / "001"
        )
        (self.attempt_dir / "analysis").mkdir(parents=True)
        (self.run_dir / "final").mkdir()
        self.output = self.run_dir / "final" / "report.md"
        (self.run_dir / "request.json").write_text(
            json.dumps({"request": "Evaluate treatment increment"}),
            encoding="utf-8",
        )
        (self.run_dir / "plan.json").write_text(
            json.dumps(
                {
                    "objective": "Decide whether to launch treatment",
                    "metrics": ["conversion_rate"],
                    "dimensions": ["group"],
                    "assumptions": ["random assignment"],
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def write_run(self, quality_status="pass"):
        quality_path = self.attempt_dir / "analysis" / "quality.json"
        analysis_path = self.attempt_dir / "analysis" / "analysis.json"
        quality_path.write_text(
            json.dumps(
                {
                    "status": quality_status,
                    "checks": [
                        {"name": "required_columns", "status": quality_status, "evidence": "present"}
                    ],
                }
            ),
            encoding="utf-8",
        )
        analysis_path.write_text(
            json.dumps(
                {
                    "method": "two_proportion_z_test",
                    "results": {
                        "metric": "conversion_rate",
                        "effect": {"absolute_uplift": 0.03, "p_value_two_sided": 0.01},
                    },
                    "conclusions": [
                        {
                            "claim": "Treatment conversion is significantly higher than control.",
                            "evidence": ["absolute_uplift=0.03", "p_value=0.01"],
                        }
                    ],
                    "limitations": ["Result applies to the experiment window."],
                }
            ),
            encoding="utf-8",
        )
        artifacts = {
            "quality": {
                "kind": "quality",
                "path": "analysis/quality.json",
                "sha256": sha256(quality_path),
            },
            "analysis": {
                "kind": "analysis",
                "path": "analysis/analysis.json",
                "sha256": sha256(analysis_path),
            },
        }
        manifest = {
            "tasks": {
                "analysis": {
                    "attempts": [
                        {"attempt_id": "001", "status": "completed", "artifacts": artifacts}
                    ]
                }
            }
        }
        (self.run_dir / "manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )

    def command(self):
        return subprocess.run(
            [
                sys.executable,
                str(RENDERER),
                "--run-dir",
                str(self.run_dir),
                "--output",
                str(self.output),
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_renders_structured_report_from_registered_evidence(self):
        self.write_run()
        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.output.read_text(encoding="utf-8")
        self.assertIn("## Executive Summary", report)
        self.assertIn("Treatment conversion is significantly higher", report)
        self.assertIn("conversion_rate", report)
        self.assertIn("## Traceability", report)
        self.assertIn("analysis/analysis.json", report)

    def test_refuses_report_when_quality_fails(self):
        self.write_run(quality_status="fail")
        result = self.command()

        self.assertEqual(result.returncode, 2)
        self.assertIn("quality artifact has fail status", result.stderr)
        self.assertFalse(self.output.exists())

    def test_refuses_tampered_registered_evidence(self):
        self.write_run()
        (self.attempt_dir / "analysis" / "analysis.json").write_text(
            "{}\n", encoding="utf-8"
        )
        result = self.command()

        self.assertEqual(result.returncode, 2)
        self.assertIn("checksum mismatch", result.stderr)

    def test_ignores_unapproved_attempts(self):
        self.write_run()
        manifest_path = self.run_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        first = manifest["tasks"]["analysis"]["attempts"][0]
        first["status"] = "revision_requested"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        result = self.command()

        self.assertEqual(result.returncode, 2)
        self.assertIn("No registered analysis artifact", result.stderr)


if __name__ == "__main__":
    unittest.main()
