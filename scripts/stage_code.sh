#!/bin/sh
# Build code.zip from an allow-list, per SUBMISSION.md and PACKAGING.md.
# Usage: scripts/stage_code.sh [OUT_ZIP]   (default ../code.zip next to the checkout's submission-stage)
set -eu
cd "$(dirname "$0")/.."
ROOT=$(pwd)
OUT=${1:-"$ROOT/code.zip"}
STAGE="$ROOT/submission-stage"
rm -rf "$STAGE"
mkdir -p "$STAGE"
[ -f "$OUT" ] && mv "$OUT" "$OUT.old"

# Tracked files under code/, minus files that hold sample answers or local spend.
git ls-files code \
	| grep -v -e '^code/memory/case_index.json$' -e '^code/spend.jsonl$' -e '^code/\.env$' \
	| while read -r f; do
		mkdir -p "$STAGE/$(dirname "${f#code/}")"
		cp "$f" "$STAGE/${f#code/}"
	done

# Untracked but required: both reports and the scored, masked trace.
mkdir -p "$STAGE/evaluation" "$STAGE/traces"
cp code/evaluation/evaluation.md code/evaluation/usage_report.md "$STAGE/evaluation/"
cp code/traces/*.jsonl "$STAGE/traces/"

# Refuse to build if anything key-shaped, an email address, the home path or the git user's name is in the stage.
NAME=$(git config user.name || true)
if grep -rIlE 'sk-[A-Za-z0-9_-]{20,}|sk-lf-|pk-lf-|BEGIN [A-Z ]*PRIVATE KEY|/Users/[A-Za-z]+' "$STAGE"; then
	echo "stage holds a secret or a home path: not zipping" >&2
	exit 1
fi
# An email-shaped string other than the placeholder used by the report test.
if grep -rIhoE '[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z.]+' "$STAGE" | grep -v -e '^me@example\.com$' | grep -q .; then
	echo "stage holds an email address: not zipping" >&2
	exit 1
fi
if [ -n "$NAME" ] && grep -rIlF -e "$NAME" -e "$(printf %s "$NAME" | tr ' ' '-')" "$STAGE"; then
	echo "stage holds the git user name: not zipping" >&2
	exit 1
fi

(cd "$STAGE" && zip -qr "$OUT" .)
python3 -m zipfile -l "$OUT" | tail -n +2 | wc -l | xargs echo "files in zip:"
ls -la "$OUT"
