# Pre-submission audit: does the repo tell the truth

Phase 1, read-only. Written 13 Dec 2026, 12:30 IST, on commit `c638683`. Run evidence comes from run 3
(`~/orchestrate-backups/run3_trace_2026-12-13.jsonl` and `output_run3_2026-12-13_1134IST_ab27ba06ba10.csv`),
the last finished full run. The final run (run 4) was still running. Sections D and G must be recounted on the
run that is submitted.

Verdicts: OK, DEFECT (the prose or code is wrong), WEAKNESS (true but thin). Risk of the proposed fix: none
means no row can change, behaviour means a row could change.

## Counts

| Item | Count |
|---|---|
| DEFECTS found | 11 |
| WEAKNESSES found | 19 |
| Finding kinds that never fired in run 3 | 7 of 22 (2 of them, `within_limits` and `writer_row`, have no test that makes them fire) |
| README factual claims checked / wrong | 19 / 6 |
| Shipped symbols with no caller | 1 (`rowmodel.key_sets`, used only by `evaluation/`) |
| Byte-identical replay of the agent | Not possible: the agent's rows come from model calls; `evaluation/replay.py` replays checks, not the agent |

## A. Prose against code

| # | Claim (where) | Evidence | Verdict | Fix (risk) |
|---|---|---|---|---|
| A1 | "Only a clear break blocks; unclear is a finding" (README, Creative) | `agent/rulecheck.py` `show_rules` makes a clear break `performance` since v7 (`2b6ffc8`); nothing blocks | DEFECT (FIXED in 6d2f208) | Say a clear break is a finding the agent must answer with the ad ID and what the picture shows (none) |
| A2 | Hard findings include "a note exclusion or show-rule broken" (README, Evaluator in the loop) | Same as A1: show-rule is `performance` | DEFECT (FIXED in 6d2f208) | Move show-rule to the performance list (none) |
| A3 | "Wilson interval, non-overlapping" (README) | `rulecheck.clearly_worse`: one Wilson interval on a's share of outcomes, compared with a's share of spend. No two intervals | DEFECT (FIXED in 6d2f208) | Describe it as "a's share of outcomes is below its share of spend, outside a 95% Wilson interval" (none) |
| A4 | "Vision notes are a lossy 150-word summary (78 of 213 hit the cap)" (README) | `memory/media_notes.json`: 60 of 213 notes are over 150 words, max 200. 150 is a request in the prompt (`agent/media.py:33`), not an enforced cap | DEFECT (FIXED in 6d2f208) | "The prompt asks for at most 150 words; 60 of 213 notes run longer (max 200)" (none) |
| A5 | "uses the model named by `AGENT_MODEL` (default in `agent/settings.py`)" with "the submitted run used gpt-6.1-terra" (README) | `settings.DEFAULTS["agent"] = "gpt-6.2-sol"`. The one documented command, run as written, uses a different and dearer model than the submitted run | DEFECT (FIXED in 6d2f208) | Set the default to `gpt-6.1-terra`, the model of every run since run 2 (behaviour for a fresh rerun only; `output.csv` unchanged) |
| A6 | `.env.example` lists ANALYST, PLANNER, CRITIC, FREEHAND, EXTRACTOR, JUDGE models and `NEO4J_ENV_FILE` | No caller on the shipped path for analyst, critic, freehand, NEO4J. `planner` sets the base session model, which the harness then replaces with `model("agent")` (`harness.py:237`). extractor and judge are used only in `evaluation/`. `AGENT_MODEL` and `RECOMMENDER_MODEL`, the two that matter, are missing | DEFECT (FIXED in 6d2f208) | List only names that a caller reads, mark evaluator-only ones, add AGENT_MODEL and RECOMMENDER_MODEL (none) |
| A7 | Flag `advisor_on_fail` (`agent/flags.py`) | Comment says "the advisor runs on every round"; the name says on fail. `harness.py:253` runs it when the flag is on or the draft passes | DEFECT (misnamed) (FIXED in 6d2f208) | Rename or add a one-line comment that the name is historical (none) |
| A8 | Run end message "run again with --resume" (`agent/run.py`) | `--resume` is the default and does nothing (help: "kept for old scripts") | DEFECT (minor) (FIXED in 6d2f208) | "run the same command again" (none) |
| A9 | "$40 hard cap" (README) | `budget.py` `"run2": Caps(40.0, 40.0)`; `Meter` refuses before calling when over (`tests/test_budget.py`) | OK | |
| A10 | "eight typed tools" | `Toolbox.specs()` has 8 entries; every schema `strict: True` | OK | |
| A11 | "a limit whose quote is not in the text is dropped" | `form.check_quotes`, `form.py:181-197` | OK | |
| A12 | "copy language that is not the audience's language" makes a comparison invalid | `comparisons._language_ok`, `comparisons.py:72-108` | OK | |
| A13 | "The best draft wins: no hard finding, then fewest performance findings, then advisor score" | `Draft.score`, `harness.py:56-61` (then turn) | OK | |
| A14 | Concurrency (`--workers`) | `run.py` `ThreadPoolExecutor(args.workers)` maps every case; default 4 | OK | |
| A15 | Retries and timeouts | `openai.OpenAI(max_retries=2, timeout=240)` in `run.py`; 3/120 in the two offline readers; tested in `tests/test_multimodal.py` | OK | |
| A16 | Caching of creatives and picture answers | `creative_fields.key`, `mediacheck.digest`, live callers in `tools.py` and `rulecheck.py` | OK (see K1) | |
| A17 | "about $0.14" to rebuild the creative cache (README) | No file in the repo records this number | DEFECT (unsourced number) (FIXED in 6d2f208) | Cite the ledger line or say UNKNOWN (none) |
| A18 | Docstrings say "Block 2", "Block 5", "T10", "F12" | Internal plan labels with no meaning to a reader of the zip | WEAKNESS | Replace with plain words or point to DECISIONS.md (none) |
| A19 | "Rate limiting" (user brief) | No per-caller rate limit exists. The program is a batch CLI with no listener. Limits are spend caps per bucket and experiment, a hard stop for picture questions (`mediacheck.HARD_STOP_USD`), the worker count and client retries | WEAKNESS (claim must be worded this way) | Say "spend caps and bounded concurrency, no per-caller rate limit: there is no endpoint" (none) |

