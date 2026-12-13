"""One config module for every Block 2 fix. Each flag defaults to on; FLAG_<NAME>=0 turns it off.

Turning a flag off restores the run-1 behaviour of that fix, so each can be ablated alone.
"""

from __future__ import annotations

import os

NAMES = (
    "newest_notes",  # F1  the reader sees only the newest note per ad and placement
    "must_show_limit",  # F2  "creative must or must not show X" is a limit, checked on the image
    "no_exclusion_disputes",  # F3  note and brief exclusions cannot be disputed
    "pre_dispute_check",  # F4  within_limits judges the reader's form, not the disputed one
    "writer_limits",  # F5  the writer re-checks stated limits and the row shape
    "comparison_rejects",  # F6  an invalid comparison cannot be credited
    "citation_check",  # F7  a creative claim must cite something in the cache
    "computed_test_fields",  # F8  test cost, budget left, fits_budget, fits_deadline from code
    "advisor_on_fail",  # F9  the advisor runs on every round
    "secondary_guard",  # F10 funded option needs a confirmed secondary that meets the limit
    "safety_claims",  # F11 unsupported prize, price, health claims are hard findings
    "pending_and_as_of",  # F12 nothing after as_of reaches a model (incl. dated brief lines)
    "video_segments",  # F13 per-segment retention and CTA rate computed in code
    "metric_rows",  # F14 decision_metrics lists only pairs that affect the decision
    "request_asks",  # F15 the reader lists what the request asks for; unanswered asks are findings
)
OFF = {"0", "off", "false", "no"}


def on(name: str) -> bool:
    if name not in NAMES:
        raise KeyError(name)
    return os.environ.get(f"FLAG_{name.upper()}", "1").strip().lower() not in OFF
