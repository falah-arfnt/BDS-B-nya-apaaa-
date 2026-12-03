#!/usr/bin/env bash
# Eksperimen E6: Recovery time & status sinkronisasi bekas leader dan replica
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
run_experiment e6 "$@"
