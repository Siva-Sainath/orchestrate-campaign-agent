# Run 2 versus run 1

Run 1: `synthetic_data/v5/run1.csv`, agent gpt-6.2-sol, advisor gpt-6-luna, 3 rounds, sha256 `0971e07d...` (backup
`~/orchestrate-backups/output_run1_2026-12-13_0535IST.csv`).
Run 2: `output.csv` (repo root, not committed), agent gpt-6.1-terra via `AGENT_MODEL`, reader and advisor gpt-6-luna,
2 rounds, started by `python3 code/main.py` with no flags (plus `--fresh`, which only cleared an empty checkpoint),
sha256 `0e06095ba69c2e254d2d5d33d6d5a908b6938e3d33bdfa16cafdba9c96193d01`, backup
`~/orchestrate-backups/output_run2_2026-12-13_0930IST.csv`. Trace sha256 `ee9d2220d22668c...` (`code/traces/`).
All 15 fixes on except F14 (see open decisions). Counts below come from `code/evaluation/replay.py`,
`compare_runs.py`, `evaluate.py` and `report.py`.

## Schema check on the written file (before and after the run)

| check | result |
|---|---|
| header equals `dataset/output.csv` header, same order | yes (python comparison) |
| 500 data rows, order equals `marketing_requests.csv` | yes |
| every `_json` cell a JSON array | yes (500 of 500) |
| allocations + unallocated = budget, whole dollars | 0 rows off |
| line endings | LF only |
| object keys in run 2 not in `sample_output.csv` (all five columns, nested primary/secondary/scope) | none (empty diff, `replay.py`) |
| row model (`agent/rowmodel.py`, strict, extra keys forbidden) accepts all 37 worked samples | yes (`tests/test_fixes.py`); the writer in `run.py` refuses to write any row it rejects (`tests/test_run.py`) |

`fits_deadline` appeared in run 1 comparisons and is listed in `dataset/output_json.md`; run 2 adds no key beyond the samples.

## Scores

| measure | run 1 / baseline | run 2 |
|---|---|---|
| 37 samples dollar-exact (allocations and unallocated) | 37 of 37 (`samples2.csv`) | 37 of 37 (`synthetic_data/v6/samples.csv`, run in bucket run2) |
| samples dev layers (rules, ads, amounts, unallocated, verdicts, comparisons) | 25 of 25 each | 25 of 25 each |
| samples L1 (all 37 cases, evaluate.py) | 0.9651 (baseline rerun) | 0.9670 |
| L2 label-free on 500 | 0.9510 (rules 0.974, metrics 0.9975, claims 0.832) | 0.9593 (rules 0.996, metrics 0.9975, claims 0.844) |
| rule breaks (`with_violations`) | 13 | 2 (see note) |
| held-out 12 of the samples | 96.9 (earlier report) | covered by the 37 of 37 dollar-exact and L1 above; no separate peek was taken |

Note: the 2 rows (case_426, case_459) are replay artifacts: the agent disputed a misread test price (`block_price` and
`max_placements` read from a note) which code allows and logs; the replay judges the reader's form without that
dispute. No funded row breaks a rule in `core/rules.py` (0 rows broken at the writer).

## Contradiction counts (`replay.py`, cases of 500)

| contradiction | run 1 | run 2 |
|---|---:|---:|
| funded although a note or the request excluded it | 8 (case_52, case_93, case_236) | 0 |
| funded but code says not fundable | 8 | 0 |
| null test cost with fits_budget false | 91 | 0 |
| analyzed comparison with wrong id or arms typed as text (final rows) | 0 | 0 |
| row does not fit the typed row model | 98 | 0 |
| funded without a proven second metric | 0 | 0 |
| stated limit broken | 13 | 2 (allowed disputes, see note) |
| creative recommendation citing nothing | 1 | 7 |
| creative citation text not in the cache (advice only) | 99 | 9 |
| analyzed comparison that code calls invalid | 22 | 22 (reported with the verdict as an open performance finding; credited only when a recommendation cites it, which is a hard finding: 0 survive) |
| funded ad whose copy shows non-USD prices | 28 | 28 (flagged as a performance finding when the plan is silent) |
| cases using a dispute | 291 | 179 (each logged as its own advice finding) |

