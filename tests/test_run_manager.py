import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
RUN_MANAGER = WORKSPACE / "data-analysis" / "scripts" / "run_manager.py"


class RunManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.runs_dir = Path(self.temp_dir.name) / "runs"
        self.environment = os.environ.copy()
        self.environment["DATA_ANALYSIS_RUNS_DIR"] = str(self.runs_dir)
        self.run_id = "test-run"

    def tearDown(self):
        self.temp_dir.cleanup()

    def command(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(RUN_MANAGER), *arguments],
            check=False,
            capture_output=True,
            text=True,
            env=self.environment,
        )

    def initialize(self) -> Path:
        result = self.command(
            "init",
            "--run-id",
            self.run_id,
            "--source",
            "test",
            "--request",
            "Compare the treatment and control groups",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.runs_dir / self.run_id

    def create_attempt(self, *extra_arguments: str) -> subprocess.CompletedProcess[str]:
        return self.command(
            "create-attempt",
            "--run-id",
            self.run_id,
            "--task-id",
            "experiment-analysis",
            "--agent",
            "analyst",
            "--reason",
            "Initial analysis",
            *extra_arguments,
        )

    def test_initializes_traceable_run(self):
        target = self.initialize()
        request = json.loads((target / "request.json").read_text(encoding="utf-8"))
        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))

        self.assertEqual(request["run_id"], self.run_id)
        self.assertEqual(request["source"], "test")
        self.assertEqual(manifest["status"], "planned")
        self.assertEqual(manifest["events"][0]["event"], "run.created")

    def test_rejects_duplicate_run_id(self):
        self.initialize()
        duplicate = self.command(
            "init",
            "--run-id",
            self.run_id,
            "--request",
            "Duplicate",
        )
        self.assertEqual(duplicate.returncode, 2)
        self.assertIn("File exists", duplicate.stderr)

    def test_creates_versioned_attempt_workspaces(self):
        target = self.initialize()
        first = self.create_attempt()
        second = self.create_attempt("--parent-attempt", "001")

        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        for attempt_id in ("001", "002"):
            attempt_dir = target / "tasks" / "experiment-analysis" / "attempts" / attempt_id
            self.assertTrue((attempt_dir / "attempt.json").is_file())
            for directory in ("inputs", "sql", "data", "analysis", "report", "logs"):
                self.assertTrue((attempt_dir / directory).is_dir())

        second_metadata = json.loads(
            (
                target
                / "tasks"
                / "experiment-analysis"
                / "attempts"
                / "002"
                / "attempt.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(second_metadata["parent_attempt"], "001")

    def test_enforces_run_and_attempt_state_transitions(self):
        self.initialize()
        self.assertEqual(self.create_attempt().returncode, 0)

        run_started = self.command(
            "set-run-status", "--run-id", self.run_id, "--status", "running"
        )
        attempt_started = self.command(
            "set-attempt-status",
            "--run-id",
            self.run_id,
            "--task-id",
            "experiment-analysis",
            "--attempt-id",
            "001",
            "--status",
            "running",
        )
        invalid = self.command(
            "set-run-status", "--run-id", self.run_id, "--status", "completed"
        )

        self.assertEqual(run_started.returncode, 0, run_started.stderr)
        self.assertEqual(attempt_started.returncode, 0, attempt_started.stderr)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("Invalid run transition", invalid.stderr)

    def test_completes_run_only_after_tasks_are_complete(self):
        self.initialize()
        self.assertEqual(self.create_attempt().returncode, 0)
        self.assertEqual(
            self.command(
                "set-run-status", "--run-id", self.run_id, "--status", "running"
            ).returncode,
            0,
        )
        self.assertEqual(
            self.command(
                "set-attempt-status",
                "--run-id",
                self.run_id,
                "--task-id",
                "experiment-analysis",
                "--attempt-id",
                "001",
                "--status",
                "running",
            ).returncode,
            0,
        )
        self.assertEqual(
            self.command(
                "set-run-status", "--run-id", self.run_id, "--status", "review"
            ).returncode,
            0,
        )

        incomplete = self.command(
            "set-run-status", "--run-id", self.run_id, "--status", "completed"
        )
        self.assertEqual(incomplete.returncode, 2)
        self.assertIn("incomplete tasks", incomplete.stderr)

        self.assertEqual(
            self.command(
                "set-attempt-status",
                "--run-id",
                self.run_id,
                "--task-id",
                "experiment-analysis",
                "--attempt-id",
                "001",
                "--status",
                "completed",
            ).returncode,
            0,
        )
        completed = self.command(
            "set-run-status", "--run-id", self.run_id, "--status", "completed"
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        blocked_attempt = self.create_attempt("--parent-attempt", "001")
        self.assertEqual(blocked_attempt.returncode, 2)
        self.assertIn("terminal run status", blocked_attempt.stderr)

    def test_registers_only_artifacts_inside_attempt_workspace(self):
        target = self.initialize()
        self.assertEqual(self.create_attempt().returncode, 0)
        attempt_dir = target / "tasks" / "experiment-analysis" / "attempts" / "001"
        artifact = attempt_dir / "analysis" / "result.json"
        artifact.write_text("{}\n", encoding="utf-8")

        registered = self.command(
            "register-artifact",
            "--run-id",
            self.run_id,
            "--task-id",
            "experiment-analysis",
            "--attempt-id",
            "001",
            "--name",
            "analysis-result",
            "--kind",
            "analysis",
            "--path",
            "analysis/result.json",
        )
        escaped = self.command(
            "register-artifact",
            "--run-id",
            self.run_id,
            "--task-id",
            "experiment-analysis",
            "--attempt-id",
            "001",
            "--name",
            "outside",
            "--kind",
            "analysis",
            "--path",
            "../../../../request.json",
        )

        self.assertEqual(registered.returncode, 0, registered.stderr)
        self.assertEqual(escaped.returncode, 2)
        self.assertIn("inside its attempt workspace", escaped.stderr)
        attempt = json.loads((attempt_dir / "attempt.json").read_text(encoding="utf-8"))
        self.assertEqual(
            attempt["artifacts"]["analysis-result"]["path"], "analysis/result.json"
        )

    def test_unknown_run_does_not_create_empty_directory(self):
        result = self.command(
            "create-attempt",
            "--run-id",
            "missing-run",
            "--task-id",
            "task",
            "--agent",
            "analyst",
            "--reason",
            "Should fail",
        )
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.runs_dir / "missing-run").exists())


if __name__ == "__main__":
    unittest.main()
