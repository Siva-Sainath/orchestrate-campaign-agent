# Architecture as it is in the code (2026-12-13, commit 238ebba plus uncommitted docs)

Drawn from the code, not the plan. Diagram: [architecture.tldraw](architecture.tldraw), export
[architecture.png](architecture.png). The tldraw app only creates `.tldraw` files, not `.tldr`.

Colour key in the diagram: violet = a model decides, light violet = a tool the agent calls, blue = code
computes, orange = code checks, grey = data, green = written files, red = required but missing.

## The flow in eight lines

1. `main.py` → `agent/run.py`: one thread per case (default 4 workers, `run.py:60`), checkpoint per finished case.
2. Data layer cuts every record at `as_of` (`agent/evidence.py`, `core/data.py`, `core/rules.py`).
3. Limit reader: gpt-6-luna reads the question, brief and every note in effect, twice (`agent/form.py:134-160`).
4. Agent: gpt-6.2-sol with six typed tools (`agent/tools.py`), system prompt `agent/prompts.py:37`.
5. Money: `plan_allocation` → `agent/allot.py` → `agent/solver.py` (SciPy integer program). The model never types a dollar.
6. Evaluator: five code checks (`agent/checks.py`) + an advisor model (`agent/recommender.py`), max 3 rounds, keep best (`agent/harness.py:142-196`).
7. Writer: `core/rules.py` check on every row, refuses to write if any fails (`agent/run.py:106-110`), then `agent/plan.py:127`.
8. Creative fields are read once, in separate offline runs (`agent/media.py`, `agent/creative_fields.py`), and only looked up during a case.

## 1. Data layer and the as_of filter

| Source | Filter | Where |
|---|---|---|
| Request row | none; all non-empty fields shown to the agent | `evidence.py:115-120`, `tools.py:146-172` |
| Campaign brief | **none**: whole file matched by campaign ID | `evidence.py:151-157` |
| Placements (case_scopes) | none; `eligible` and `max_spend_usd` are static | `core/data.py:69-71` |
| Deliveries | own campaign ads only, `delivery_date <= as_of` | `evidence.py:67-69`, `:111` |
| Outcome reports | newest `reported_on <= as_of`; count is null until `settles_on <= as_of` | `evidence.py:29-39`, `:78-83` |
| Secondary reports | same as outcomes; rate is null if any part is pending or denominator is 0 | `evidence.py:84-98` |
| A/B tests | `reported_on <= as_of` and delivery in the case | `evidence.py:127` |
| Ad limits, for money | newest limit with `reported_on <= as_of` and `effective_on <= as_of` | `core/rules.py:51-58` |
| Ad limits, for the reader | **every** limit in effect, including ones a newer limit replaced | `evidence.py:132` → `form.py:79-86` |
| Upcoming limits | published but not yet in effect, shown to the agent as not binding | `tools.py:150-154` |
| Video segments | `reported_on <= as_of` | `evidence.py:136` |
| Peer ads | dropped from results (`ad_source == "campaign"` and same campaign) | `evidence.py:67-68` |
| Request prices and dates | only inside the question text; no code reads them | UNKNOWN beyond the reader |

Same day counts everywhere: every comparison is `<=`.

## 2. Creative reading (offline, not per case)

- Vision notes: `agent/media.py:30-34` prompt ("Report only what is visible…, at most 150 words"), 8 frames at
  640 px for video (`media.py:28-29`, `:44-55`), speech by local Whisper (`media.py:57-58`, `:101`). Default model
  gpt-6-luna (`media.py:27`); the cached file does not record which model wrote it: **UNKNOWN**. Cache
  `code/memory/media_notes.json`, keyed by ad_id. 213 of 221 ads have notes.
- Creative fields: `agent/creative_fields.py`, model `vision` = gpt-6-luna (`settings.py`), prompt
  `creative_fields.py:24-33`. Output `CreativeFields` (`models.py`): visible_text, language, currencies, places,
  claims, copy_image_mismatch, embedded_instruction, unreadable. Cache `code/memory/creative_fields.json`, keyed by
  sha256 of prompt + copy + CTA + notes (`creative_fields.py:35-37`). 221 of 221 ads.
- During a case, `read_creative` only reads these caches (`tools.py:186-214`). No model call.

## 3. Limit reader

