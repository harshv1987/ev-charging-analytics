#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
shasum -a 256 -c SHA256SUMS.txt >/dev/null
mkdir -p private/raw
target="private/raw/ChargePoint Data CY20Q4.csv"
if [[ -e "$target" || -L "$target" ]]; then
  echo "STOP: raw file exists. Verify it; do not overwrite." >&2
  exit 1
fi
tmp=$(mktemp "private/raw/palo-alto-download.XXXXXXXX")
echo "Downloading from the previously verified official City URL (HTTPS only)."
curl --fail --location --proto '=https' --proto-redir '=https' --output "$tmp" \
  'https://data.paloalto.gov/datasets/194693-electric-vehicle-charging-station-usage-july-2011-dec-2020.download/'
.venv-pa05/bin/python -B scripts/verify_inputs.py --raw "$tmp" --raw-only
# Link only if the target does not exist; never overwrite.
ln "$tmp" "$target"
rm "$tmp"
chmod 400 "$target"
echo "Verified exact authentic CSV saved privately."
