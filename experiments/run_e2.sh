#!/usr/bin/env bash
# Eksperimen E2: Pengaruh jumlah read replica aktif (1..5) via admin socket HAProxy
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
run_experiment e2 "$@"
