import json
from pathlib import Path
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
CONFIG = WORKSPACE / "config" / "openclaw.agentic.example.json"
MANIFEST = WORKSPACE / "config" / "role-manifest.json"


class OpenClawConfigTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(CONFIG.read_text(encoding="utf-8"))
        self.agents = {
            agent["id"]: agent for agent in self.config["agents"]["list"]
        }

    def test_defines_expected_roles_and_spawn_allowlist(self):
        self.assertEqual(
            set(self.agents), {"main", "planner", "sql", "analyst", "reporter"}
        )
        self.assertTrue(self.agents["main"]["default"])
        self.assertEqual(
            self.agents["main"]["subagents"]["allowAgents"],
            ["planner", "sql", "analyst", "reporter"],
        )
        for role in ("planner", "sql", "analyst", "reporter"):
            self.assertEqual(self.agents[role]["subagents"]["allowAgents"], [])

    def test_workers_are_sandboxed_with_bounded_mounts(self):
        for role in ("planner", "sql", "analyst", "reporter"):
            sandbox = self.agents[role]["sandbox"]
            self.assertEqual(sandbox["mode"], "all")
            self.assertEqual(sandbox["scope"], "agent")
            self.assertEqual(sandbox["workspaceAccess"], "rw")
            self.assertEqual(sandbox["docker"]["network"], "none")
            binds = sandbox["docker"]["binds"]
            self.assertTrue(any(bind.endswith(":/project:ro") for bind in binds))
            self.assertTrue(any(bind.endswith(":/runs:rw") for bind in binds))

    def test_tool_policies_keep_roles_separate(self):
        self.assertNotIn("exec", self.agents["main"]["tools"]["allow"])
        self.assertIn("sessions_spawn", self.agents["main"]["tools"]["allow"])
        self.assertIn("exec", self.agents["sql"]["tools"]["allow"])
        self.assertIn("exec", self.agents["analyst"]["tools"]["allow"])
        self.assertNotIn("exec", self.agents["planner"]["tools"]["allow"])
        self.assertNotIn("exec", self.agents["reporter"]["tools"]["allow"])
        for role in ("planner", "sql", "analyst", "reporter"):
            self.assertIn("group:sessions", self.agents[role]["tools"]["deny"])

    def test_role_manifest_assigns_only_existing_skills(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(set(manifest), set(self.agents))
        for role_config in manifest.values():
            for skill_name in role_config["skills"]:
                self.assertTrue((WORKSPACE / "skills" / skill_name / "SKILL.md").is_file())

    def test_committed_config_contains_no_secret_fields(self):
        serialized = CONFIG.read_text(encoding="utf-8").lower()
        for marker in ("appsecret", "apikey", "password", "token"):
            self.assertNotIn(marker, serialized)


if __name__ == "__main__":
    unittest.main()
