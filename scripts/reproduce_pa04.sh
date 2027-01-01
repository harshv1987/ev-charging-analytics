#!/bin/bash
# Optional private reproduction of the already-approved cleaning, not a new audit.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
shasum -a 256 -c SHA256SUMS.txt >/dev/null
.venv-pa04/bin/python -B scripts/verify_inputs.py --raw-only
.venv-pa04/bin/python -B - <<'PY'
from importlib.metadata import version
from pathlib import Path
import sys
if sys.version_info[:2] != (3,12):
    raise SystemExit("STOP: use Python 3.12.")
for line in Path("requirements-reproduce-pa04.txt").read_text().splitlines():
    if not line.strip() or line.startswith("#"): continue
    name, pin = line.split("==")
    if version(name) != pin: raise SystemExit("STOP: dependency mismatch: " + name)
PY
stage=private/staging/analytical_records_PRIVATE.csv
if [[ -e "$stage" || -L "$stage" ]]; then
  echo "STOP: staging already exists; verify it instead of replacing." >&2
  exit 1
fi
mkdir -p private/reproduction private/staging
RUN=$(mktemp -d "private/reproduction/pa04.XXXXXXXX")
echo "Private reproduction evidence: $RUN"
.venv-pa04/bin/python --version > "$RUN/dependency_versions.txt"
.venv-pa04/bin/python -m pip freeze >> "$RUN/dependency_versions.txt"
date -u +%FT%TZ > "$RUN/started_utc.txt"
# The original PA-04 command used its platform's normal timezone lookup.
# Do not inherit the PA-05-specific PYTHONTZPATH override.
unset PYTHONTZPATH
.venv-pa04/bin/python -B approved/pa04/proposed_clean_palo_alto.py \
  'private/raw/ChargePoint Data CY20Q4.csv' \
  --helper approved/pa04/proposed_read_only_audit.py \
  --provenance provenance/Palo_Alto_Dataset_Provenance_Manifest.json \
  --pa03 evidence/pa03/accepted_pa03.json \
  --output "$RUN/private_output" --approval-id CR-01-PA-04-APPROVED \
  > "$RUN/cleaning_stdout.json" 2> "$RUN/cleaning_stderr_PRIVATE.log"
date -u +%FT%TZ > "$RUN/finished_utc.txt"
# A platform difference means STOP. Do not change the accepted baseline.
.venv-pa04/bin/python -B scripts/verify_inputs.py --staging "$RUN/private_output/analytical_records_PRIVATE.csv"
for f in cleaning_report.json data_dictionary.csv metric_exclusion_counts.csv validation_tests.json; do
  if ! cmp -s "evidence/pa04/$f" "$RUN/private_output/$f"; then
    echo "STOP: regenerated PA-04 evidence differs: $f. Preserve the run; request review." >&2
    exit 1
  fi
done
ln "$RUN/private_output/analytical_records_PRIVATE.csv" "$stage"
chmod 400 "$stage"
echo "Byte-identical accepted staging and evidence reproduced. Ready for PA-05."
