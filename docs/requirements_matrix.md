# Requirements matrix (Block 0, written 2026-12-13 before any change; status = state at commit 238ebba)

Status: MET = code enforces it and a test covers it. PARTIAL = done by the model or only partly checked. MISSING = nothing does it.
Code refs are `code/` paths, line numbers from the tree at 238ebba. "Check" is the evaluator check id in `agent/checks.py`.

| id | quote | code | test | evaluator check | status |
|---|---|---|---|---|---|
| R01 | "Build tools to retrieve the client's brief, query performance, and inspect creative details" (problem_statement) | `agent/tools.py:77-125` six typed tools | `tests/test_agent.py`, `tests/test_harness.py` | evidence_retrieved `checks.py:47` | MET |
| R02 | "Where a comparison is relevant, use the available results or propose what to test next" | `tools.py:216` check_ab_validity; submit_plan comparisons | `tests/test_harness.py` | comparison_supports_claim `checks.py:91` | PARTIAL (validity is reported, never judged) |
| R03 | "Evaluator... Check what evidence it retrieved, whether its comparisons support its claims, and whether the final decision stayed within the client's limits" | `harness.py:142-196`, `checks.py:198` | `tests/test_harness.py`, `tests/test_agent.py` | all five | PARTIAL (notes, language, cost not checked) |
| R04 | "Join the delivery report to the ad catalog using ad_id... Use each delivery ID to match the ad with its own performance reports" | `evidence.py:60-100` | `tests/test_data.py` | within_limits | MET |
| R05 | "ad_source identifies campaign and peer ads" (peers are benchmarks only) | `evidence.py:67-68` drops peers from results | `tests/test_data.py` | within_limits (ad must be a client ad, `rules.py:_placements`) | MET |
| R06 | "Use delivery dimensions to decide where to invest" | `rules.py:84-86` eligible only; scope fields not read | `tests/test_money.py` | within_limits | PARTIAL (country, language, audience never read by code) |
| R07 | "Inspect the text, image, or video when a creative detail could affect what you fund or test" | `tools.py:186` read_creative from cache | `tests/test_agent.py` | evidence_retrieved (read before advising) | PARTIAL (cached lossy summary; 78 of 213 notes hit the 150-word cap) |
| R08 | "Judge both kinds of comparison against the client's primary metric and secondary limit" | `metrics.py`, `verify.py:20-24` | `tests/test_money.py`, `tests/test_verify.py` | within_limits | MET |
| R09 | "Use an A/B comparison that holds the audience, placement, and offer fixed" | `tools.py:258-262` flags same_placement, same_ad, same_day only | none | none | PARTIAL |
| R10 | "Give a specific element credit only when the comparison isolates it" | `tools.py:263` text note only | none | advisor only | PARTIAL |
| R11 | "For a language comparison, check both the language of the ad copy and the audience's language setting" | not read (`scope.language` unused, `core/data.py`) | none | none | MISSING |
| R12 | "When the dataset includes a completed comparison, use both arms to explain what changed, how the two metrics moved..." | model writes finding | `tests/test_harness.py` | comparison_supports_claim (finding present) | PARTIAL |
| R13 | "recommend a future A/B test. State what you'd compare, what you'd hold fixed, and which result... would change the plan" | `models.py:107-120` `decision_rule`; soft check `checks.py:121` | `tests/test_harness.py` | comparison_supports_claim | PARTIAL (soft only) |
| R14 | "Base today's allocation on the evidence available by as_of" | `evidence.py:29-39`, `rules.py:51-58`, `evidence.py:151` brief has no gate | `tests/test_gate.py` | within_limits (cited ids <= as_of) | PARTIAL (brief not date-gated) |
| R15 | "When the request gives test prices, add the cost of both arms and any one-time fees" | model types `estimated_cost_usd` (`models.py:107-120`) | none | none | MISSING in code (model-typed) |
| R16 | "Compare that estimate to the budget left after the rollout you recommend" | model types `available_for_test_usd`, `fits_budget` | none | none | MISSING in code |
| R17 | "If the request gives a date for using the result, include the time needed for both delivery and reporting" | `decision_deadline` ignored by code (`architecture.md` 2b) | none | none | MISSING |
| R18 | "`unallocated_budget_usd` is calculated from the rollout allocations alone" | `harness.py:105` | `tests/test_money.py` | within_limits budget sum | MET |
| R19 | "cite the exact timestamp, image detail, or line of copy" | model free text `reference`, `source_id` | none | none | MISSING in code |
| R20 | "Video segment timestamps are measured from the start of the linked original video. When the request depends on which portion played, include the window's bounds" | raw rows only in read_creative (`tools.py:204-212`); no retention or CTA rate | none | none | MISSING |
| R21 | "Use supplied peer performance as a benchmark only when the goal, audience, and measurement window are comparable" | peers dropped, never shown | none | none | PARTIAL (safe, but peers unused) |
| R22 | "When a request asks for a new creative, give the client a brief... image or video scene, headline or copy, and call to action" | model writes; no check that the request asked | none | none | PARTIAL |
| R23 | "Write one plan per row" / 500 data rows, one per case_id (README, SUBMISSION) | `run.py:101-104`, `plan.py:write` | `tests/test_run.py` | writer check | MET |
| R24 | header exactly as contract | `plan.py:12-21` COLUMNS | `tests/test_run.py` | `./check` scores sample_output | MET |
| R25 | UTF-8, LF, compact single-line JSON (SUBMISSION) | `plan.py:write` lineterminator "\n", `_dump` separators | `tests/test_run.py` | none | MET |
| R26 | each `_json` cell an array of objects; `[]` when empty | `plan.py:128-131` | `tests/test_run.py` | writer | MET |
| R27 | "Pending counts use JSON null. Confirmed zero counts use numeric 0" | `metrics.py:_round`, `evidence.py:gated` | `tests/test_gate.py` | within_limits | MET |
| R28 | `output.csv` at repository root, via `python3 code/main.py` (README) | `run.py` needs `--requests --out --bucket`; run 1 wrote synthetic_data/v5 | `tests/test_main.py` (old flags) | none | MISSING (fixed in Block 1) |
| R29 | "decision_metrics_json: each ad and placement that affects your decision" | one row for every result (`harness.py:107`) | none | none | PARTIAL |
| R30 | decision metric statuses incl. `partial_window`, `projected` | `metrics.py:_status` never gives partial_window; `window_days` unread | none | none | PARTIAL |
| R31 | secondary limit: `meets_limit` true/false/null, operator, limit | `metrics.py:64-71`, `verify.py:20-24` | `tests/test_verify.py` | within_limits | MET |
| R32 | "Check the client's primary metric, secondary limit, and remaining budget" (AGENTS) | `verify.py:unproven`, `rules.py:_evidence` | `tests/test_verify.py`, `tests/test_money.py` | within_limits | MET |
| R33 | eligible markets, audiences, channels (AGENTS) | `rules.py:_placements` eligible flag only | `tests/test_money.py` | within_limits | PARTIAL (eligible flag, not audience text) |
| R34 | "Cite the records behind each claim" (AGENTS); evidence_refs `source_id` + `detail` | `rules.py:101-108`, `tools.py:350` ids exist and are dated <= as_of | `tests/test_gate.py` | within_limits | PARTIAL (existence, not support) |
| R35 | `evaluation/evaluation.md`: one verdict per scored case_id with reason and steps | 0 bytes at 238ebba | none | none | MISSING (Block 1) |
| R36 | `evaluation/usage_report.md`: providers, models, calls, input/output tokens, totals, per-request averages, cost | 0 bytes at 238ebba | none | none | MISSING (Block 1) |
| R37 | scored agent traces in code.zip | trace written beside output (`run.py:67`); not in code/ | none | none | MISSING (Block 1) |
| R38 | README with setup, one command, how comparisons used, how evaluator reviews, costs and nondeterminism (SUBMISSION) | `code/README.md` documents old flags | none | none | MISSING (Block 1) |
| R39 | keys, `.env` out of archive; `.env.example` empty values (PACKAGING) | `./check` scan, `.gitignore` | `./check` | none | PARTIAL (PACKAGING OPEN item) |
| R40 | generated by the run, never hand-patched (SUBMISSION) | writer only; `run.py` | `tests/test_no_fallback.py` | none | MET |
| R41 | one `log.txt` entry per turn (AGENTS) | `log.txt` | none | none | MET (manual) |
| R42 | notes: "Artwork showing another store address is excluded", "setup modal", per-unit sign-offs in `ad_limits.reason` | reader only (`form.py:79-86`), no "must show" kind | `tests/test_reader_notes.py` | none | PARTIAL (F1-F3) |
| R43 | "Leave unsupported spending unallocated and explain what would change the plan" | solver leaves unfunded money; rationale model-written | `tests/test_solver.py` | rationale `checks.py:134` | PARTIAL |