## B. Dead and misnamed code

| # | Item | Evidence | Verdict | Fix (risk) |
|---|---|---|---|---|
| B1 | Modules reachable from `main.py` | Static import closure: 29 modules, none from `evaluation/` | OK | |
| B2 | Top-level functions with no shipped caller | 1: `agent/rowmodel.py:113 key_sets`, used only by `evaluation/` | WEAKNESS | Move to `evaluation/` or say why it lives in the agent (none) |
| B3 | Evaluation scripts not on the shipped path (27 files) | Each has a header; 24 say they are not used to produce output.csv, `audit.py`, `score.py`, `picture_labels.py` do not need to | OK | |
| B4 | `agent/media.py` (one-time creative reader) | 0% test coverage; called by hand, output cached in `memory/media_notes.json` | WEAKNESS | Header says it is offline and run once; a test for `frames()` on a real video (none) |
| B5 | `experiments/` holds only `TEST_PLAN.md` | A folder name that promises code | WEAKNESS | Move the file to `docs/` or label it (none) |
| B6 | Flags on the shipped path | 15 flags, all read by live code. 14 default on, `metric_rows` default off. In the runs: all at default | OK | Say in `flags.py` that every run used the defaults (none) |

## C. Wiring completeness

| Helper | Applied in | Evidence | Verdict |
|---|---|---|---|
| as_of gate | 9 of 9 dated reads: deliveries, limits, newest notes, brief lines, outcome reports, secondary reports, A/B arms, video segments, peer files | `agent/evidence.py:105-217`, `tests/test_gate.py` (planted future row) | OK |
| Newest note only | 1 of 1 limit-note read (`ad_limits_newest`) | `evidence.newest_notes`, flag F1 | OK |
| Writer gate | 1 of 1 row-writing path (`run.write` after `rules.check` and `problems`) | `agent/run.py` end of `main` | OK |
| Quote grounding | every extracted limit and price term | `form.check_quotes` | OK |
| Secondary guard | every plan: pairs failing or pending are removed before the solver | `allot.why_not`; run 2 and 3: 561 and 566 funded lines, all confirmed and meeting the limit | OK |
| Exclusion checks | every funded line (`verify`, `rules.check`) | `agent/verify.py:41`, `core/rules.py` | OK |

## D. Branches that never fired (run 3, 500 cases)

| Branch | Fired | Test that makes it fire | Verdict |
|---|---|---|---|
| `within_limits` (hard) | 0 | none found | WEAKNESS: add a planted test |
| `writer_row` (hard) | 0 | none found by check id (the writer refusal itself is tested in `tests/test_run.py`) | WEAKNESS: add a planted test |
| `evidence_retrieved` (hard) | 0 | `tests/test_harness.py` | OK (tested) |
| `finding_answered` (hard) | 0 | `tests/test_loop.py` | OK (tested) |
| `low_sample` | 0 | `tests/test_planted.py` | OK (tested) |
| `secondary_evidence` | 0 | `tests/test_planted.py` | OK (tested) |
| `segment_data` (added after run 3) | 0 | `tests/test_loop_feedback.py` | Recount on run 4 |
| Findings cap `MAX_FINDINGS = 14` | 0 reviews reached 14 | none | OK in practice, WEAKNESS in design (see L1) |
| Tool errors `bad_arguments`, `unknown_tool` | 0 | `tests/test_harness.py` | OK |
| Conservative plan | 4 cases | `tests/test_loop.py` | OK |

