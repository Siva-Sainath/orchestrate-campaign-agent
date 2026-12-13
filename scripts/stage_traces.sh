#!/bin/sh
# Stage coding-agent traces, mask personal data, scan, and build agent-trace.zip then chat_transcript.zip.
# Run it AFTER the coding session has closed, so the final messages are in the trace.
# Usage: scripts/stage_traces.sh
# Masks: every email address, the full name from `git config user.name`, $HOME, the host name,
# key-shaped strings. Refuses to zip if any of them is still found in a staged copy or in log.txt.
set -eu
cd "$(dirname "$0")/.."
ROOT=$(pwd)
CLAUDE="$HOME/.claude/projects/-Users-$(basename "$HOME")"
AGY="$HOME/.gemini/antigravity-cli/brain/9894a20e-d651-4586-8f64-19b19249c445/.system_generated/logs/transcript.jsonl"
SESSIONS="34ce87d7-8873-4580-8929-03817c98595e a4887a7d-7803-40f5-9555-77f12420e33d"

rm -rf "$ROOT/agent-trace" "$ROOT/agent-trace.zip" "$ROOT/chat_transcript.zip" "$ROOT/.stage-log.txt"
mkdir -p "$ROOT/agent-trace/claude-code" "$ROOT/agent-trace/antigravity"
for s in $SESSIONS; do
	[ -f "$CLAUDE/$s.jsonl" ] && cp "$CLAUDE/$s.jsonl" "$ROOT/agent-trace/claude-code/"
	[ -d "$CLAUDE/$s" ] && cp -R "$CLAUDE/$s" "$ROOT/agent-trace/claude-code/$s"
done
[ -f "$AGY" ] && cp "$AGY" "$ROOT/agent-trace/antigravity/transcript.jsonl"
cp log.txt "$ROOT/.stage-log.txt"

NAME=$(git config user.name || true)
HOST=$(hostname)
HOST_SHORT=$(hostname -s)
export NAME HOST HOST_SHORT HOME ROOT
python3 - <<'PY'
import os, re
from pathlib import Path

root = Path(os.environ["ROOT"])
files = [p for p in (root / "agent-trace").rglob("*") if p.is_file()] + [root / ".stage-log.txt"]
literal = [os.environ["HOME"], os.environ["NAME"], os.environ["HOST"], os.environ["HOST_SHORT"]]
name = os.environ["NAME"]
literal += [name.replace(" ", "-"), name.replace(" ", "")]
tokens = [t for t in name.split() if len(t) >= 4]  # each part of the name, in any case
literal = sorted({x for x in literal if len(x) > 2}, key=len, reverse=True)
patterns = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}|sk-lf-[A-Za-z0-9-]+|pk-lf-[A-Za-z0-9-]+"), "[key]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "[key]"),
]
dropped: list[str] = []
counts = {"email": 0, "name": 0, "home": 0, "host": 0, "key": 0}
for path in files:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        path.unlink()  # a binary attachment cannot be masked, so it is left out
        dropped.append(path.name)
        continue
    for pattern, tag in patterns:
        text, n = pattern.subn(tag, text)
        counts["key" if tag == "[key]" else "email"] += n
    for lit in literal:
        text, n = text.replace(lit, "[masked]"), text.count(lit)
        counts["home" if lit == os.environ["HOME"] else "name" if name in lit else "host"] += n
    for token in tokens:
        text, n = re.subn(re.escape(token), "[masked]", text, flags=re.IGNORECASE)
        counts["name"] += n
    path.write_text(text, encoding="utf-8")
print("masked:", counts, "| binary files left out:", dropped)
files = [p for p in files if p.exists()]
leaks = []
for path in files:
    text = path.read_text(encoding="utf-8", errors="ignore")
    for pattern, _ in patterns:
        if pattern.search(text):
            leaks.append((str(path), pattern.pattern[:20]))
    for lit in literal:
        if lit in text:
            leaks.append((str(path), "literal"))
    for token in tokens:
        if token.lower() in text.lower():
            leaks.append((str(path), "name part"))
if leaks:
    raise SystemExit(f"refusing to zip, still found in: {leaks[:5]}")
PY

(cd "$ROOT" && python3 -m zipfile -c agent-trace.zip agent-trace)
cp "$ROOT/.stage-log.txt" "$ROOT/.log.masked"
mkdir -p "$ROOT/.chat" && cp "$ROOT/.stage-log.txt" "$ROOT/.chat/log.txt" && cp agent-trace.zip "$ROOT/.chat/"
(cd "$ROOT/.chat" && python3 -m zipfile -c "$ROOT/chat_transcript.zip" log.txt agent-trace.zip)
rm -rf "$ROOT/.chat" "$ROOT/.log.masked" "$ROOT/.stage-log.txt"
python3 -m zipfile -l "$ROOT/chat_transcript.zip"
ls -la "$ROOT/agent-trace.zip" "$ROOT/chat_transcript.zip"
