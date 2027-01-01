#!/bin/bash
# Dedicated cluster, no brew services and no TCP listener.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
ROOT=$(pwd -P)
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo "STOP: use native Apple Silicon macOS Terminal."; exit 1; }
shasum -a 256 -c SHA256SUMS.txt >/dev/null
.venv-pa05/bin/python -B scripts/verify_inputs.py
source scripts/mac_tools.sh
# Avoid inheriting a connection to any other PostgreSQL installation.
unset PGHOST PGHOSTADDR PGPORT PGUSER PGDATABASE PGPASSWORD PGPASSFILE PGSERVICE PGSERVICEFILE PGOPTIONS PGREQUIREAUTH
OS_USER=$(id -un)
[[ "$OS_USER" =~ ^[A-Za-z0-9_.-]+$ ]] || { echo "STOP: unusual macOS username; peer map needs review."; exit 1; }
BASE="$ROOT/private/postgres"
if [[ -e "$BASE" || -L "$BASE" ]]; then
  echo "STOP: private PostgreSQL setup path already exists. Do not overwrite/reinitialize." >&2
  exit 1
fi
mkdir -m 700 "$BASE"
SOCK=$(mktemp -d /tmp/chargeflow-pa05.XXXXXXXX)
chmod 700 "$SOCK"
CLUSTER="$BASE/data"
printf '%s\n' "$SOCK" > "$BASE/socket_path"
printf '%s\n' 55432 > "$BASE/port"
printf 'started_utc=%s\n' "$(date -u +%FT%TZ)" > "$BASE/setup_status.log"
trap 'rc=$?; printf "finished_utc=%s exit=%s\n" "$(date -u +%FT%TZ)" "$rc" >> "$BASE/setup_status.log"' EXIT
{
  printf 'initdb: dedicated cluster, UTF8, C locale, peer local auth, reject host auth.\n'
  postgres --version
  initdb -D "$CLUSTER" --username=pa05_admin --encoding=UTF8 --locale=C --auth-local=peer --auth-host=reject
  # The dedicated cluster is brand new: replace only its own two auth files.
  cat > "$CLUSTER/pg_hba.conf" <<'EOF'
# TYPE  DATABASE  USER            METHOD
local   all       pa05_admin      peer map=pa05_local
local   all       chargeflow_app  peer map=pa05_local
local   all       all             reject
host    all       all             0.0.0.0/0 reject
host    all       all             ::/0 reject
EOF
  printf 'pa05_local %s pa05_admin\npa05_local %s chargeflow_app\n' "$OS_USER" "$OS_USER" > "$CLUSTER/pg_ident.conf"
  cat >> "$CLUSTER/postgresql.conf" <<EOF

# CR-01-PA-05-MAC private instance
listen_addresses = ''
port = 55432
unix_socket_directories = '$SOCK'
unix_socket_permissions = 0700
EOF
  pg_ctl -D "$CLUSTER" -l "$BASE/server_PRIVATE.log" -w start
  psql -X -w -v ON_ERROR_STOP=1 -h "$SOCK" -p 55432 -U pa05_admin -d postgres \
    -c 'CREATE ROLE chargeflow_app LOGIN CREATEDB NOSUPERUSER NOCREATEROLE NOREPLICATION NOBYPASSRLS;'
  echo "Setup complete. The approved ingestion script creates the fresh analytical database after source validation."
} > "$BASE/setup_PRIVATE.log" 2>&1
actual=$(psql -X -w -qAt -v ON_ERROR_STOP=1 -h "$SOCK" -p 55432 -U chargeflow_app -d postgres \
  -c "SELECT current_user = 'chargeflow_app' AND NOT rolsuper AND rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls AND inet_server_addr() IS NULL AND current_setting('listen_addresses') = '' FROM pg_roles WHERE rolname=current_user")
[[ "$actual" == t ]] || { echo "STOP: app role/private socket verification failed."; exit 1; }
{
  echo "Role: chargeflow_app; login/createdb; non-superuser; no create-role, replication, bypass-RLS."
  echo "Local peer authentication mapped to current macOS account; no password and no TCP listener."
  echo "Port: 55432 (Unix socket only); socket mode 0700; cluster directory private."
  postgres --version
  psql --version
  psql -X -w -qAt -v ON_ERROR_STOP=1 -h "$SOCK" -p 55432 -U chargeflow_app -d postgres -c 'SELECT version()'
  echo "Private socket and non-superuser role check: PASS"
} > "$BASE/configuration_summary.txt"
cat "$BASE/configuration_summary.txt"
