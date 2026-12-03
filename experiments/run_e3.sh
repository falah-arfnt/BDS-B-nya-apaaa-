#!/usr/bin/env bash
# Eksperimen E3: Replication lag pada beban tulis 10%, 30%, dan 50%
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
run_experiment e3 "$@"
