# Interview record

How the solution works, every change in order with what it did to the numbers, and the decisions behind it.
Mistakes and evaluator gaps: see the vault note "Orchestrate mistakes and evaluator gaps".

## 1. The flow today (the shipped path; sections 2 to 8 are history, kept as the decision record)

```
requests CSV ─► agent/run.py ─► agent/evidence.py case_file()   one as_of gate for every read
                     │
                     ▼
              agent/form.py          two model readings of the stated limits, stricter value kept
                     │
                     ▼
              agent/harness.py       agent (agent/tools.py: get_evidence, resolve_reports, read_creative,
                     │               read_peer, project_outcomes, check_ab_validity, plan_allocation,
                     │               submit_plan) ◄─ findings from agent/rulecheck.py + agent/checks.py
                     │               + advisor (agent/recommender.py), at most AGENT_MAX_ROUNDS = 2 rounds
                     ▼
              agent/verify.py        rules, proof of the second limit, stated limits, writer gate
                     │  a case that cannot pass is reported and the CSV is not written (no fallback row)
                     ▼
              output.csv row + trace ─► evaluation/report.py, evaluation/regress.py (offline, after the run)
```

The three layers (agent evaluator, offline evaluator, test suite) are described in README.md.

Evaluator layers (evaluation/layers): L0 contract, L1 worked samples, L2 verifiable on any case, L3
relations (M and P sets), L4 model judge, L5 creative backtest, L6 planning trajectory. Test sets
(evaluation/sets.py, seed 20261213, lists in evaluation/sets_manifest.json): T 25, H 12, S 48, M 16, P 12.
The older scoring in evaluation/bench.py is used only by L1.

## 2. Every change, in order, with its measured result

Scores: mean over the 25 tuning samples unless stated. "Hard" = 12 hand-checked hard cases (not an official key).

| # | Change | Technical detail | Result |
|---|---|---|---|
| 1 | Rules-only planner | greedy fill by objective, caps and limits from SQLite | 97.3 tuning; 98.1 on the 12 held-back samples (looked at once) |
| 2 | Three model designs on gpt-6-luna | single (tools), pipeline (2 calls), graph (1 call); code still does the money | graph 98.3 ×3; single 98.4/97.8/98.4; pipeline 98.4, 95.4, 97.9, 96.0; pipeline on sol 98.4 |
| 3 | Fix: ignore limits not yet in effect | `current_limit` keeps rows with reported_on ≤ as_of and effective_on ≤ as_of | 68 of 500 cases changed; your catch, my earlier advice was wrong |
| 4 | Fix: rank block bookings by what each block buys | `_block_prices` uses the block price, not historical totals | hard cases 477 and 586 corrected |
| 5 | Model does the math (my design) | model computes metrics and amounts, checker sends breaks back once | luna 85.2 → 90.6 after fixing a contradictory prompt; sol 95.9 |
| 6 | Microsoft Freehand harness | one bash tool in Docker, model writes its own code, max $0.20–0.40 per case | 0.0 as written (cites file names), 92.6 after normalising; hard 12/12 money right; $0.084 per case |
| 7 | Hard-case set | 12 cases with shared caps, note values, blocks | my designs 10/12; Freehand 12/12 |
| 8 | Constraint stress test (`evaluation/stress.py`) | 3 cases × 6 tightened limits | overshoots: Freehand 0/18, model-math 0/18 (checker caught 3), graph 3/18 (shared cap) |
| 9 | Tool-using agent with case retrieval (`agentic.py`, `case_memory.py`) | read-only SQL over the case, retrieval of 3 solved samples | no retrieval 84.7; leave-one-out 85.5; leave-campaign-out 89.1; low effort 71.6. No reliable gain from retrieval |
| 10 | Added metric definitions to that prompt — **reverted** | definitions from freehand.py into the system prompt | 85.5 → 64.6; 10 of 25 funded nothing. Undone |
| 11 | Media descriptions (`media.py`) | 213 ads: frames + Whisper speech + carousels → text, cached | described; effect on score not measured |
| 12 | A/B backtest (`backtest.py`) | predict higher-CTR arm in 84 randomized tests, creatives only | 40/84, chance ≈ 42. First run said 13/84: a test bug, fixed |
| 13 | Stricter checks | more lint families, strict types on all files, coverage ≥ 55%, Langfuse key scan | `./check` exit 0; 54 tests; coverage 57% |
| 14 | Rule audit on all 500 | `evaluation/audit.py` on the rules-only run | 0 breaks the checker can see, 17 funded nothing; checker blind to question caps and note values |
| 15 | One as_of gate for every read | limits need effective_on <= as_of; the newest published report governs, pending values are null | before: 68 not-yet-effective limit rows reached the model across the 500; 1 case showed an older number under a newer pending report |
| 16 | Rules planner and money guard removed | form.py reads stated limits twice, verify.py only checks, one repair, then "Not decided" | tests/test_no_fallback.py; ruff bans `re` in agent and core |
| 17 | Test sets from data fields, seed 20261213 | T 25, H 12, S 48 (8 strata x 6), M 16, P 12 | lists in evaluation/sets_manifest.json; M and P not yet run with any design |
| 18 | Evaluator layers L0-L6 | self-tests on worked and corrupted answers | L4 judge: corrupted scored lower 13/14, order stable 6/6, but worked answers only 0.60 |
| 19 | Said how a pending report looks | settles_on is filled only when there is no value (4509 vs 62 rows, no exceptions) | pipeline smoke metric rows 0.0 -> 1.0 on 3 cases |
| 20 | Freehand reads vision notes, not pictures | the harness has no view_image; told to use it, the agent edited its own session transcript | same creative input as A2 and A3 |
| 21 | Grader: worded scope names ignored, differences between placements traceable | claims check in L2 | smoke claims that were correct had been marked unheld |
| 22 | An exclusion that names no ad or scope is dropped | it meant "all", so no plan could pass | T8 case_15 decided afterwards; case_04 and case_15 rerun for pipeline and Freehand |
| 23 | Graph database locked across processes | the tests loaded case_01 into the database a live run was using | graph S16 case_126 contaminated, rerun; other graph traces clean |
| 24 | Reader is given each scope's country and audience | it had bare IDs and could not tell which scope was "Boston" | made after the Stage 1 runs; not measured |
| 26 | L6 counts citing the case or campaign ID as read | the driver left them out of the known set | graph citations 0.926 -> 1.0; recomputed from traces, no model calls |
| 25 | Stage 1 run: S16 (2 per stratum) and T8 (seeded) | one run each, 2026-12-13 | see the table below |

