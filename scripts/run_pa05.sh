#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
ROOT=$(pwd -P)
shasum -a 256 -c SHA256SUMS.txt >/dev/null
PY="$ROOT/.venv-pa05/bin/python"
export PYTHONTZPATH=""
"$PY" -B scripts/verify_inputs.py
"$PY" -B - <<'PY'
import sys
from importlib.metadata import version
if sys.version_info[:2] != (3,12) or version("tzdata") != "2026.6":
    raise SystemExit("STOP: incorrect PA-05 Python/tzdata version.")
PY
source scripts/mac_tools.sh
unset PGHOST PGHOSTADDR PGPORT PGUSER PGDATABASE PGPASSWORD PGPASSFILE PGSERVICE PGSERVICEFILE PGOPTIONS PGREQUIREAUTH
export PGHOST="$(cat private/postgres/socket_path)"
export PGPORT=55432
export PGUSER=chargeflow_app
export PGCONNECT_TIMEOUT=5
[[ "$PGHOST" == /tmp/chargeflow-pa05.* && -d "$PGHOST" ]] || { echo "STOP: expected private socket not found."; exit 1; }
actual=$(psql -X -w -qAt -v ON_ERROR_STOP=1 -d postgres \
  -c "SELECT current_user = 'chargeflow_app' AND NOT rolsuper AND rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls AND inet_server_addr() IS NULL AND current_setting('listen_addresses') = '' FROM pg_roles WHERE rolname=current_user")
[[ "$actual" == t ]] || { echo "STOP: role/connection check failed."; exit 1; }
mkdir -p private/runs
RUN=$(mktemp -d "$ROOT/private/runs/pa05.XXXXXXXX")
DB="chargeflow_pa05_$("$PY" -c 'import secrets; print(secrets.token_hex(8))')"
echo "Private run: $RUN"
trap 'rc=$?; printf "%s exit=%s\n" "$(date -u +%FT%TZ)" "$rc" >> "$RUN/run_status.log"' EXIT
{
  "$PY" --version
  "$PY" -m pip freeze
  psql --version
  createdb --version
  brew --version
  uname -sm
  sw_vers
} > "$RUN/dependency_versions.txt"
cp private/postgres/configuration_summary.txt "$RUN/configuration_summary.txt"
"$PY" -B scripts/verify_inputs.py > "$RUN/input_hashes_before.txt"
# No new database yet. The unchanged approved script will validate source then create it.
cmd=("$PY" -B approved/pa05/ingest_pa05.py
  --raw "$ROOT/private/raw/ChargePoint Data CY20Q4.csv"
  --staging "$ROOT/private/staging/analytical_records_PRIVATE.csv"
  --evidence "$ROOT/evidence/pa04"
  --schema "$ROOT/approved/pa05/schema.sql"
  --validation-sql "$ROOT/approved/pa05/validation.sql"
  --database "$DB"
  --output "$RUN/private_ingestion_evidence"
  --approval-id CR-01-PA-05-APPROVED)
printf '%q ' "${cmd[@]}" > "$RUN/command_trace_PRIVATE.log"
printf '\n' >> "$RUN/command_trace_PRIVATE.log"
date -u +%FT%TZ > "$RUN/ingestion_started_utc.txt"
"${cmd[@]}" > "$RUN/ingestion_stdout.json" 2> "$RUN/ingestion_stderr_PRIVATE.log"
date -u +%FT%TZ > "$RUN/ingestion_finished_utc.txt"
"$PY" -B scripts/verify_inputs.py > "$RUN/input_hashes_after.txt"
shasum -a 256 -c SHA256SUMS.txt > "$RUN/package_postcheck.log"
cat "$RUN/ingestion_stdout.json"
