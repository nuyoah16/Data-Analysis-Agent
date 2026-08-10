import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
ROUTER = WORKSPACE / "data-analysis" / "scripts" / "route_plan.py"


class RoutePlanTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.input = Path(self.temp_dir.name) / "plan.json"
        self.output = Path(self.temp_dir.name) / "route.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def command(self, plan, *extra_arguments):
        self.input.write_text(json.dumps(plan), encoding="utf-8")
        return subprocess.run(
            [
                sys.executable,
                str(ROUTER),
                "--input",
                str(self.input),
                "--output",
                str(self.output),
                *extra_arguments,
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_routes_dependencies_into_parallel_waves(self):
        plan = {
            "run_id": "test-run",
            "tasks": [
                {"task_id": "query-a", "agent": "sql", "dependencies": []},
                {"task_id": "query-b", "agent": "sql", "dependencies": []},
                {
                    "task_id": "analyze",
                    "agent": "analyst",
                    "dependencies": ["query-a", "query-b"],
                },
                {
                    "task_id": "report",
                    "agent": "reporter",
                    "dependencies": ["analyze"],
                },
            ],
        }
        result = self.command(plan)

        self.assertEqual(result.returncode, 0, result.stderr)
        route = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(route["mode"], "delegated")
        self.assertEqual(
            [task["task_id"] for task in route["waves"][0]["tasks"]],
            ["query-a", "query-b"],
        )
        self.assertEqual(route["waves"][1]["tasks"][0]["task_id"], "analyze")
        self.assertEqual(route["waves"][2]["tasks"][0]["task_id"], "report")

    def test_direct_mode_when_all_tasks_belong_to_main(self):
        plan = {
            "run_id": "direct-run",
            "tasks": [
                {"task_id": "summarize", "agent": "main", "dependencies": []}
            ],
        }
        result = self.command(plan)

        self.assertEqual(result.returncode, 0, result.stderr)
        route = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(route["mode"], "direct")
        self.assertEqual(route["waves"][0]["tasks"][0]["action"], "direct")

    def test_splits_ready_tasks_at_concurrency_limit(self):
        plan = {
            "run_id": "bounded-run",
            "tasks": [
                {"task_id": f"task-{index}", "agent": "sql", "dependencies": []}
                for index in range(3)
            ]
        }
        result = self.command(plan, "--max-concurrent", "2")

        self.assertEqual(result.returncode, 0, result.stderr)
        route = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual([len(wave["tasks"]) for wave in route["waves"]], [2, 1])

    def test_rejects_unknown_dependency_and_cycle(self):
        unknown = {
            "run_id": "unknown-run",
            "tasks": [
                {"task_id": "report", "agent": "reporter", "dependencies": ["missing"]}
            ]
        }
        unknown_result = self.command(unknown)
        self.assertEqual(unknown_result.returncode, 2)
        self.assertIn("unknown dependencies", unknown_result.stderr)

        cycle = {
            "run_id": "cycle-run",
            "tasks": [
                {"task_id": "a", "agent": "sql", "dependencies": ["b"]},
                {"task_id": "b", "agent": "analyst", "dependencies": ["a"]},
            ]
        }
        cycle_result = self.command(cycle)
        self.assertEqual(cycle_result.returncode, 2)
        self.assertIn("contains a cycle", cycle_result.stderr)


if __name__ == "__main__":
    unittest.main()