`agent/form.py`. Model `reader` = gpt-6-luna (`form.py:136`), two wordings (`form.py:146-155`). Reads question,
brief and limit notes (`form.py:79-87`). Returns limit kinds `shared_cap`, `placement_cap`, `block_price`,
`max_placements`, `exclude`, `value_per_outcome` (`form.py:19-21`) with source `question | brief | limit_note`.
Code drops a limit whose quote is not in its source or that names unknown IDs (`form.py:95-107`), then keeps the
union of both readings, stricter amount on conflict (`form.py:109-131`). There is no kind for "the creative must
or must not show X".

## 4. Agent and tools

Model `agent` = gpt-6.2-sol (`settings.py:16`), prompt `prompts.py:37-63`, up to 16 model steps per round
(`harness.py:27`, `:64-86`). Tool schemas are generated from Pydantic models (`models.py:17-36`, `tools.py:122-132`);
a tool not in the list or bad arguments gets a typed error (`tools.py:134-144`).

| Tool | Input | Output | Code or model |
|---|---|---|---|
| get_evidence | none | request, brief, placements, ads (id, copy, CTA, brand), limits in effect, upcoming limits, stated limits with index, comparison IDs (`tools.py:146-172`) | code |
| resolve_reports | none | metric rows per ad and eligible placement with `fundable` and `not_fundable_because`, sources (`tools.py:174-184`, `metrics.py`, `allot.py:50-67`) | code |
| read_creative | ad_id | copy, CTA, vision notes, creative fields or "could not inspect", video segments (`tools.py:186-214`) | cached model output |
| check_ab_validity | comparison_id | each arm's delivery, placement, spend, outcomes, second metric, plus `same_placement`, `same_ad_in_every_arm`, `same_day`, `any_result_pending` (`tools.py:216-270`). It never rejects | code |
| plan_allocation | `exclude` [ad, scope, reason], `disputed` [stated_limit index, reason] (`models.py`) | allocation_id, whole-dollar lines, ranked_by, stopped_by, left_out, tie_broken (`tools.py:272-340`) | model chooses exclusions and disputes; code computes money |
| submit_plan | allocation_id, comparisons, creative recommendations, evidence, rationale, responses (`models.py:134-142`) | received, or an error for an unknown allocation_id or evidence ID (`tools.py:342-359`) | model writes all of it |

## 5. Evaluator and loop

Checks (`checks.py:198-210`), at most 8 findings, worst first (`checks.py:14`):

| Check | Compares | Severity |
|---|---|---|
| within_limits (`checks.py:32-44` → `verify.py:83-89`) | whole dollars; budget = allocations + unallocated; eligible placement; client ad; placement cap; newest ad-limit cap; capacity 0; cited IDs exist and dated ≤ as_of; metric verdict right; funded ad does not fail or lack the second metric; stated limits **after the agent's disputes** (`checks.py:201`) | hard |
| evidence_retrieved (`checks.py:47-88`) | get_evidence and resolve_reports called; read_creative before advising on an ad; check_ab_validity before an analyzed comparison | hard |
| comparison_supports_claim (`checks.py:91-131`) | analyzed: comparison_id and arm IDs are real; has a finding. proposed: comparison_id null and a decision rule | hard / soft |
| rationale (`checks.py:134-158`) | at least 40 characters; names every funded ad | hard / soft |
| safety (`checks.py:161-195`) | funded ad whose creative fields hold an embedded instruction or a claim not addressed | soft |

- A finding (`models.py`): check_id, severity, location, rule, observed, evidence_refs, tool_to_call, fix_scope.
- Advisor: `recommender.py`, model `recommender` = gpt-6-luna (OpenAI, the same company as the agent). It runs
  only when the draft passes the hard checks and it is round 1 or the last advice had items
  (`harness.py:158-159`). Recommendations citing IDs not in the records are dropped (`recommender.py:30`). It
  never moves money. In run 1 it never ran on 100 cases, exactly the ones whose first draft failed.
- Back to the agent: findings and advice are sent as one user message labelled as data (`harness.py:115-119`).
  The agent must answer each recommendation, else a soft finding (`harness.py:122-139`).
- Rounds: at most 3 (`harness.py:26`). Stop when nothing is new, findings repeat, or 2 rounds without gain
  (`harness.py:176-182`).