Stage 1, one run, 16 stress cases and 8 tuning cases (too few to rank; intervals are bootstrap over cases):

| Architecture | L1 T8 (passed) | L2 S16 | L4 S16 (judge) | L6 S16 | Not decided of 24 | $/case S16 | s/case S16 |
|---|---|---|---|---|---|---|---|
| A1 Freehand (sol) | 0.801 (6/8) | 0.972 [0.95-0.99] | 0.721 [0.66-0.78] | 1.000 | 1 | 0.072 | 52 |
| A2 pipeline (luna, terra plans) | 0.747 (3/8) | 0.887 [0.74-0.98] | 0.746 [0.59-0.88] | 0.931 | 1 | 0.020 | 59 |
| A3 graph (luna, terra plans) | 0.834 (6/8) | 0.971 [0.95-0.99] | 0.794 [0.67-0.90] | 0.975 | 0 | 0.031 | 126 |

L1 on the six T8 cases where the shared reader did not misread a limit (without case_04, case_35): Freehand 0.979
(6/6), graph 0.971 (6/6), pipeline 0.856 (3/6). On case_35 the reader excluded both ads instead of one, the
verifier rejected the right plan, and all three funded nothing. Planning (L6) barely separates: every design read
all needed records and checked its draft. M, P and L5 are not measured yet.

## 3. Decisions

| ID | Decision | Options considered | Evidence | When |
|---|---|---|---|---|
| D-1 | SQLite read-only, in-memory copy per case | DuckDB, JuiceFS, vector DB | 0.26 ms per case; JuiceFS is a file system, not a query store | earlier |
| D-2 | OpenAI Responses API, store=False, strict JSON | other providers | key available | earlier |
| D-3 | Limits apply only once in effect | apply on publish | problem statement; your correction | earlier |
| D-4 | 25 tuning / 12 held back | use all 37 | protects against fitting | earlier |
| D-5 | Testing budget $10 → $16, full run $65 | — | you approved | 2026-12-12 |
| D-6 | Langfuse self-hosted for traces | none, cloud | runs locally | earlier |
| D-7 | Vision model is a setting, benchmark before choosing | hard-code luna | your instruction | 2026-12-12 |
| D-8 | Clean-code rules enforced by `./check` | advice only | your instruction | 2026-12-12 |
| D-15 | **Ban the rules-only planner and all regex/keyword parsing.** Model plans; code only verifies | keep as fallback | your instruction; it hid failures and made designs non-agentic | 2026-12-12 |
| D-16 | Judge on gpt-6.1-terra, not sol | sol as the plan estimated | testing budget | 2026-12-13 |
| D-17 | Neo4j 5 community in Docker on 127.0.0.1, password in a mode-600 file outside git | networkx | plan | 2026-12-13 |
| D-18 | Stage 1 on S16 + T8 instead of S48 | full S48 (about $7.8, over budget and over the $3 experiment cap for Freehand) | cost measured in the smoke run | 2026-12-13 |

