#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
source scripts/mac_tools.sh
shasum -a 256 -c SHA256SUMS.txt >/dev/null
# Use installed Python 3.12; no software reinstallation.
if [[ -n "${PYTHON312:-}" ]]; then PY="$PYTHON312"
elif command -v python3.12 >/dev/null; then PY="$(command -v python3.12)"
elif [[ -x "$(brew --prefix python@3.12 2>/dev/null)/bin/python3.12" ]]; then PY="$(brew --prefix python@3.12)/bin/python3.12"
else echo "STOP: set PYTHON312 to the path of your installed Python 3.12 interpreter."; exit 1; fi
"$PY" -c 'import platform,sys; assert sys.version_info[:2]==(3,12) and platform.machine()=="arm64"; print(sys.version)'
mkdir -p private
{
  date -u +%FT%TZ; sw_vers; uname -m; brew --version
  "$PY" --version
  postgres --version
  psql --version
  createdb --version
  df -h .
} > private/environment_verification.txt
cat private/environment_verification.txt
# Create only missing isolated virtual environments. Install packages only if
# the required pinned distributions are missing. Never reinstall Homebrew/tools.
prepare_venv() {
  local dir="$1" req="$2"
  if [[ ! -e "$dir" ]]; then "$PY" -m venv "$dir"; fi
  [[ -x "$dir/bin/python" ]] || { echo "STOP: invalid venv $dir."; exit 1; }
  "$dir/bin/python" -c 'import sys,platform; assert sys.version_info[:2]==(3,12) and platform.machine()=="arm64"'
  if ! "$dir/bin/python" - "$req" <<'PY'
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
import sys
for line in Path(sys.argv[1]).read_text().splitlines():
    if not line.strip() or line.startswith("#"): continue
    name,pin=line.split("==")
    try: actual=version(name)
    except PackageNotFoundError: sys.exit(1)
    if actual!=pin: sys.exit(1)
PY
  then
    "$dir/bin/python" -m pip install --index-url https://pypi.org/simple --only-binary=:all: -r "$req" > "private/${dir#.}_dependency_install.log" 2>&1
  fi
  "$dir/bin/python" -m pip check
  "$dir/bin/python" -m pip freeze > "private/${dir#.}_dependencies.txt"
}
prepare_venv .venv-pa05 requirements.txt
# Reproduction dependencies are only needed if no exact private stage is supplied.
if [[ ! -f private/staging/analytical_records_PRIVATE.csv ]]; then
  prepare_venv .venv-pa04 requirements-reproduce-pa04.txt
fi
prepare_venv .venv-analytics requirements-analytics.txt
echo "Preflight passed. Private environment evidence recorded. Database connectivity checked after dedicated setup."
