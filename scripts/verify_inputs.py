"""Hash/size verification only; never reads records into memory or prints them."""
import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "private/raw/ChargePoint Data CY20Q4.csv"
STAGE = ROOT / "private/staging/analytical_records_PRIVATE.csv"
EXPECTED = {
    "raw": ("e65f5f5d3861cdd6bf3da2de97aabe590d7708e001db1532202eec52081ba82c", 85445823),
    "staging": ("f0f8b59bf3e58004bb604967ccb1af67dacf85e0b783e9bce8cc240e675a8486", 133307125),
}
def check(label, path):
    if not path.is_file():
        raise SystemExit(f"STOP: {label} file missing. See README.")
    with path.open("rb") as f:
        result = hashlib.file_digest(f, "sha256").hexdigest()
    size = path.stat().st_size
    digest, expected_size = EXPECTED[label]
    print(f"{label}: actual SHA-256={result}; bytes={size}")
    if (result, size) != (digest, expected_size):
        print(f"Expected SHA-256={digest}; bytes={expected_size}")
        raise SystemExit(f"STOP: {label} version mismatch; do not import, repair, or replace accepted hashes.")
    print(f"{label}: EXACT MATCH")
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--raw", type=Path, default=RAW)
    p.add_argument("--staging", type=Path, default=STAGE)
    p.add_argument("--raw-only", action="store_true")
    a = p.parse_args()
    check("raw", a.raw)
    if not a.raw_only: check("staging", a.staging)
if __name__ == "__main__":
    main()
