---
name: verify-campaign-score
description: Check the allocator and the scoring benchmark. Use after changing anything in code/agent, code/core or code/evaluation/bench.py, and before trusting any score or comparing two architectures.
---

# Verify the allocator and the score

## Promises
1. The allocator never breaks a money rule, and leaves no money that a ranked option could legally take. Harm if broken: the client is overbilled or underspent.
2. The score tells plans apart: worked answers score 100, doing nothing scores near 0, breaking the budget does not beat doing nothing. Harm if broken: we pick the worse architecture.

## Run (from `code/`)
    export PYTHONPATH=evaluation:core:agent:.
    uv run python evaluation/verify_solver.py
    uv run python evaluation/verify_agent.py
    ../check

Both must end with exit 0; the first must report every deliberate break caught. `verify_agent.py` promises that no model answer, however hostile, produces an illegal plan or keeps an invented record.

## Score a configuration
    uv run python main.py --design graph --requests ../synthetic_data/dev_requests.csv --out PLANS.csv
    uv run python evaluation/scoreboard.py PLANS.csv "name, model, effort"

Runs append to `evaluation/scoreboard.tsv`. Repeat three times: a gap under about 2 points on 25 cases is noise. Use `--holdout "reason"` only for a final candidate. Every look is logged and makes the hidden set less hidden.

## Coverage and limits
| Checked | How |
|---|---|
| `agent/allocate.py` | every world of 3 budgets, 3 caps, 2 eligibility states, 3 limit states, every ranking of 4 pairs; independent room calculation |
| `evaluation/bench.py` | three anchor plans on the worked samples |
| `agent/` guardrails | hostile fake model answers over the 37 samples (not the `freehand` design) |

Not checked: how `agent/evidence.py` reads the database, ranking quality, all-or-nothing block bookings, forecasts, values written in the question, proposed tests, creative advice, written explanations.

## Mistakes this check has already let through
- A high sample score proved little: the 37 samples contain no question-stated shared cap, no value written in a limit note,
  no limit published before it takes effect and no blank placement cap. Always also run the stress test and the 500-case audit.
- A single run is not a result: repeats moved 2 to 6 points. Compare designs only on repeated runs with intervals.
- A fallback plan made weak designs look strong. Count "not decided" rows; never substitute a plan.
- Numbers were reported from stale run files. Recompute every reported figure from the file named in the report.

## Reading a failure
A printed world is a real counterexample: rebuild that `Case` and call `allocate`. If `room_left` in the verifier disagrees with a rule we changed on purpose, update both and say so. A "stale: update BREAKS" line means the source moved: fix the text in `BREAKS`, never delete the break.

Confirmed against the code on 2026-12-12 (the work is uncommitted; record a commit hash here at the first commit).