## E. Metrics that cannot fail

| Metric | Evidence | Verdict | Fix (risk) |
|---|---|---|---|
| L2 `comparisons_valid` (1.000 in runs 1 and 2) | `evaluation/layers/l2_verifiable.py:130`: only checks that the comparison ID and arm IDs exist. Code copies those IDs from records, so it is 1.0 by construction, and 1.0 when a row has no analyzed comparison. It does not see whether the credit is valid | DEFECT | Rename to "comparison IDs exist", and add a part that scores credited comparisons against the code verdict from `agent/comparisons.py` (none to output.csv) |
| L2 `metrics_agree` (0.9975) | Agent rows take metric values from `agent/metrics.py`; the scorer recomputes with `computed_primary` in the same repo. Projected rows pass the value check automatically | WEAKNESS (near-circular) | Check it against the 37 worked samples' metric values, which are hand-written (none) |
| L2 `rules` | Can fail: run 1 scored 0.974 | OK | |
| L2 `claims` | Can fail: 0.84 in run 2 | OK | |
| L6 `checked` part 0.0, `retrieval`, `citations`, `first_time` 1.0 (run 1 and 2 summaries) | Four parts stuck at 0 or 1 across runs | WEAKNESS | Show one input that moves each, or drop the part (none) |

## F. Independent oracles

| Test | Oracle | Verdict |
|---|---|---|
| `tests/test_golden.py`, `./check` sample regression | 37 hand-worked samples | OK |
| `tests/test_solver.py` | Hypothesis properties (budget, caps, whole dollars), not the solver's own output | OK |
| `evaluation/verify_rules.py` | Bounded exhaustive check plus proof that `rules.check` can fail | OK |
| `tests/golden/pictures.json` | 14 picture labels, made by Claude by eye, not by the repository owner | WEAKNESS (labeller is part of the build) |
| L2 `metrics_agree` | Same codebase recomputes the value (E) | WEAKNESS |

## G. Rationale against the row (run 3)

| Check | Count | Verdict |
|---|---|---|
| Rationale names an ad outside the case's campaign | 0 of 500 | OK |
| Row funds nothing but the rationale opens with "Fund ad_…" or "$" | 0 | OK |
| Row funds an ad but the rationale says no ad is funded | 0 | OK |
| Numbers in the rationale traceable to evidence | L2 `traceable` and claims 0.84 (run 2) | WEAKNESS: claims are the lowest part |
| Does our scorer read the prose the way a judge would | Only L2 claims and L4 (judge, paid) read prose | Say so in `evaluation.md` |

These counts use a light pattern check, done offline in the audit, not in the agent.

## H. Leakage and shortcuts

| Check | Evidence | Verdict |
|---|---|---|
| Numeric ID suffix, case order or file order as a feature | No `split("_")` on IDs, no case, ad or scope literal in `agent/` or `core/`; `tests/test_no_case_ids.py` | OK |
| Tie-break | Solver tie-break by ad ID then scope ID (lexicographic), documented | OK |
| Brand names in code | none in `agent/` or `core/` | OK |

## I. Media

| Check | Evidence | Verdict |
|---|---|---|
| Format detection | By extension (`mediacheck.py:115`, `media.py:73`), not by bytes | WEAKNESS |
| Extension against real format | 88 files (60 JPEG, 28 MP4): 0 mismatches (`file --mime-type`) | OK today |
| Every ad with media has a cached reading | 213 of 213 | OK |

## J. Constants and thresholds

None of the 25 numeric constants on the shipped path carries a comment saying where it comes from.
Examples: `Z = 1.96` (statistics), `MIN_OUTCOMES_PER_ARM = 10`, `RISK_MARGIN = 0.15`, `SHARE_PRESENT = 0.35`,
`MIN_WORD = 3`, `THIN_DENOMINATOR = 30`, `MAX_FINDINGS = 14`, `SHORTEST_RATIONALE = 40`, `MAX_STEPS = 16`,
`HARD_STOP_USD = 2.0`, `FRAMES = 8`, `WIDTH = 768`. Verdict: DEFECT (J1). Fix: one comment each saying spec,
statistics, or picked by hand; say if checked on the samples (none).

