#!/usr/bin/env bash
# Eksperimen E4: Primary failure (docker stop vs docker kill) pada menit ke-1 Spike
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
run_experiment e4 "$@"