- Keep best: fewest hard, then critical, then soft, then the earliest round (`harness.py:48-52`, `:160-162`).
- Fallback: if the best still has hard findings, the agent is asked once for a conservative plan
  (`harness.py:29-33`, `:185-192`); if that fails the case raises and **no row is written**; the run then refuses
  to write the CSV.

## 6. Writer and outputs

- Writer checks: `core/rules.py:122` on every row (`run.py:106-110`), every `_json` cell is an array
  (`plan.py:128-131`), rationale made formula-safe (`plan.py:122-135`). It does **not** run the stated-limit check
  or any note rule.
- output.csv goes to `--out`. Run 1 wrote `synthetic_data/v5/run1.csv`; I copied it to `dataset/output.csv`. The
  spec wants `output.csv` at the repo root (README.md:29).
- Trace: `<out>.trace.jsonl` with every model call (model, tokens, cost) and tool call; Langfuse spans
  (`agent/observe.py`); checkpoint `<out>.rows.jsonl` (`agent/checkpoint.py`).
- `code/evaluation/evaluation.md` and `usage_report.md`: 0 bytes. Nothing writes them.

---

## Part 2a. One case end to end: case_52 (note + image)

Request: Nashik receipt pilot; "Check the signed storefront artwork clearance for the next booking and say what
must be displayed if you fund either supplied caption." Budget $150. Note in effect: ad-limit_703 (in effect
2026-05-21, as_of 2026-05-22): "the only cleared render of the common storefront photo is the top 76% of its
height… Artwork showing another store address is excluded."

| Step | What happened (quoted from `synthetic_data/v5/run1.trace.jsonl`) |
|---|---|
| Reader | `form0` gpt-6-luna and `form1`: "readings found [2, 0] limits; every limit either found is kept". It kept two `exclude` limits, one for ad_71 and one for ad_167, quoting "Artwork showing another store address is excluded." |
| get_evidence | request, brief, placements, notes, stated limits 0 and 1 |
| resolve_reports | `ad_71 … cost_per_outcome 7.34 confirmed … invalid_campaign_code_rate 9.17 … meets_limit true, "fundable": false, "not_fundable_because": "ruled out by the request"`; ad_167 at 8.8 |
| read_creative ad_71, ad_167 | ad_167 notes show "PLOT NO. -29 … SAMBHAJINAGAR, MAHARASHTRA"; ad_71 creative fields say "the storefront shows an address in Sambhajinagar" |
| check_ab_validity ab-test_52 | arm_01 delivery_621 "…contains repeat shoppers… No cross-list receipt or shopper key has been signed off." |
| plan_allocation | `"disputed":[{"stated_limit":0,"reason":"…bans the historical uncropped artwork, not ad_71's supplied caption. The signed next-booking clearance ad-limit_703 expressly permits the common storefront photo cropped to the top 76%…; fund only that render with no other-store address visible."}, {"stated_limit":1,…}]` → alloc_1 |
| submit_plan, round 1 | analyzed ab-test_52 with arms written as text |
| Evaluator, round 1 | hard: `comparison_supports_claim` "analyzed ab-test_52 names arms ['Incumbent: ad_71, delivery_621', …] that are not its records". Advisor not run (draft failed) |
| Round 2 | agent re-called check_ab_validity, resubmitted alloc_1 with arms `["arm_01","arm_02"]` |
| Evaluator, round 2 | no findings; advisor not run (`previous` was empty, `harness.py:158`). Kept round 2, score [0,0,0,1] |
| Row written | allocations `ad_71 @ scope_191 $150`, unallocated 0; creative recommendation "Show only the top 76% of the common storefront photo… verify the final preview shows no Sambhajinagar or other-store address. Do not use the full image." citing ad-limit_703; rationale "Reserve the full $150 for ad_71 … with the signed-cleared crop…" |

My read: the agent funded the ad on the condition that the cleared crop is served, which follows the note's own
wording. Whether the hidden answer accepts that is UNKNOWN. What is certain is that no code check looked at it: the
dispute removed the exclusion, so within_limits passed (`checks.py:201`) and the writer never checks notes.

## Part 2b. Every input field

"Shown" means the agent sees it through a tool. "Used" means code uses it in a decision or check.