## 4. 2026-12-13: evaluator in the loop (under test, not adopted)

User decisions: test a recursive-improvement loop between agent and evaluator; give Freehand a fair chance to match
the graph before choosing; more testing money approved (cap raised $16 to $31); no repo restructure until the
benchmark is done and reviewed.

Loop design (evaluation/rsi.py): the design writes a plan; the verifier and then answer-key-free checks (metric rows
against gated records, test arms exist, every number in the text traceable) name what failed without giving the right
figure; the design revises, at most 2 rounds. It never sees the worked answers or the grading judge.
Caveat: those checks are layer L2, so L2 is inflated for looped arms. Compare loops on L1 and an independent judge.

Bias found in the first comparison: Freehand and pipeline ran the slice on older code than the graph; the judge was
the same model as the graph's planner; Freehand used a stronger model than the other two. Re-run: one commit, same
24 cases, gpt-6.2-sol for both designs, two judges (terra and sol).

Limit-reader bug: limit notes reached the reader without their ad and placement, so it guessed. Fixed; sample case 35
now matches the worked money.

Cost of Freehand: model price, not speed. It ran on gpt-6.2-sol (about 48k input, 3k output tokens a case); no fast
tier is set. No design uses a RAG or vector database: each case's own rows are small and are queried with SQL (Freehand,
pipeline) or Cypher (graph). Retrieval of solved cases showed no reliable gain earlier.

Result (commit 55cc7c8, 24 cases, gpt-6.2-sol for both designs, judges terra / sol):

| Arm | L1 8 samples | L4 terra | L4 sol | $/case | s/case |
|---|---|---|---|---|---|
| Freehand | 0.917 (7/8) | 0.776 | 0.841 | 0.072 | 43 |
| Freehand + loop | 0.918 (7/8) | 0.779 | 0.844 | 0.099 | 59 |
| Graph | 0.891 (7/8) | 0.794 | 0.886 | 0.061 | 122 |
| Graph + loop | 0.907 (7/8) | 0.819 | 0.861 | 0.086 | 170 |

No difference is larger than chance. The loop is not worth its cost on this evidence. Design choice is open (user).
Known grader fault: projected net value (case_245) is computed from historical totals. Testing spend $25.02 of $31.

## 5. 2026-12-13: hardening before the design is locked

Decisions (user): raise the testing cap a little (read as $31 to $40); research the loop further; fix the crash and
trust problems before deciding.

| Fix | Proof |
|---|---|
| A failed case no longer loses the run; rows are saved, `--resume` retries the rest | tests/test_run.py |
| The loop keeps the best verified plan and stops when a revision is not strictly better | tests/test_loop_keeps.py |
| Money written as whole dollars; a fraction is sent back | tests/test_money.py |
| Langfuse: one trace per case with its scores; Freehand spend included (was about 1% of the true cost) | tests/test_observe.py; 3-case run matched spans and cost exactly |
| Grader no longer marks a booking-price projection wrong | tests/test_grader_projection.py |

Research read (abstract or summary level): self-critique is unreliable without a sound external checker, and simple
re-prompting with one keeps most of the gain (arXiv 2402.08115); OptiMUS-0.3 has the model write the formulation and a
solver compute it (arXiv 2407.19633).

Not done: solver, the "Not decided" row written by code after a failed repair (M7), untested traps, packaging.

## 6. 2026-12-13: budget solver (built, not wired in)

agent/solver.py (SciPy integer program) and agent/allot.py. Reproduces 25/25 development allocations (16 split over
several placements, 17 leave money). Agrees with Freehand on 23 of 24 tonight; on the other (case_04) it matches the
worked answer. Held-out samples not looked at. Caveats: it depends on the same model reading of stated limits, and
request gates such as a minimum outcome count are not modelled.

Public fork created at the user request.

## 7. 2026-12-13 02:55 IST: design locked

| ID | Decision | Evidence | Who |
|---|---|---|---|
| D-19 | Freehand is the design. Graph and pipeline leave the shipped code at the refactor (kept in git history) | Fair rerun: level on accuracy (0.917 vs 0.891), judges within chance, 3x faster, no rule repairs | user |
| D-20 | Loop design waits for the user prompt; no loop changes until then | user instruction | user |

