#!/usr/bin/env python3
"""Provision role-specific OpenClaw workspaces and a merged demo config."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_TEMPLATE = PROJECT_ROOT / "config" / "openclaw.agentic.example.json"
ROLE_MANIFEST = PROJECT_ROOT / "config" / "role-manifest.json"
ROLE_TEMPLATES = PROJECT_ROOT / "config" / "roles"


class ProvisionError(ValueError):
    """Raised when the OpenClaw demo cannot be provisioned safely."""


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Provision the OpenClaw analysis demo")
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--base-config", type=Path)
    parser.add_argument("--output-config", type=Path)
    parser.add_argument("--copy-auth", action="store_true")
    parser.add_argument(
        "--auth-profile",
        action="append",
        default=[],
        help="Pin a provider auth profile in the generated config (repeatable)",
    )
    parser.add_argument(
        "--model-transport",
        action="append",
        default=[],
        help="Set model transport as provider/model=auto|sse|websocket (repeatable)",
    )
    parser.add_argument("--feishu-allow-user", action="append", default=[])
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--force", action="store_true")
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any]:
    try:
        content = path.read_text(encoding="utf-8")
        try:
            value = json.loads(content)
        except json.JSONDecodeError:
            try:
                import json5  # type: ignore[import-not-found]
            except ImportError as error:
                raise ProvisionError(
                    f"{path} uses JSON5 syntax; install the optional json5 package"
                ) from error
            value = json5.loads(content)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ProvisionError(f"Cannot read JSON from {path}: {error}") from error
    if not isinstance(value, dict):
        raise ProvisionError(f"Expected a JSON object in {path}")
    return value


def deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def replace_placeholders(value: Any, replacements: dict[str, str]) -> Any:
    if isinstance(value, str):
        for placeholder, replacement in replacements.items():
            value = value.replace(placeholder, replacement)
        return value
    if isinstance(value, list):
        return [replace_placeholders(item, replacements) for item in value]
    if isinstance(value, dict):
        return {
            key: replace_placeholders(item, replacements)
            for key, item in value.items()
        }
    return value


def group_auth_profiles(profile_ids: list[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for profile_id in profile_ids:
        provider, separator, name = profile_id.partition(":")
        if not separator or not provider or not name:
            raise ProvisionError(
                f"Invalid auth profile {profile_id!r}; expected provider:profile"
            )
        profiles = grouped.setdefault(provider, [])
        if profile_id not in profiles:
            profiles.append(profile_id)
    return grouped


def parse_model_transports(settings: list[str]) -> dict[str, str]:
    transports: dict[str, str] = {}
    for setting in settings:
        model, separator, transport = setting.partition("=")
        if (
            not separator
            or "/" not in model
            or transport not in {"auto", "sse", "websocket"}
        ):
            raise ProvisionError(
                f"Invalid model transport {setting!r}; expected "
                "provider/model=auto|sse|websocket"
            )
        transports[model] = transport
    return transports


def pin_resolved_plugin_specs(config: dict[str, Any]) -> None:
    plugins = config.get("plugins")
    if not isinstance(plugins, dict):
        return
    installs = plugins.get("installs")
    if not isinstance(installs, dict):
        return
    for install in installs.values():
        if not isinstance(install, dict):
            continue
        resolved_spec = install.get("resolvedSpec")
        if isinstance(resolved_spec, str) and resolved_spec.strip():
            install["spec"] = resolved_spec


def render_role_file(source: Path, destination: Path, replacements: dict[str, str]) -> None:
    content = source.read_text(encoding="utf-8")
    for placeholder, replacement in replacements.items():
        content = content.replace(placeholder, replacement)
    destination.write_text(content, encoding="utf-8")


def provision_workspaces(
    state_dir: Path,
    project_root: Path,
    manifest: dict[str, Any],
) -> None:
    runs_dir = project_root / "data-analysis" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    prompt_replacements = {
        "{{PROJECT_ROOT}}": str(project_root),
        "{{RUNS_DIR}}": str(runs_dir),
    }

    for role, role_config in manifest.items():
        workspace = state_dir / "workspaces" / role
        workspace.mkdir(parents=True, exist_ok=True)
        for filename in ("AGENTS.md", "TOOLS.md"):
            source = ROLE_TEMPLATES / role / filename
            if not source.is_file():
                raise ProvisionError(f"Missing role template: {source}")
            render_role_file(source, workspace / filename, prompt_replacements)

        skills_dir = workspace / "skills"
        if skills_dir.exists():
            shutil.rmtree(skills_dir)
        skills_dir.mkdir()
        for skill_name in role_config.get("skills", []):
            source_skill = project_root / "skills" / skill_name
            if not (source_skill / "SKILL.md").is_file():
                raise ProvisionError(f"Missing skill package: {source_skill}")
            shutil.copytree(source_skill, skills_dir / skill_name)

        for support_path in role_config.get("support_paths", []):
            source_support = project_root / "skills" / support_path
            destination_support = skills_dir / support_path
            if not source_support.exists():
                raise ProvisionError(f"Missing skill support path: {source_support}")
            destination_support.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source_support, destination_support)


def copy_auth_profiles(state_dir: Path, roles: list[str]) -> None:
    source_dir = state_dir / "agents" / "main" / "agent"
    available = [
        filename
        for filename in ("auth-profiles.json", "models.json")
        if (source_dir / filename).is_file()
    ]
    if not available:
        raise ProvisionError(f"No source authentication profile found in {source_dir}")
    for role in roles:
        if role == "main":
            continue
        target_dir = state_dir / "agents" / role / "agent"
        target_dir.mkdir(parents=True, exist_ok=True)
        for filename in available:
            shutil.copy2(source_dir / filename, target_dir / filename)


def backup_existing(path: Path) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = path.with_name(f"{path.name}.backup.{timestamp}")
    shutil.copy2(path, backup)
    backup.chmod(0o600)
    return backup


def validate_config(config_path: Path, state_dir: Path) -> None:
    executable = shutil.which("openclaw")
    if not executable:
        raise ProvisionError("openclaw is not installed; cannot validate config")
    environment = {
        **os.environ,
        "OPENCLAW_STATE_DIR": str(state_dir),
        "OPENCLAW_CONFIG_PATH": str(config_path),
    }
    result = subprocess.run(
        [executable, "config", "validate", "--json"],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )
    if result.returncode != 0:
        raise ProvisionError(f"OpenClaw config validation failed: {result.stderr.strip()}")


def provision(args: argparse.Namespace) -> dict[str, Any]:
    state_dir = args.state_dir.expanduser().resolve()
    project_root = args.project_root.expanduser().resolve()
    base_config_path = args.base_config or state_dir / "openclaw.json"
    output_config = args.output_config or state_dir / "openclaw.data-analysis.json"
    output_config = output_config.expanduser().resolve()

    if project_root != PROJECT_ROOT.resolve() and not (project_root / "config").is_dir():
        raise ProvisionError(f"Project root does not contain config/: {project_root}")
    state_dir.mkdir(parents=True, exist_ok=True)
    manifest = read_json(ROLE_MANIFEST)
    template = read_json(CONFIG_TEMPLATE)
    overlay = replace_placeholders(
        template,
        {
            "${OPENCLAW_DEMO_ROOT}": str(project_root),
            "${OPENCLAW_DEMO_STATE}": str(state_dir),
        },
    )
    base = read_json(base_config_path) if base_config_path.is_file() else {}
    merged = deep_merge(base, overlay)
    pin_resolved_plugin_specs(merged)
    if args.auth_profile:
        auth = merged.setdefault("auth", {})
        if not isinstance(auth, dict):
            raise ProvisionError("auth must be an object to set --auth-profile")
        order = auth.setdefault("order", {})
        if not isinstance(order, dict):
            raise ProvisionError("auth.order must be an object to set --auth-profile")
        order.update(group_auth_profiles(args.auth_profile))
    if args.model_transport:
        agents = merged.setdefault("agents", {})
        if not isinstance(agents, dict):
            raise ProvisionError("agents must be an object to set --model-transport")
        defaults = agents.setdefault("defaults", {})
        if not isinstance(defaults, dict):
            raise ProvisionError(
                "agents.defaults must be an object to set --model-transport"
            )
        models = defaults.setdefault("models", {})
        if not isinstance(models, dict):
            raise ProvisionError(
                "agents.defaults.models must be an object to set --model-transport"
            )
        for model, transport in parse_model_transports(
            args.model_transport
        ).items():
            model_config = models.setdefault(model, {})
            if not isinstance(model_config, dict):
                raise ProvisionError(f"Model config for {model} must be an object")
            params = model_config.setdefault("params", {})
            if not isinstance(params, dict):
                raise ProvisionError(f"Model params for {model} must be an object")
            params["transport"] = transport
            if transport == "sse":
                params["openaiWsWarmup"] = False
    if args.feishu_allow_user:
        feishu = merged.get("channels", {}).get("feishu")
        if not isinstance(feishu, dict):
            raise ProvisionError(
                "--feishu-allow-user requires channels.feishu in the base config"
            )
        feishu["dmPolicy"] = "allowlist"
        feishu["allowFrom"] = sorted(set(args.feishu_allow_user))

    provision_workspaces(state_dir, project_root, manifest)
    if args.copy_auth:
        copy_auth_profiles(state_dir, list(manifest))

    backup = None
    if output_config.exists():
        if not args.force:
            raise ProvisionError(
                f"Output config already exists: {output_config}; use --force to replace it"
            )
        backup = backup_existing(output_config)
    output_config.parent.mkdir(parents=True, exist_ok=True)
    output_config.write_text(
        json.dumps(merged, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    output_config.chmod(0o600)
    if args.validate:
        validate_config(output_config, state_dir)
    return {
        "config": str(output_config),
        "backup": str(backup) if backup else None,
        "roles": sorted(manifest),
        "workspaces": str(state_dir / "workspaces"),
        "validated": bool(args.validate),
        "feishu_dm_policy": merged.get("channels", {})
        .get("feishu", {})
        .get("dmPolicy"),
    }


def main() -> int:
    args = parse_arguments()
    try:
        result = provision(args)
    except ProvisionError as error:
        print(f"Provisioning failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