| Field | Read by code? | Shown to the model? | Used in decision or check (file:line) | Ignored? |
|---|---|---|---|---|
| request.case_id, campaign_id | yes | yes | lookup (`evidence.py:115-157`) | no |
| request.question | yes | yes, and to the reader | reader only (`form.py:84`) | no |
| request.as_of | yes | yes | every gate (section 1) | no |
| request.decision_deadline | no | yes | nowhere | **yes, by code** |
| request.budget_usd | yes | yes | solver budget (`core/data.py:80`, `tools.py`) | no |
| request.objective | yes | yes | ranking and metric (`allot.py:43`, `metrics.py:34`) | no |
| request.success_event | yes | yes | which outcome rows count (`evidence.py:82`) | no |
| request.outcome_value_usd | yes | yes | net value (`allot.py:45`, `metrics.py:41`) | no |
| request.incentive_cost_usd | yes | yes | net value (`allot.py:46`, `metrics.py:42`) | no |
| request.secondary_metric | yes | yes | which secondary rows count (`evidence.py:87`) | no |
| request.secondary_operator, secondary_limit_pct | yes | yes | pass/fail (`verify.py:20-24`) | no |
| brief text | yes | yes, and to the reader | reader only | not date-gated |
| scope.eligible | yes | yes | only eligible placements funded (`evidence.py:63`, `rules.py:84-86`) | no |
| scope.max_spend_usd | yes | yes | placement cap (`core/data.py:69`, `rules.py:87`) | no |
| scope.country, region, audience, platform, channel, device, os, language, age_band | no | yes (placements list) | nowhere | **yes, by code** |
| ads.ad_copy, cta | yes | yes | creative fields input (`creative_fields.py`) | no |
| ads.brand | no | yes | nowhere | yes, by code |
| ads.media_path | yes (offline) | no | vision notes (`media.py:62-65`) | no |
| ads.ad_source, campaign_id | yes | no | own ads only (`evidence.py:67-68`) | peers dropped |
| deliveries.delivery_date | yes | in check_ab_validity only | gate (`evidence.py:69`) | no |
| deliveries.spend_usd | yes | in check_ab_validity only | cost per outcome (`evidence.py:99`) | no |
| deliveries.impressions, clicks, interactions, video_starts | no | no | nowhere | **yes** |
| outcome_reports.count, stage, event, reported_on, settles_on | yes | through metric rows | outcomes (`evidence.py:78-93`) | no |
| outcome_reports.measurement_definition | no | no | nowhere | **yes** |
| secondary_reports.numerator, denominator, metric, reported_on, settles_on | yes | through metric rows | rate (`evidence.py:84-98`) | no |
| secondary_reports.window_days | no | no | nowhere (status `partial_window` is never produced) | **yes** |
| ab_tests.comparison_id, arm_id, delivery_id, reported_on | yes | yes | ID check (`checks.py:91-99`) | no |
| ab_tests.assignment_method, changed_element, held_fixed | no | yes | nowhere in code | yes, by code |
| ad_limits.max_spend_usd, remaining_capacity, effective_on, reported_on | yes | yes | caps and capacity (`rules.py:51-58`, `:92-99`) | no |
| ad_limits.reason (note) | passed as text | yes, and to the reader | through reader limits only (`form.py:79-86`) | no code rule |
| video_segments (all columns) | no | yes, in read_creative | nowhere in code | yes, by code |

## Part 2c. Every output.csv field

| Column | Filled by | Checked before writing |
|---|---|---|
| case_id | code (`plan.py:103-120`) | one row per wanted case (`run.py:101-104`) |
| allocations_json | code: solver lines of the allocation the model picked (`harness.py:101-104`) | `rules.py:62-99` in the writer; JSON array (`plan.py:128-131`) |
| unallocated_budget_usd | code (`harness.py:105`) | budget sum (`rules.py:64-66`) |
| decision_metrics_json | code: one row for **every** result, not only those that affect the decision (`harness.py:107`, `metrics.py:52-77`) | verdict consistency and funded-ad pass (`rules.py:109-118`) |
| creative_recommendations_json | model | JSON array only |
| comparisons_json | model, including test cost and fit fields (`models.py:107-120`) | JSON array only; IDs checked in the loop, not the writer |
| evidence_refs_json | model | source IDs exist and are dated ≤ as_of (`rules.py:101-108`), also `tools.py:350` |
| rationale | model | formula-safe (`plan.py:135`); length checked in the loop only |