"Every contradiction count must be 0" holds for the first six rows. It does not hold for: citing nothing (7, performance
finding left open after the agent KEPT its choice), invalid analyzed comparisons (22) and non-USD prices (28). These
are performance findings by design, not blocks.

## Rows whose allocation changed

21 of 500 rows differ from run 1; 20 of them leave more money unallocated (+$2,518 in total; 172 rows now have money
left, was 153). Top reasons (`compare_runs.py`, first hard finding in the trace):
- 8 rows: a picture rule broke on the image or frames (show_rule): case_126, case_257, case_276, case_435, case_536, case_610, case_627, case_303.
- 6 rows: an earlier round had a comparison-id finding and the agent re-planned: case_127, case_246, case_376, case_393, case_539, case_588.
- 7 rows: the agent's own choice with no hard finding: case_75, case_115, case_157, case_242, case_293 and two more.

The picture checks have not been validated for accuracy (T1b not done). Several look doubtful: case_257 ("requires the
shipped creative to use Battle Royale first-session explainer" judged on the artwork only), case_276 and case_610
(requirements phrased about the message or product, not purely about what is pictured). Their money is idle in run 2.
Verified by me looking at the pixels: case_52/case_457 (address sits in the bottom 14%, so the top-76% crop is clean;
run 2 funds ad_71 and ad_167 with the crop) and case_627 (the "New automation" setup modal is on screen at 3.8 s).

## Cost, time, rounds, loop

| | run 1 | run 2 |
|---|---|---|
| cost of the run (trace) | $18.63 | $7.50 ($7.64 with the one-off creative reading) |
| bucket run2 total spent (this whole task: 37 samples twice, 10-case check, one aborted start, final) | | $9.80 of $40 |
| other buckets this task | | bakeoff +$0.23 (smoke tests, picture questions are inside the run) |
| wall time (500 cases, 4 workers) | 38 min on 6 workers | 81 min |
| rounds used | 1 to 3 | 1 round: 36 cases; 2 rounds: 464 |
| advisor coverage | 400 of 500 (100 failing drafts never advised) | 500 of 500 |
| findings, round 0 (hard / performance / advice) | | 69 / 348 / 569 |
| findings, round 1 | | 30 / 281 / 295 |
| round-0 findings resolved by the kept draft vs still open | | 235 resolved, 182 still open (the agent KEPT with a record id) |
| kept draft was round 0 / round 1 / conservative plan | | 223 / 274 / 3 |

Loop gain on the 37 samples (`compare_runs.py --samples`): first draft dollar-exact 37 of 37, final 37 of 37, so the loop
changes no dollars there (no gain, no harm). Findings: 10 resolved, 15 still open at the kept draft. The gain from the
loop on money is therefore UNKNOWN beyond the samples; on the 500 it removed the 8 note-excluded fundings and the 91
invalid fit flags, mostly by code (computed fields, disputes refused) rather than by revision.

## Verdict table (`code/evaluation/evaluation.md`)

PASS 332, PASS-OPEN 165, PASS-CONSERVATIVE 3 (case_237, case_393, case_539: both rounds left a hard finding, the
agent's conservative plan passed; nothing funded), FAIL 0.

## Open decisions for Siva

1. F14 shipped off (the samples list every result; on, `limit_verdicts` fell 25/25 to 3/25).
2. Picture-rule accuracy unproven; 8 rows now leave $1,100+ idle on the strength of a model's reading. Safer alternative: run the
   picture check as advice only until T1b labels exist. A second full run costs about $7.5 and 81 minutes.
3. Reader sometimes records caption or placement-delivery rules as picture rules (case_638 "display only the top 76%").
4. Citation rule: text not found in the cache is advice only.