## Questions answered from code

1. **Is the secondary limit enforced?** Yes. A funded pair must have a secondary value that meets the operator and limit, or the verifier says "not proven to pass" (`agent/verify.py:26-31`, called from `verify.py:88`). The writer also rejects a funded pair whose own metric row says `meets_limit false`, or a wrong verdict (`core/rules.py:109-118`). A pending or zero-denominator secondary counts as not proven, so it is not funded (`allot.py:why_not`, first branch). Not enforced: a window that is only partly complete (`window_days` is never read).
2. **Does the data record pre-as_of committed spend, and is it taken off the budget?** No field does. `marketing_requests.budget_usd` is the amount to place ("the next $145"); `delivery_report.spend_usd` is past spend of ads already run, and `ad_limits.max_spend_usd`/`remaining_capacity` are per-ad limits, not commitments against the budget. Code subtracts nothing (budget is `core/data.py:80`, solver budget `tools.py:plan_allocation`). Whether any request text states committed spend: UNKNOWN (only the reader could see it; no limit kind exists for it).
3. **Is non-USD money detected?** Only by a model. `CreativeFields.currencies` (`models.py:171`) is filled by the vision model offline and shown by `read_creative`. No code reads it, no check compares it, and request money is assumed USD.
4. **Which reader limit types does code enforce?** `shared_cap`, `placement_cap`, `block_price`, `max_placements`, `exclude`, `value_per_outcome` (`form.py:19-21`). Checked after the fact in `verify.py:_broken` for exclude, max_placements, shared_cap, placement_cap, block_price; `value_per_outcome` only feeds the ranking (`allot.py:_gain`, `metrics.py:stated_values`). All are checked against the form **after** the agent's disputes (`checks.py:201`). No kind for "creative must or must not show X".

## Other things we missed (not in the plan)

- `ad_limits.reason` text for a unit can be about a different unit ("Cross-check this unit against the same placement sign-off", 12 rows of 792).
- The brief is not date-gated (`evidence.py:151`); a dated revision in a brief would leak. Checked in F12.
- `.gitignore` already has `/output.csv`; `synthetic_data/` and `log.txt` are also ignored, so run-1 traces and the log are untracked (the log must still be shipped in chat_transcript.zip).
- `dataset/output.csv` in the working tree holds run-1 rows instead of the blank header (git shows it modified). It must be restored.
- `PACKAGING.md`: the unpacked zip cannot find the dataset (`core/data.py:ROOT`); README says archive `code/` contents, so `ROOT` two folders up breaks. Not changed here (restructure gate), listed for Siva.
- PACKAGING OPEN: `.env.example` has values for LANGFUSE_HOST and model names.
- Vision notes do not record which model wrote them (UNKNOWN) and `media_notes.json` is keyed by ad_id only, so a model change would not refresh it.
