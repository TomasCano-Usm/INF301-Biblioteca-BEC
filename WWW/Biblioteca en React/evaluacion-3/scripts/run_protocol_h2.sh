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
evidence_root="${BEC_E3_P02P03_OUTPUT:-$e3/evidencias/p02-p03}"
output="$evidence_root/$run_id"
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
export BEC_E3_JAVA_IMAGE="$image"
umask 077
cache_root="${BEC_E3_CACHE_ROOT:-${XDG_CACHE_HOME:-${HOME:-/tmp}/.cache}/bec-e3}"
if ! mkdir -p "$cache_root" 2>/dev/null || [[ ! -w "$cache_root" ]]; then
  echo "E3 cache directory is not writable: $cache_root (set BEC_E3_CACHE_ROOT)." >&2
  exit 2
fi
if [[ -z "${TMPDIR:-}" || ! -w "${TMPDIR:-/nonexistent}" ]]; then
  export TMPDIR="$cache_root/tmp"
fi
export BEC_E3_CACHE_ROOT="$cache_root"
export BEC_TEST_MAVEN_REPO="${BEC_TEST_MAVEN_REPO:-$cache_root/maven-repo}"
export BEC_E3_MAVEN_HOME="${BEC_E3_MAVEN_HOME:-$cache_root/maven-home}"
export BEC_E3_PYTHON_TARGET="${BEC_E3_PYTHON_TARGET:-$cache_root/python}"
export BEC_E3_PNPM_STORE="${BEC_E3_PNPM_STORE:-$cache_root/pnpm-store}"
export PYTHONPATH="$BEC_E3_PYTHON_TARGET${PYTHONPATH:+:$PYTHONPATH}"
export BEC_E3_JAVA_MAVEN_TOOLCHAIN="Docker $image; Temurin 21; Maven 3.9.9"
export PYTHONDONTWRITEBYTECODE=1
export PATH="$script_dir:$PATH"
for directory in "$TMPDIR" "$BEC_TEST_MAVEN_REPO" "$BEC_E3_MAVEN_HOME" \
  "$BEC_E3_PYTHON_TARGET" "$BEC_E3_PNPM_STORE"; do
  mkdir -p "$directory"
  if [[ ! -w "$directory" ]]; then
    echo "E3 harness directory is not writable: $directory" >&2
    exit 2
  fi
done

if [[ ! -f "$frontend/node_modules/vite/bin/vite.js" ]]; then
  echo "Installing the frozen React dependencies with pnpm 10.34.3..."
  (cd "$frontend" && corepack pnpm@10.34.3 install --frozen-lockfile \
    --store-dir "$BEC_E3_PNPM_STORE")
fi

if ! python3 -c 'import cryptography, playwright; from playwright.sync_api import sync_playwright' \
  >/dev/null 2>&1; then
  echo "Installing the pinned Python harness dependencies..."
  python3 -m pip install --disable-pip-version-check --target "$BEC_E3_PYTHON_TARGET" \
    -r "$script_dir/requirements-harness.txt"
fi
if ! python3 -c 'from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(headless=True); b.close(); p.stop()' \
  >/dev/null 2>&1; then
  echo "Installing the Chromium build pinned by Playwright..."
  python3 -m playwright install chromium
fi

cd "$frontend"
exec python3 -B evaluacion-3/scripts/test_protocol_p02_p03.py \
  --run-id "$run_id" \
  --output "$evidence_root"