`SHARE_PRESENT` and `MIN_WORD` drive a word-overlap test (`rulecheck.py:320-324`) of the model's citation text against
the cached copy and notes. It is matching on model output, not on questions or notes, but it is a hand-set
heuristic. WEAKNESS.

## K. Reproducibility

| Check | Evidence | Verdict |
|---|---|---|
| K1 Cache keys | `creative_fields.key` = sha256(system prompt, copy, CTA, note): no model name. `mediacheck.digest` = sha256(files, model, question): no prompt version. `media_notes.json` keyed by ad ID only: no file hash, model or prompt | WEAKNESS: a model or prompt change reuses stale entries |
| K2 Run-to-run change | Run 2 to run 3: 15 of 500 rows changed allocation, but the code changed between them, so this is not a noise measure. No two runs on the same code exist | WEAKNESS: the noise floor is UNKNOWN for the 500 |
| K3 Noise floor on samples | one sample case is 2.7 points of 37 | Say it plainly |
| K4 Temperature | No claim of temperature 0 in README | OK |

## L. Drops and caps

| Cap | Evidence | Verdict |
|---|---|---|
| L1 `MAX_FINDINGS = 14` (`checks.py:244`): findings sorted hard first, the rest cut | 0 reviews reached 14 in run 3; the cut also changes `Draft.score` counts | WEAKNESS: log a cut when it happens |
| L2 Message truncations (`claims[:3]`, error text `[:300]`, changed-field previews `[:80]`) | Only in messages; the full data stays in the records | OK |
| L3 Peers | `read_peer` returns the peer ad with code-computed differences (success event, dates, platforms, windows); peers are never fundable and are not dropped wholesale | OK |

## M. Pydantic at the boundaries

| Boundary | Evidence | Verdict |
|---|---|---|
| Tool arguments and `submit_plan` | Pydantic models, `extra="forbid"` (`agent/models.py:12`), OpenAI schemas `strict: True` | OK |
| Written row | `agent/rowmodel.py`, `extra="forbid"`, fits all 37 samples, refuses unknown keys | OK |
| Reader form | strict form models (`c638683`) | OK |
| Records from SQLite and tool outputs | plain `dict[str, Any]` (`evidence.py`, `tools.py`, `rulecheck.py`: 26 uses) | WEAKNESS: typed at the edges, untyped inside |

## N. Function size and structure

`agent/rulecheck.py` is 684 lines with many checks in one file; `agent/tools.py` 427. Role separation is enforced
by `tests/test_layers_separate.py`. WEAKNESS: split `rulecheck.py` by finding family (none, but late).

## O to Q. Repo, secrets, deployment

| Item | Evidence | Verdict |
|---|---|---|
| code.zip contents | `scripts/stage_code.sh`: allow-list from `git ls-files code`, plus both reports and the masked trace; excludes `memory/case_index.json`, `spend.jsonl`, `.env` | OK |
| Secrets | Keys only from `.env` or the shell (`load_dotenv` in 3 entry points); `.env` never committed; 0 key-shaped strings in git history; stage script refuses on key, email, home path or the git user name | OK |
| `.env.example` | Key names empty; 9 non-secret settings have values (host, model names) | WEAKNESS: the user's rule said empty values; model names are not secrets |
| Dependency scan | `pip-audit` not installed; no scan run | WEAKNESS |
| Deployment as a service | Missing: per-caller auth and rate limit, a secrets manager, health check, container image, structured log shipping. Present: env-var config, spend caps, timeouts and retries, masked traces, pinned lock file with hashes (`uv.lock`) | Report only |

## Top five things a judge is most likely to find

1. A1/A2: the README says a picture-rule break blocks; the code made it a finding in v7.
2. E: `comparisons_valid` is 1.0 by construction and is reported as a quality score.
3. A5/A6: the documented command runs a different agent model than the submitted run, and `.env.example` lists
   six model roles nothing reads while missing the two that matter.
4. A4: "78 of 213 hit the cap": the file shows 60, and there is no cap.
5. J1: 25 thresholds with no stated source.

All 11 DEFECTS above have zero-risk fixes except A5, which changes only what a fresh rerun would use.

## Status of the DEFECTS

FIXED in 6d2f208: A1, A2, A3, A4, A5, A6, A7 (comment, flag key kept), A8, A17 (the number is in the local ledger: $0.055 media
notes plus $0.082 creative fields; README now says so), J1 (a source comment on each threshold; `NO_GAIN_ROUNDS` and
`THIN_DENOMINATOR` are read by nothing and say so). A18 (internal labels) fixed in the same commit. Not fixed: the L2
`comparisons_valid` rename, which is an evaluation-script change outside this pass.
