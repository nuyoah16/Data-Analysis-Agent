#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required to build the analysis sandbox image" >&2
  exit 2
fi

build_args=()
if [[ -n "${DEBIAN_MIRROR:-}" ]]; then
  build_args+=(--build-arg "DEBIAN_MIRROR=${DEBIAN_MIRROR}")
fi

docker build \
  "${build_args[@]}" \
  --tag data-analysis-agent-sandbox:bookworm \
  --file "${PROJECT_ROOT}/sandbox/Dockerfile" \
  "${PROJECT_ROOT}/sandbox"
