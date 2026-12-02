#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  echo "Usage: $0 --run-id RUN-E3-P02P03-NN" >&2
}

if [[ $# -ne 2 || "$1" != "--run-id" ]]; then
  usage
  exit 2
fi
run_id="$2"
if [[ ! "$run_id" =~ ^RUN-E3-P02P03-[0-9]{2,}$ ]]; then
  echo "Invalid RUN ID; use RUN-E3-P02P03-NN and never reuse one." >&2
  exit 2
fi

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
frontend="$(cd "$script_dir/../.." && pwd)"
e3="$(cd "$script_dir/.." && pwd)"
output="$e3/evidencias/p02-p03/$run_id"
if [[ -e "$output" ]]; then
  echo "Evidence path already exists; refusing to overwrite: $output" >&2
  exit 2
fi

for command in docker node corepack python3 openssl git; do
  command -v "$command" >/dev/null || {
    echo "Missing required command: $command" >&2
    exit 2
  }
done
docker info >/dev/null
image="${BEC_E3_JAVA_IMAGE:-maven@sha256:3a4ab3276a087bf276f79cae96b1af04f53731bec53fb2e651aca79e4b10211e}"
docker image inspect "$image" >/dev/null || {
  echo "Docker image is missing; pull it first: docker pull $image" >&2
  exit 2
}
if [[ ! -f "$frontend/node_modules/vite/bin/vite.js" ]]; then
  echo "Frontend dependencies are missing; install the frozen pnpm lockfile before testing." >&2
  exit 2
fi

export BEC_E3_JAVA_IMAGE="$image"
export TMPDIR="${TMPDIR:-/tmp/opencode/bec-e3-work}"
export BEC_TEST_MAVEN_REPO="${BEC_TEST_MAVEN_REPO:-/tmp/opencode/bec-e3-m2-user}"
export BEC_E3_MAVEN_HOME="${BEC_E3_MAVEN_HOME:-/tmp/opencode/bec-e3-home}"
export BEC_E3_PYTHON_TARGET="${BEC_E3_PYTHON_TARGET:-/tmp/opencode/bec-e3-python}"
export PYTHONPATH="$BEC_E3_PYTHON_TARGET${PYTHONPATH:+:$PYTHONPATH}"
export BEC_E3_JAVA_MAVEN_TOOLCHAIN="Docker $image; Temurin 21; Maven 3.9.9"
export PYTHONDONTWRITEBYTECODE=1
export PATH="$script_dir:$PATH"
mkdir -p "$TMPDIR" "$BEC_TEST_MAVEN_REPO" "$BEC_E3_MAVEN_HOME"

if ! python3 -c 'import cryptography, playwright; from playwright.sync_api import sync_playwright' \
  >/dev/null 2>&1; then
  echo "Install the pinned Python harness dependencies into $BEC_E3_PYTHON_TARGET using scripts/requirements-harness.txt." >&2
  exit 2
fi
if ! python3 -c 'from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(headless=True); b.close(); p.stop()' \
  >/dev/null 2>&1; then
  echo "Playwright Chromium is missing; install it with: PYTHONPATH=$BEC_E3_PYTHON_TARGET python3 -m playwright install chromium" >&2
  exit 2
fi

cd "$frontend"
exec python3 -B evaluacion-3/scripts/test_protocol_p02_p03.py --run-id "$run_id"
