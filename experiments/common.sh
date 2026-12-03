#!/usr/bin/env bash
# ==============================================================================
# Utilitas bersama untuk skrip eksperimen E1..E6 (Linux/WSL2/Git Bash).
# Menentukan interpreter Python dari .venv jika ada dan memuat .env.
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

if [ -f "${ROOT_DIR}/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/.env"
  set +a
fi

if [ -x "${ROOT_DIR}/.venv/bin/python" ]; then
  PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"
elif [ -x "${ROOT_DIR}/.venv/Scripts/python.exe" ]; then
  PYTHON_BIN="${ROOT_DIR}/.venv/Scripts/python.exe"
else
  PYTHON_BIN="python3"
fi

run_experiment() {
  local exp_id="$1"
  shift || true
  "${PYTHON_BIN}" "${ROOT_DIR}/experiments/runner.py" --exp "${exp_id}" "$@"
}
