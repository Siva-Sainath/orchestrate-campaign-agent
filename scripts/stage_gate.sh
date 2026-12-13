#!/bin/sh
# Run between stages: every gate that can catch a regression, free (no model call).
# Usage: scripts/stage_gate.sh [BASELINE.csv]   (default: run 2, synthetic_data/v6/run2.csv)
# Prints one line per gate and exits 1 if any gate fails.
set -u
cd "$(dirname "$0")/.."
ROOT=$(pwd)
BASE=${1:-"$ROOT/synthetic_data/v6/run2.csv"}
TMP=${TMPDIR:-/tmp}/stage_gate.$$
mkdir -p "$TMP"
FAILS=0
gate() { # name, status
	if [ "$2" -eq 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; FAILS=$((FAILS + 1)); fi
}

./check >"$TMP/check.out" 2>&1
gate "./check (ruff, mypy, pytest, secret scan, dev samples) $(grep -Eo '[0-9]+ passed' "$TMP/check.out" | tail -1)" $?

SAMPLES=$(ls -t synthetic_data/v*/samples*.csv 2>/dev/null | grep -v '_off' | head -1)
if [ -f output.csv ]; then
	(cd code && PYTHONPATH=core:evaluation uv run -q python evaluation/regress.py ../output.csv "$BASE" \
		${SAMPLES:+--samples "../$SAMPLES"}) >"$TMP/regress.out" 2>&1
	status=$?
	grep -E '^(money|picture|samples|rows funding)' "$TMP/regress.out" | sed 's/^/      /'
	grep '^WORSE' "$TMP/regress.out" | sed 's/^/      /'
	gate "regression gate: output.csv against $(basename "$BASE")" $status

	sha=$(shasum -a 256 output.csv | cut -c1-64)
	found=1
	for f in "$HOME"/orchestrate-backups/*.csv; do
		[ "$(shasum -a 256 "$f" | cut -c1-64)" = "$sha" ] && found=0 && echo "      matches backup $(basename "$f")" && break
	done
	gate "output.csv is byte-identical to a file a run wrote" $found
else
	gate "output.csv present" 1
fi

if [ -f code.zip ]; then
	rm -rf "$TMP/zip" && mkdir -p "$TMP/zip" && (cd "$TMP/zip" && unzip -q "$ROOT/code.zip")
	! grep -rIlE 'sk-[A-Za-z0-9_-]{20,}|sk-lf-|pk-lf-|BEGIN [A-Z ]*PRIVATE KEY|/Users/[A-Za-z]+' "$TMP/zip" >/dev/null
	gate "code.zip holds no key or home path" $?
	n=$(grep -c '' "$TMP/zip/evaluation/evaluation.md" 2>/dev/null || echo 0)
	[ -f "$TMP/zip/README.md" ] && [ -f "$TMP/zip/main.py" ] && [ -f "$TMP/zip/uv.lock" ] && [ "$n" -gt 500 ]
	gate "code.zip has README, main.py, uv.lock and evaluation.md" $?
fi

rm -rf "$TMP"
echo "gates failed: $FAILS"
[ "$FAILS" -eq 0 ]
