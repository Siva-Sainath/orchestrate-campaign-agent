---
name: verify-money-rules
description: Use when changing code/evaluation/rules.py, data.py, or any code that allocates budget, applies caps, checks eligibility, or filters evidence by as_of.
---

# Verify the money rules

**Promise:** a plan that overspends, funds a blocked placement, or relies on evidence published
after the decision date is never accepted.

Run `./check` from the repo root (lint, format, types, tests, rule verification, sample score).
For rules only: `cd code && uv run python evaluation/verify_rules.py`.

## What it covers
- `rules.check` in every small scenario, per rule group (money, placements, evidence),
  against the spec written in `verify_rules.py`.
- Each entry in `BREAKS` is a deliberate bug that must be caught.
- All 37 sample plans must pass the rules.

## Not covered
- Combinations across rule groups, or numbers larger than the small bounds.
- `data.py` (reading the database) is only exercised by the sample run.
- Whether the chosen ads are the right ones. That is `main.py score`.
- `remaining_capacity` above 0 is not converted into a dollar limit (meaning not confirmed).

## The checker cannot see (keep this list current)
- Caps, prices or block terms written only in the question or in a limit's reason text.
- Whether a limit shown to the model is already in effect: test the evidence gate separately.
A pass here does not cover those.

## Reading a failure
`spec says False for Plan(...)` means the checker accepted a bad plan, or the reverse.
Compare both with `problem_statement.md`. Fix whichever is wrong; never loosen the spec to pass.
A `(stale)` break means rules.py text changed: update that entry in `BREAKS`.

## Coverage record
Covers `code/evaluation/rules.py`: `current_limit`, `_money`, `_placements`, `_evidence`, `check`.
Last confirmed: 2026-12-12, uncommitted working tree on base 44cc3a7.
