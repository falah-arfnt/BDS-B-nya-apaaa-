#!/usr/bin/env bash
# Eksperimen E5: Replica failure (1 replica mati vs 2 replica mati)
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
run_experiment e5 "$@"
