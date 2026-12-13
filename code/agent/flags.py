"""One config module for every fix made after run 1. Each flag is on unless FLAG_<NAME>=0.

metric_rows is the one flag that is off unless FLAG_METRIC_ROWS=1.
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
    "advisor_on_fail",  # F9  historical name: the advisor runs on every round, whatever this says
    "secondary_guard",  # F10 funded option needs a confirmed secondary that meets the limit
    "safety_claims",  # F11 unsupported prize, price, health claims are hard findings
    "pending_and_as_of",  # F12 nothing after as_of reaches a model (incl. dated brief lines)
    "video_segments",  # F13 per-segment retention and CTA rate computed in code
    "metric_rows",  # F14 decision_metrics lists only pairs that affect the decision
    "request_asks",  # F15 the reader lists what the request asks for; unanswered asks are findings
)
OFF = {"0", "off", "false", "no"}
ON = {"1", "on", "true", "yes"}
# Off unless FLAG_<NAME>=1: the worked samples list a metric row for every result (270 of 270).
DEFAULT_OFF = ("metric_rows",)


def on(name: str) -> bool:
    if name not in NAMES:
        raise KeyError(name)
    value = os.environ.get(f"FLAG_{name.upper()}", "0" if name in DEFAULT_OFF else "1")
    return value.strip().lower() in ON or (
        name not in DEFAULT_OFF and value.strip().lower() not in OFF
    )
