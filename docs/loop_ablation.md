# Loop ablation: does the evaluator loop help?

Question: does the agent-to-evaluator feedback loop (draft, findings, revise) improve the rows, measured by checks
the loop itself does not control?

## Setup

- Same code (commit `fe957d7`), same models (`AGENT_MODEL=gpt-6.1-terra`), same 69-request slice
  (`synthetic_data/v10/slice_requests.csv`: 14 picture-labelled cases, every case that funded nothing in run 2 or
  run 3, every case the gate listed as changed, peer, forecast and risk cases).
- ON: `AGENT_MAX_ROUNDS=2` (default). OFF: `AGENT_MAX_ROUNDS=1` (one draft, no feedback). Setting in
  `agent/settings.py`, not a per-case branch.
- The 37 worked samples were also run both ways.
- Run files: `synthetic_data/v10/slice_on.csv`, `slice_off.csv`, `samples_on.csv`, `samples_off.csv` (with traces).
  Copies with sha256 prefix are in `~/orchestrate-backups/`.

## Result on the slice (69 requests), independent measures

| measure (not produced by the loop) | OFF, 1 round | ON, 2 rounds |
|---|---:|---:|
| money-rule breaks (`evaluation/audit.py`, `core/rules.py`) | 0 | 0 |
| picture labels: blocked ads wrongly funded (`picture_labels.py`) | 4 | 2 |
| picture labels: fundable ads funded | 8 of 9 | 7 of 9 |
| requests that fund nothing | 10 | 14 |
| creative claims that cite nothing (`evaluation/replay.py`) | 19 | 0 |
| creative citations not in the cache (`replay.py`) | 7 | 5 |
| requests using a dispute | 13 | 11 |
| open performance findings in the kept draft | 52 | 46 |

Reading it plainly:

- Where the loop works best: citations (the model cites nothing in 19 requests with one round, in 0 with two)
  and blocked pictures (4 wrongly funded ads become 2).
- The cost: one more fundable ad is missed (8 of 9 becomes 7 of 9) and 4 more requests fund nothing (10 to 14).
  The picture finding makes the agent drop an ad it cannot show is compliant. Labels are by-eye and per ad, not per
  placement, so UNKNOWN how many of the 4 extra zero-fund rows are wrong.
- Money did not move: both arms have 0 rule breaks, because dollars come from the solver and the gate, not the loop.

## Result on the 37 samples

| measure | OFF | ON |
|---|---:|---:|
| dollar-exact allocations and unallocated | 37 of 37 | 37 of 37 |
| 25 development checks (rules, ads, amounts, unallocated, verdicts, comparisons) | 25/25 each | 25/25 each |
| open performance findings in the kept draft | 24 | 10 |

The samples cannot tell the arms apart on money. The loop only changes the text and evidence parts there.

## What the agent did with each finding (round 0 to round 1, `evaluation/loop_ablation.py`)

FIXED: the finding is gone in round 1. DELETED: it is gone because the item was removed from the plan. IGNORED:
still there in round 1 (the agent may have answered it with KEEP and a record ID).

Run 3, all 500 requests (before this session's feedback changes):

| finding | severity | first draft | fixed | deleted | ignored |
|---|---|---:|---:|---:|---:|
| citation | advice | 131 | 118 | 7 | 6 |
| citation | performance | 143 | 135 | 3 | 5 |
| claim | hard | 10 | 5 | 4 | 1 |
| comparison_supports_claim | hard | 55 | 55 | 0 | 0 |
| comparison_valid | hard | 4 | 0 | 0 | 4 |
| comparison_valid | performance | 18 | 0 | 0 | 18 |
| currency | performance | 1 | 1 | 0 | 0 |
| dispute_logged | advice | 139 | 0 | 0 | 139 |
| funded_worse | performance | 2 | 0 | 0 | 2 |
| rationale | advice | 3 | 3 | 0 | 0 |
| request_ask | advice | 124 | 31 | 0 | 93 |
| request_ask | performance | 46 | 8 | 0 | 38 |
| safety | advice | 132 | 115 | 0 | 17 |
| secondary_at_risk | performance | 120 | 0 | 0 | 120 |
| show_rule | advice | 1 | 0 | 0 | 1 |
| show_rule | performance | 18 | 7 | 0 | 11 |
| test_fit | performance | 7 | 0 | 0 | 7 |
| unallocated | performance | 13 | 0 | 0 | 13 |

Slice, ON arm (after the feedback changes of this session):

| finding | severity | first draft | fixed | deleted | ignored |
|---|---|---:|---:|---:|---:|
| citation | advice | 18 | 14 | 3 | 1 |
| citation | performance | 33 | 32 | 1 | 0 |
| claim | hard | 2 | 2 | 0 | 0 |
| comparison_supports_claim | hard | 23 | 23 | 0 | 0 |
| comparison_valid | hard | 2 | 0 | 0 | 2 |
| comparison_valid | performance | 9 | 0 | 0 | 9 |
| dispute_logged | advice | 10 | 0 | 0 | 10 |
| funded_worse | performance | 1 | 1 | 0 | 0 |
| rationale | advice | 2 | 2 | 0 | 0 |
| request_ask | advice | 30 | 27 | 0 | 3 |
| request_ask | performance | 5 | 5 | 0 | 0 |
| safety | advice | 11 | 9 | 0 | 2 |
| secondary_at_risk | performance | 16 | 10 | 0 | 6 |
| segment_data | performance | 4 | 0 | 0 | 4 |
| show_rule | performance | 15 | 6 | 0 | 9 |
| unallocated | performance | 9 | 1 | 0 | 8 |

What changed between the two tables (same finding types, different code):

- `request_ask` (performance): fixed 8 of 46 in run 3; 5 of 5 on the slice after the finding named the field.
- `request_ask` (advice): fixed 31 of 124 in run 3; 27 of 30 on the slice.
- `secondary_at_risk`: fixed 0 of 120 in run 3; 10 of 16 on the slice after the finding asked for the margin in the
  rationale.
- `comparison_valid` is never fixed (0 of 22 in run 3, 0 of 11 on the slice). This is by design: a completed but
  invalid comparison is still reported, and the agent answers with KEEP and the comparison ID. It is not a defect.
- `segment_data` (new): 4 of 4 were adopted by the agent but still showed as open, because the check looked for an
  exact segment ID; fixed in `7db5dc9` (an ID inside the reference counts). Not re-measured on a slice: UNKNOWN.

## Limits of this evidence

- One run per arm. The model is not deterministic; differences of one or two requests are inside the noise.
- The 14 picture labels are by-eye (Claude), per ad, not confirmed by Siva.
- 69 requests were chosen as hard ones, so the numbers do not describe all 500.