## 8. 2026-12-13 04:20-04:55 IST: v5 build (agent + evaluator loop)

| ID | Decision | Evidence | Who |
|---|---|---|---|
| D-21 | Agent works only through six typed tools (Pydantic shapes, strict schemas): get_evidence, resolve_reports, read_creative, check_ab_validity, plan_allocation (solver), submit_plan. No shell. | v5 plan; the review scores tool craft | user (v5) |
| D-22 | Evaluator = code checks (evidence_retrieved, comparison_supports_claim, within_limits, rationale, safety) + a cheaper recommender that only advises. Max 3 rounds, stop on repeat or 2 rounds without gain; best plan kept | v5 loop contract | user (v5) |
| D-23 | Code never writes a row. If any row breaks a rule the CSV is not written | user rule | user |
| D-24 | Exclusion only for an explicit ban or a limit in effect (case_04, M11) | case_04 matched after | user (M11) |
| D-25 | Agent may dispute a limit read from the question's words, by index with a reason; record limits cannot be disputed | case_636: test price read as rollout cap | Claude, to confirm |
| D-26 | Creative fields read once per ad (luna), cached by content hash; "embedded_instruction" only for text aimed at an AI or reviewer | first read flagged 54 shopper CTAs | Claude |

Samples, first run with the new agent: 36/37 pass, dev 96.2, held-out 95.1, 0 rule breaks, $0.038 a case, 4 minutes on 6 workers.
case_04 (dev) and case_636 (held-out) were then fixed, so the held-out score is no longer clean.

### Run 1 (2026-12-13 04:57-05:35 IST, gpt-6.2-sol agent, gpt-6-luna recommender)

500/500 plans, 0 failed cases, 0 rule breaks in the writer's check, $18.63 ($0.037 a case), 38 minutes on 6 workers.
149 cases improved in round 2; first drafts had 100 hard findings (96 comparison IDs, 4 limits), all fixed by the final plan.
Label-free L2 0.953. The evaluator's own text-only limit reading flags 13 rows; in each the agent disputed a written
limit after reading later signed approvals or the creative. Samples rerun with disputes on: dev 96.4, held-out 96.9
(was 96.2 / 95.1 without), so disputes are kept pending the user's review. output.csv sha256
0971e07d2cd2f8d711ff531d197298ffeaf7d48ffe16dfa8d7e2d0628ed7d53a. Not committed to git (public fork), not submitted.

## 9. 2026-12-13 07:20-: v6 engineering block (executing engineer, decisions for the user to confirm)

| ID | Decision | Evidence | Who |
|---|---|---|---|
| D-27 | Reader sees only the newest note per ad and placement (siblings in the same placement are included by construction); money rules already used the same note | case_236 note 625 replaced by 626; 142 of 500 cases had a superseded note in effect | Claude, to confirm |
| D-28 | A limit from a note or the brief that is an exclusion or a must/must-not-show rule cannot be disputed (tool error); other disputes stay allowed and each is logged as an advice finding | tools.py had no source check; 8 note-excluded placements funded in run 1 | brief from the user |
| D-29 | Show-rules are judged on the picture: one yes/no/unclear question per (media file, question, crop), cached; only a clear break blocks. Where a note clears only a top fraction (case_52, case_457: top 76%) the question is asked on that crop. My label: funding the ad is allowed if the plan says to serve only the cleared crop; the full image shows another store address in its bottom 14% (viewed) | image of ad_71 viewed by me | Claude, show the user |
| D-30 | Test fields (cost, budget left, fits_budget, fits_deadline) are computed by code from prices the reader finds; unknown cost means all null. fits_deadline needs a date stated in the question and both day counts; decision_deadline is never used | no sample sets fits_deadline | brief from the user |
| D-31 | F14 (metric rows only for pairs that affect the decision) ships OFF: the 37 worked samples list every result (270 of 270) and limit_verdicts fell from 25/25 to 3/25 with it on | evaluate score on samples | Claude, safer option, the user to decide |
| D-32 | partial_window is not produced: no sample uses it; window_days differs by campaign | samples statuses: confirmed/pending only | Claude |
| D-33 | "Cited text not in the cache" is advice, not a block: 225 of 500 run-1 references paraphrase the picture | replay.py | Claude |
| D-34 | Loop is two rounds; an earlier hard or performance finding that still holds must be answered (CHANGED, or KEPT with a record id); a KEEP without a record id is a hard finding for that round | brief L4 | brief from the user |
