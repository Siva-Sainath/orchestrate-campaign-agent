"""Entry point for the campaign agent."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "agent"), str(HERE / "core"), str(HERE)]

from run import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
