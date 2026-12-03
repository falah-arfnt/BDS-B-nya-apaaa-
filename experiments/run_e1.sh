#!/usr/bin/env bash
# Eksperimen E1: Perbandingan Primary (:5000) vs Read Replica (:5001) pada 100 & 300 user
set -euo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
run_experiment e1 "$@"
