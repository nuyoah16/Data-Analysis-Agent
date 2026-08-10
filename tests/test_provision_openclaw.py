import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
PROVISIONER = WORKSPACE / "scripts" / "provision_openclaw.py"
CONFIG_TEMPLATE = WORKSPACE / "config" / "openclaw.agentic.example.json"


class ProvisionOpenClawTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.temp_dir.name) / "state"
        self.output_config = self.state_dir / "demo.json"
        source_auth = self.state_dir / "agents" / "main" / "agent"
        source_auth.mkdir(parents=True)
        (source_auth / "auth-profiles.json").write_text(
            '{"profiles": {"demo": {}}}\n', encoding="utf-8"
        )
        (source_auth / "models.json").write_text("{}\n", encoding="utf-8")
        (self.state_dir / "openclaw.json").write_text(
            json.dumps({"channels": {"feishu": {"enabled": True}}}) + "\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def command(self, *extra_arguments):
        return subprocess.run(
            [
                sys.executable,
                str(PROVISIONER),
                "--state-dir",
                str(self.state_dir),
                "--output-config",
                str(self.output_config),
                *extra_arguments,
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_provisions_role_workspaces_config_and_separate_auth(self):
        result = self.command("--copy-auth")
        self.assertEqual(result.returncode, 0, result.stderr)

        config = json.loads(self.output_config.read_text(encoding="utf-8"))
        self.assertEqual(
            stat.S_IMODE(self.output_config.stat().st_mode),
            0o600,
        )
        self.assertTrue(config["channels"]["feishu"]["enabled"])
        agents = {agent["id"]: agent for agent in config["agents"]["list"]}
        for role in agents:
            workspace = self.state_dir / "workspaces" / role
            self.assertEqual(Path(agents[role]["workspace"]), workspace.resolve())
            self.assertTrue((workspace / "AGENTS.md").is_file())
            self.assertTrue((workspace / "TOOLS.md").is_file())
            self.assertNotIn("{{PROJECT_ROOT}}", (workspace / "TOOLS.md").read_text())
            if role != "main":
                self.assertTrue(
                    agents[role]["sandbox"]["docker"][
                        "dangerouslyAllowExternalBindSources"
                    ]
                )
        self.assertTrue(
            (self.state_dir / "workspaces" / "analyst" / "skills" / "data-quality" / "SKILL.md").is_file()
        )
        self.assertTrue(
            (self.state_dir / "workspaces" / "sql" / "skills" / "data-analyst" / "scripts" / "query.sh").is_file()
        )
        self.assertFalse(
            (self.state_dir / "workspaces" / "sql" / "skills" / "data-analyst" / "SKILL.md").exists()
        )
        for role in ("planner", "sql", "analyst", "reporter"):
            copied_auth = self.state_dir / "agents" / role / "agent" / "auth-profiles.json"
            self.assertTrue(copied_auth.is_file())

    def test_pins_auth_profiles_in_generated_config(self):
        result = self.command(
            "--auth-profile",
            "openai-codex:default",
            "--auth-profile",
            "openai-codex:default",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.output_config.read_text(encoding="utf-8"))
        self.assertEqual(
            config["auth"]["order"]["openai-codex"],
            ["openai-codex:default"],
        )

    def test_rejects_invalid_auth_profile(self):
        result = self.command("--auth-profile", "missing-separator")

        self.assertEqual(result.returncode, 2)
        self.assertIn("expected provider:profile", result.stderr)

    def test_sets_model_transport_in_generated_config(self):
        result = self.command(
            "--model-transport",
            "openai-codex/gpt-5.4=sse",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.output_config.read_text(encoding="utf-8"))
        params = config["agents"]["defaults"]["models"][
            "openai-codex/gpt-5.4"
        ]["params"]
        self.assertEqual(params["transport"], "sse")
        self.assertFalse(params["openaiWsWarmup"])

    def test_rejects_invalid_model_transport(self):
        result = self.command(
            "--model-transport",
            "openai-codex/gpt-5.4=invalid",
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("provider/model=auto|sse|websocket", result.stderr)

    def test_pins_plugin_install_to_resolved_spec(self):
        base_config = json.loads(
            (self.state_dir / "openclaw.json").read_text(encoding="utf-8")
        )
        base_config["plugins"] = {
            "installs": {
                "demo": {
                    "spec": "example-plugin",
                    "resolvedSpec": "example-plugin@1.2.3",
                }
            }
        }
        (self.state_dir / "openclaw.json").write_text(
            json.dumps(base_config) + "\n",
            encoding="utf-8",
        )

        result = self.command()

        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.output_config.read_text(encoding="utf-8"))
        self.assertEqual(
            config["plugins"]["installs"]["demo"]["spec"],
            "example-plugin@1.2.3",
        )

    def test_requires_force_and_backs_up_existing_output(self):
        self.assertEqual(self.command().returncode, 0)
        rejected = self.command()
        replaced = self.command("--force")

        self.assertEqual(rejected.returncode, 2)
        self.assertIn("use --force", rejected.stderr)
        self.assertEqual(replaced.returncode, 0, replaced.stderr)
        backups = list(self.state_dir.glob("demo.json.backup.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)

    def test_restricts_feishu_to_explicit_user_allowlist(self):
        result = self.command(
            "--feishu-allow-user",
            "ou_demo_user",
            "--feishu-allow-user",
            "ou_demo_user",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.output_config.read_text(encoding="utf-8"))
        self.assertEqual(config["channels"]["feishu"]["dmPolicy"], "allowlist")
        self.assertEqual(config["channels"]["feishu"]["allowFrom"], ["ou_demo_user"])

    @unittest.skipUnless(shutil.which("openclaw"), "openclaw CLI is not installed")
    def test_template_validates_with_installed_openclaw(self):
        environment = os.environ.copy()
        environment.update(
            {
                "OPENCLAW_DEMO_STATE": str(self.state_dir),
                "OPENCLAW_DEMO_ROOT": str(WORKSPACE),
                "OPENCLAW_STATE_DIR": str(self.state_dir),
                "OPENCLAW_CONFIG_PATH": str(CONFIG_TEMPLATE),
            }
        )
        result = subprocess.run(
            ["openclaw", "config", "validate", "--json"],
            check=False,
            capture_output=True,
            text=True,
            env=environment,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["valid"])


if __name__ == "__main__":
    unittest.main()
