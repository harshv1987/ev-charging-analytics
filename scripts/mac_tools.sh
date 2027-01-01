#!/bin/bash
# Source only; never installs packages. Accept existing native PostgreSQL bins.
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo "STOP: run on native Apple Silicon macOS." >&2; return 1; }
command -v brew >/dev/null || { echo "STOP: Homebrew not on PATH. See README." >&2; return 1; }
if [[ -n "${PG_BIN_DIR:-}" ]]; then
  BINDIR="$PG_BIN_DIR"
elif [[ -x "$(brew --prefix postgresql@17 2>/dev/null)/bin/postgres" ]]; then
  BINDIR="$(brew --prefix postgresql@17)/bin"
elif command -v pg_config >/dev/null && [[ -x "$(pg_config --bindir)/postgres" ]]; then
  BINDIR="$(pg_config --bindir)"
else
  echo 'STOP: set PG_BIN_DIR to the bin directory of your existing full PostgreSQL installation.' >&2
  return 1
fi
for exe in initdb pg_ctl psql createdb postgres; do
  [[ -x "$BINDIR/$exe" ]] || { echo "STOP: missing PostgreSQL executable $exe, check PG_BIN_DIR." >&2; return 1; }
done
major=$("$BINDIR/postgres" --version | sed -E 's/.*PostgreSQL\) ([0-9]+).*/\1/')
case "$major" in 15|16|17|18) ;; *) echo "STOP: use an existing PostgreSQL 15–18 distribution or request compatibility review." >&2; return 1;; esac
for exe in initdb pg_ctl psql createdb; do
  [[ "$("$BINDIR/$exe" --version | sed -E 's/.*PostgreSQL\) ([0-9]+).*/\1/')" == "$major" ]] || { echo "STOP: mismatched PostgreSQL client/server versions." >&2; return 1; }
done
export PATH="$BINDIR:$PATH"
export PG_BIN_DIR="$BINDIR"