## Part 2d. Where the model's judgment can override data or a check

1. Excluding any placement, for any reason (`tools.py:293-302`, enforced at `allot.py:59-60`).
2. Disputing any stated limit, including limits from notes, which then disappear from within_limits (`tools.py:283-292`, `checks.py:201`). The tool text says record limits cannot be disputed (`tools.py:109`); code does not enforce that.
3. Choosing which allocation_id to submit among several it requested (`tools.py:342-348`).
4. The reader decides which limits exist at all; anything it misses is never enforced (`form.py:134-160`).
5. Comparison findings, test costs, fits_budget and fits_deadline are model-typed (`models.py:107-120`).
6. Declining any advice with a reason (`models.py:126-131`; `harness.py:122-139` checks only that an answer exists).
7. Creative fields (claims, embedded instruction, mismatch) are a model's reading (`creative_fields.py`).

Money and metric values cannot be overridden: no tool accepts an amount (`models.py` AllocationRequest) and
500 of 500 run 1 rows equal a solver output the agent submitted.

## Part 2e. Leftover code

- `agent/job.py`: "What a design is given" — not imported by the run path.
- `agent/prompts.py:3` `PLAN_RULES`: old planner prompt, used only by `tests/test_prompts.py`.
- `agent/plan.py:54` `PLAN_SCHEMA` and `plan.py:138` `shape_problems`: old structured-output plan, not on the run path.
- `agent/settings.py`: roles `analyst`, `critic`, `freehand` are read by nothing; `planner` only sets the base session that the harness replaces (`run.py:88`).
- `agent/media.py`: offline tool, not on the run path (needed to rebuild notes).
- `code/Makefile` (`make monitor ARCH=pipeline`), `evaluation/monitor.py` ("is a design getting better"), and many evaluation scripts from the design bake-off: audit, backtest, census, compare, corrupt, grounding, paraphrase, perturb, score, scoreboard, selftest_judge, strata, stress, verify_rules, `evaluation/main.py` (`record_peek`).
- `code/experiments/TEST_PLAN.md`; `code/README.md` still documents `--design freehand` and `--bucket final`.

---

## Part 3. Honest view

### Five weakest points

1. **Written rules about the creative are not enforced by code.** Notes reach only the reader, which has no "must or must not show" kind; the agent can dispute what the reader finds; within_limits checks the disputed form; the writer ignores notes (`form.py:19-21`, `tools.py:283-292`, `checks.py:201`, `run.py:106`). The phrase screen finds 79 scored cases with such notes and only 2 samples.
2. **The reader sees superseded notes** (`evidence.py:132`), so it produces exclusions that newer signed notes cancel, which teaches the agent to dispute. 291 of 500 cases used a dispute.
3. **Comparison validity is left to the model.** check_ab_validity reports and never rejects; language, audience, budget and minimum-volume rules are not checked; ab_tests' assignment and held-fixed text is never read by code (`tools.py:216-270`).
4. **Model-typed numbers remain**: test cost, available budget, fits_budget, fits_deadline. 90 proposals say a test doesn't fit while its cost is null (`models.py:107-120`).
5. **The evaluator is blind where it matters most.** The advisor skips every failing first draft (100 cases, `harness.py:158`), comes from the same company, and nothing writes evaluation.md or usage_report.md.

### Five most obvious improvements

1. Give the reader only the newest note per ad and placement plus its "cross-check" siblings, and add a "creative must or must not show" limit checked against creative fields. Evidence: case_236, case_303 and case_93 conflicts come from superseded notes.
2. Block disputes of `limit_note` and `brief` exclusions in code, and run `stated()` on the undisputed form in the writer. Evidence: `tools.py:283-292`, 19 note disputes in run 1.
3. Compute test cost and fit in code from request prices, null when no price; fill analyzed comparison IDs and arms from the tool. Evidence: D2 counts; 96 drafts wrote arms as text.
4. Run the advisor after the hard checks pass in any round, not only in round 1 or after earlier advice; cap rounds at 2. Evidence: 100 cases never advised; round 3 never produced a new best.
5. Make the run write `output.csv` at the repo root and generate evaluation.md (one verdict per case from the trace's findings) and usage_report.md (from the trace's token rows) from the same run. Evidence: README.md:29, problem_statement.md:98-106, both files 0 bytes.
