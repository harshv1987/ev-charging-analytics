#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
bash scripts/preflight_mac.sh
if [[ ! -f 'private/raw/ChargePoint Data CY20Q4.csv' ]]; then bash scripts/download_raw.sh; fi
.venv-pa05/bin/python -B scripts/verify_inputs.py --raw-only
if [[ ! -f private/staging/analytical_records_PRIVATE.csv ]]; then bash scripts/reproduce_pa04.sh; fi
.venv-pa05/bin/python -B scripts/verify_inputs.py
if [[ -e private/postgres ]]; then
  echo "STOP: private postgres directory already exists. Do not reinitialize or rerun automatically; see README."
  exit 1
fi
mkdir -p private/runs
set -- private/runs/pa05.*
if [[ -e "$1" ]]; then
  echo "STOP: previous PA-05 run present. Do not retry ingestion; see README."
  exit 1
fi
bash scripts/setup_postgres.sh
bash scripts/run_pa05.sh
set -- private/runs/pa05.*
[[ $# -eq 1 && -d "$1" ]] || { echo "STOP: cannot identify one fresh successful run."; exit 1; }
bash scripts/finish_portfolio.sh "$1"
