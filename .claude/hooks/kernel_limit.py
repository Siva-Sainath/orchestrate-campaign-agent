"""PreToolUse hook: cap Kernel calls so research cannot drain credits. Exit 2 blocks."""

import fcntl
import json
import sys
import time
from pathlib import Path

PER_HOUR, PER_DAY = 10, 30
LEDGER = Path(__file__).resolve().parents[1] / "kernel_usage.json"


def main() -> int:
    now = time.time()
    with LEDGER.open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        text = handle.read()
        calls = [t for t in json.loads(text or "[]") if now - t < 86400]
        hour = sum(now - t < 3600 for t in calls)
        if hour >= PER_HOUR or len(calls) >= PER_DAY:
            print(f"Kernel limit reached: {hour}/{PER_HOUR} this hour, "
                  f"{len(calls)}/{PER_DAY} today. Ask the user before raising it.", file=sys.stderr)
            return 2
        handle.seek(0)
        handle.truncate()
        json.dump(calls + [now], handle)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:  # unreadable ledger: block rather than allow
        print(f"Kernel limit check failed, blocking: {error}", file=sys.stderr)
        sys.exit(2)
