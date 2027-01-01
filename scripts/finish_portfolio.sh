#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ $# -eq 1 ]] || { echo "Usage: bash scripts/finish_portfolio.sh private/runs/pa05.XXXXXXXX"; exit 1; }
RUN="$1"
shasum -a 256 -c SHA256SUMS.txt >/dev/null
.venv-pa05/bin/python -B scripts/verify_inputs.py
source scripts/mac_tools.sh
unset PGHOST PGHOSTADDR PGPORT PGUSER PGDATABASE PGPASSWORD PGPASSFILE PGSERVICE PGSERVICEFILE PGOPTIONS PGREQUIREAUTH
export PGHOST="$(cat private/postgres/socket_path)" PGPORT=55432 PGUSER=chargeflow_app PGCONNECT_TIMEOUT=5 PYTHONTZPATH=""
[[ "$PGHOST" == /tmp/chargeflow-pa05.* && -d "$PGHOST" ]] || { echo "STOP: expected private PostgreSQL socket unavailable."; exit 1; }
.venv-analytics/bin/python -B analytics/run_analysis.py "$RUN"
.venv-analytics/bin/python -m pip freeze > "$RUN/portfolio_results/analytics_dependency_versions.txt"
.venv-pa05/bin/python -B scripts/verify_inputs.py > "$RUN/portfolio_results/input_hashes_after_analytics.txt"
echo "Verified analytical outputs: $RUN/portfolio_results"
