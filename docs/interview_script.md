---
title: "Are the Campaigns Working? Interview script"
subtitle: "Seven sections in the judge's order, written to be spoken. Every claim is checked against the code at commit dcf41d3."
---

# How to use this script

The judge asks in a fixed order: quick pitch, retrieval and architecture, safety and failure modes, implementation, evaluation, production monitoring, and novelty. This script gives one spoken answer per section, in that order. Section 3 also covers hallucinations, prompt injection, and rate limits, with what is tested and what is not.

Each answer follows one pattern. Say the precise term. Say what it means in this system. Give the test or the number behind it. "We had guardrails" scores low. "The model can't emit a dollar amount, because the tool schema has no amount field and the solver owns allocation" scores high.

Bold words are the terms to say. The glossary at the end defines each one in a line. The list "Don't claim these" at the very end names what the code does not support. The judge checks claims against the code.

# 1. Quick pitch

## Final state: run 4 (13 Dec 2026, 13:00 IST)

Numbers below are recomputed from files: `synthetic_data/v10/run4.csv`, `synthetic_data/v7/run3.csv`, `synthetic_data/v6/run2.csv`, their traces, `docs/run_choice.md`, `docs/loop_ablation.md`, `docs/known_limitations.md`.

| measure | run 2 | run 3 | run 4 (submitted) |
|---|---:|---:|---:|
| code commit | `badc0e4` | `2b6ffc8` | `7db5dc9` |
| 37 samples dollar-exact | 37/37 | 37/37 | 37/37 (final code, `samples_final.csv`) |
| money-rule breaks (`audit.py`) | 0 | 0 | 0 |
| requests that fund nothing | 26 | 20 | 14 |
| labelled fundable ads funded (of 9) | 2 | 4 | 7 |
| labelled blocked ads funded (of 10) | 0 | 2 | 2 |
| funded lines with a confirmed, passing second metric | 561 of 561 | 566 of 566 | 571 of 571 |
| requests with `projected` rows | 0 | 0 | 20 |
| requests citing a peer ad | 0 | not counted | 32 |
| creative claim cites nothing (`replay.py`) | 7 | 6 | 11 |
| citation not in cache (`replay.py`) | 9 | 7 | 19 |
| L2 claims part (offline evaluator) | 0.844 | not run | 0.807 |
| L2 rules / metrics / comparisons | 0.996 / 0.9975 / 1.0 | not run | 0.996 / 0.9975 / 1.0 |
| cost of the run | $7.50 | $7.44 | $8.20 |

What changed after run 3 (each with a test and a slice, see `docs/loop_ablation.md` and the log):

1. `read_peer` tool: peer ads were invisible to the agent (their deliveries sit in placements that belong to no case), so peer questions could not cite the peer ad as the worked sample does. Now 32 requests cite one.
2. `project_outcomes` tool: forecast questions were answered with historical values labelled `confirmed`. Code now computes the projection (price times historical outcomes per dollar, rounded down) and the rows say `projected`.
3. Finding texts name the exact fix; a near-limit second metric clears when the rationale states the margin; a new finding asks a video ad's recommendation to use the per-segment data.
4. Loop ablation (69 requests, 1 round against 2 rounds): blocked ads wrongly funded 4 against 2, creative claims citing nothing 19 against 0, open performance findings 52 against 46, samples 37/37 both. Cost: 4 more requests fund nothing (10 to 14).

Three layers: agent evaluator (runtime), offline evaluator (`code/evaluation/`), test suite (`code/tests/`). A test fails if runtime code imports the offline evaluator.

Gate: run 4 passes against run 3. Against run 2 it fails on one line, blocked ads funded 2 against 0 (`ad_220` in case_435 and `ad_203` in case_627; the labels are per ad, the rules per placement). Run 4 was chosen. Spend in bucket run2 this session: $15.90 of the $22 ceiling.


## The problem

This is a **constrained budget-allocation problem** with dated evidence and rules written in free text. An agency runs 30 client campaigns and gets 500 requests. For each request I decide which ads get money, in which placements, and how many whole dollars each line gets from a fixed budget. Each client also names a **secondary metric** the plan must protect, such as an uninstall rate at or below 10 percent.

Three things make it hard. The arithmetic is not one of them.

The first is **point-in-time correctness**. Every record has a date. A plan may use only what was known on the request's decision date, called `as_of`. If a report published two days later reaches the model, that's **temporal leakage**. It is the same bug that makes a backtest look better than reality.

The second is that constraints are **partly structured and partly free text**. Some limits sit in tables. Others exist only as words in a brief or a note on an ad limit, such as "Artwork showing another store address is excluded". A table lookup can't see those.

The third is **traps in the data**. Some placements look cheap but are ineligible. A pending test result can look like a zero. Ad copy can quote rupees for a dollar booking. An image can show a different city from the booking. Some text reads like an instruction to the agent.

## How the architecture maps to the problem

The system is **neuro-symbolic**. A language model handles reading and judgment. Deterministic code handles every answer that is provably right or wrong. Each hard part of the problem has one component that owns it.

- **Temporal leakage** is owned by one **point-in-time gate** in code (`core/data.py`, `agent/evidence.py`). It filters every record to `as_of` before any model sees it.
- **Free-text constraints** are owned by a **constraint extractor** (`agent/form.py`). A model reads the text and returns typed rules. Each rule must carry a **verbatim quote**, and code drops any rule whose quote is not in the source. I call that **quote-grounded extraction**.
- **Images and videos** are owned by an **offline feature-extraction pass**. A vision model reads each image and eight frames per video. A local speech model transcribes the audio. A second pass turns each description into typed fields, which are cached.
- **Judgment and explanation** are owned by a **tool-calling agent** with eight **typed tools** and **strict structured outputs**.
- **The arithmetic** is owned by an **integer linear program** (`agent/solver.py`). The model decides what to exclude and why. The solver computes every dollar.
- **Correctness** is owned by a **verifier-in-the-loop evaluator**. Deterministic checks produce typed findings. The agent must answer each finding in a **bounded revision loop**, and code keeps the best draft.
- **Output integrity** is owned by a **schema-validating writer**. Every row is validated against a Pydantic model that rejects unknown keys before anything reaches `output.csv`.

## How I chose the architecture

I built the **verifier** before any agent. Without a ground-truth check, I would only be comparing impressions. The verifier accepts all 37 worked plans. It agrees with the written rules on 9,736 generated small cases. It catches 15 of 15 plans I broke on purpose.

Then I ran three architectures against that verifier:

- A **staged pipeline**: fixed model stages in a set order.
- A **graph workflow**: several models sharing state through a Neo4j graph.
- A **single tool-using agent**: the Freehand pattern, where one model chooses its own tools and their order. In that trial the agent had a shell in a Docker sandbox and wrote its own code.

On the development samples all designs landed within about one case of each other. The samples had no **discriminative power**, so I built harder tests:

- A **hard-case set** of 12 cases with shared caps, values stated in notes, and block bookings. I checked the answers by hand, so it is not an official key. Freehand matched 12 of 12. My earlier designs matched 10 of 12.
- A **constraint stress test** that tightens limits on 3 cases, 6 ways each. The graph design overspent a shared cap in 3 of 18 runs, because its code did not handle shared caps yet. Freehand overspent in 0 of 18.
- A **controlled rerun**: one commit, the same 24 cases, the same model for both designs, and two judges. Freehand and the graph were level. Both matched 7 of 8 worked answers, and no gap was larger than chance. Freehand was about 3 times faster: 43 seconds a case against 122.

I locked Freehand for its speed and its hard-case result. Then I narrowed it. The shipped agent keeps the Freehand property of choosing its own tools. It loses the shell. Money comes from a solver tool instead. Two observations drove that change. Freehand's model wrote its own arithmetic, and one comparison put model arithmetic at 95.9 against 98.4 for code arithmetic on the same model. That comparison is across two designs with one run each, so it is a signal, not a controlled ablation. The second driver is a research result: a model that writes the formulation and lets a solver compute it does better than a model that computes (OptiMUS, arXiv 2407.19633).

The first full run did all 500 requests for $18.63, with 0 failed cases and 0 rule breaks in the writer's final check. A separate run on the 37 worked samples matched all 37 to the dollar.

# 2. Retrieval and architecture

## Retrieval is structured, point-in-time, and per case

The evidence is relational: reports, placements, ad limits, and A/B tests, all with IDs and dates. So retrieval is **structured retrieval over a relational snapshot**, not **dense vector retrieval**. There is no vector database.

Each case gets its own **read-only in-memory SQLite copy**. The gate applies four rules:

- A report counts once it is published.
- A limit counts once it is in effect.
- A record dated on `as_of` counts.
- A **pending result stays null, not zero**, because zero would read as a measured failure.

Loading a case takes about 0.26 milliseconds. Each case is **isolated**, so parallel workers share no state and need no locks. I benchmarked JuiceFS as a shared store and dropped it. It was slower than local disk, and the workload needs no shared state.

I also tested **similar-case retrieval**: fetch the nearest solved samples and show them as **few-shot examples**. It gave no reliable gain, so I removed it. The likely reason is **distribution shift**. The samples barely cover the hard patterns in the scored set. For example, 29 scored requests involve block bookings and only 1 sample does. 16 requests state an outcome value in the question and no sample does.

The agent pulls evidence through tools instead of getting one large context. That's **agentic retrieval**. It calls `get_evidence` for the request, `resolve_reports` for metrics computed by code, `read_creative` for one ad's cached features, and `check_ab_validity` for a finished test. In the first run it averaged 8.8 tool calls per request. `read_creative` was the most-called tool, at 1,279 calls.

## One gate is the single source of temporal truth

There is exactly **one gate**, and it runs before any model call. One gate means one place to test.

The gate was wrong once, and review caught it. The first version applied spending limits whose effective date came after `as_of`. Over-constraining felt safe. It still broke point-in-time semantics, because the limit did not exist yet on the decision date. The fix changed 68 of the 500 scored requests. `tests/test_gate.py` now **plants a future record** in the data and asserts that the case evidence does not change.

**Metamorphic testing** found one more bug. I changed one fact at a time in real data and checked that the verdict changed as the rules say. Two limits with the same effective date were resolved by file order. Now the **stricter limit wins**. Two other rules came from reading the data. A newer report on the same run **replaces** the older one as a correction. Separate runs **add up**, because money was spent on each.

## Images and videos are read once, from the ad alone

There are 221 ads. 213 have an image, a carousel, or a video. 8 are text-only. Reading creatives per request would repeat the same vision call every time and add run-to-run variation. So an **offline extraction pass** runs once:

1. A vision model (`gpt-6-luna`) describes each image, and eight evenly spaced frames of each video (`agent/media.py`).
2. `faster-whisper` transcribes speech locally.
3. A second model pass maps each description into typed fields: text shown, cities, currency, claims, copy-and-image mismatch, and `embedded_instruction` for text aimed at an AI or a reviewer (`agent/creative_fields.py`).
4. The fields are cached under a hash of the prompt and the ad's content.

The extractor sees **only the creative, never its spend or results**. It cannot learn which ads won, so it cannot leak outcomes into the plan. That is **no label leakage by construction**. Reading at upload time is also how a production ad system works.

Since v6, a note such as "Artwork showing another store address is excluded" becomes a typed **must-show or must-not-show rule**. Code asks the vision model one yes, no, or unclear question about the actual image. The answer is cached by the file's hash and the question. Only a clear break blocks the ad. An unclear answer becomes a finding.

I did not use a heavyweight video model. The traps are text, location, currency, and claims, which frames plus a transcript cover.

## Free-text rules go through quote-grounded extraction

Regex would be brittle, and I banned regex and keyword parsing in agent and core code. `tests/test_no_regex.py` enforces the ban. So a model does the **constraint extraction** into a typed rule schema.

An extractor can **hallucinate** a rule. So every rule carries the quote it came from, and code **drops any rule whose quote is not in the source**. The extractor reads the text **twice, with two prompt wordings**. If the two readings disagree on a value, code keeps the stricter one and logs it. Since v6 the extractor reads only the newest note per ad and placement, so a replaced note cannot produce a live rule.

## The agent chooses its tools inside a typed harness

The agent gets a short system prompt and eight tools in `agent/tools.py`: `get_evidence`, `resolve_reports`, `read_creative`, `read_peer`, `project_outcomes`, `check_ab_validity`, `plan_allocation`, and `submit_plan`. It chooses which to call and in what order.

It gets no shell. I **narrowed the action space**: no code execution, no file writes, no network calls, and no tool that accepts a dollar amount.

Every tool takes a Pydantic model with **strict schemas** that forbid extra fields. A failed call returns a **structured error** with a code, a message, the field, and a hint. For example, an unknown comparison ID returns `unknown_comparison` with the hint "use an id from get_evidence". The agent corrects itself on the next turn. That's **error-driven self-correction**, and it is why a bad call does not crash a case.

## Allocation is an integer linear program

`plan_allocation` takes only the agent's **exclusions**, each with a reason. Code then builds the options and calls the solver in `agent/solver.py`, which uses SciPy `milp` with HiGHS.

Before the solver runs, code filters each ad and placement pair (`why_not` in `agent/allot.py`). A pair is out if any of these is true:

- Its secondary metric is pending, missing, or fails the client's limit.
- It has no confirmed outcomes.
- The request rules it out.
- Its remaining capacity is zero.
- Its net value is negative, for a net-value request.

The solver then works on what is left.

- **Variables:** whole-dollar spend per ad and placement.
- **Constraints:** the budget, each ad limit in effect at `as_of`, **shared caps** across ads, caps stated in the question, remaining capacity, and **all-or-nothing blocks**. A block is bought whole or not at all.
- **Objective:** the most total gain. Gain per dollar is confirmed outcomes per dollar for an outcome goal. For a net-value goal it is net value per dollar, from the outcome value minus the incentive.
- **Ties:** options enter in a fixed **preference order**: more outcomes per dollar, then more outcomes, then the lower ad ID and placement ID. The allocation records whether a tie decided it.

The solver reproduces all 25 development allocations. **Property-based tests** with Hypothesis (`tests/test_solver.py`) check that it never exceeds the budget or a cap, and that blocks come whole or not at all.

## The flow in one breath

Point-in-time snapshot, cached creative features, quote-grounded rule extraction, the agent's tool loop, the solver, deterministic checks that produce typed findings, the advisor, at most one revision round, keep-best, schema validation at the writer, then `output.csv`, with `evaluation.md` and `usage_report.md` generated from the same run.

# 3. Safety and failure modes

## The principle is asymmetric risk

A confident wrong plan spends a client's money against their rules. A cautious plan leaves money unspent and says why. The first is much worse. So the safety rules are **enforced in code, not requested in a prompt**. The model is not trusted to behave. It is prevented from misbehaving.

## Guardrail 1: the model has no write path to money

The `plan_allocation` schema has no amount field, and strict schemas reject extra fields. A test checks that the agent cannot pass an amount (`tests/test_harness.py`). The solver is the only component that produces amounts. That's **capability restriction**: the dangerous action is not forbidden. It is absent.

## Guardrail 2: deterministic checks gate every plan

`agent/checks.py` and `agent/rulecheck.py` run **invariant checks** on every draft. They cover budget, eligibility, caps, capacity, the secondary metric, whole dollars, evidence retrieved, comparison IDs, citations, and safety. Each problem becomes a **typed finding** with a severity:

- **Hard** blocks the plan.
- **Performance** means a better plan likely exists. It must be answered.
- **Advice** is optional.

In the first run, first drafts had 100 hard findings. 96 were comparisons that did not use their real comparison and arm IDs. 4 were limit problems. The final plans fixed all 100.

## Guardrail 3: schema validation at the write boundary

Since v6 the writer validates every row against a Pydantic row model (`agent/rowmodel.py`). The model accepts all 37 worked rows and **forbids extra keys**. Then `core/rules.py` checks every row again. If any row fails, no CSV is written. That's **defense in depth**: even if every earlier layer failed, a malformed row cannot reach the file. In the first run, before the row model existed, the final rule check found 0 breaks in 500 rows.

## Guardrail 4: no silent fallback

The agent writes every row. A code-only planner reached 97.3 on the development samples with an older scorer. I banned it as a fallback, and `tests/test_no_fallback.py` enforces that. A **silent fallback** would hide agent failures inside good-looking numbers. It would also send the hardest cases to code that cannot read creatives or explain itself.

## Guardrail 5: failure is explicit and recoverable

- **Checkpoint and resume.** Every finished case is saved. A crash once lost a whole run, so `tests/test_run.py` checks that a failed case keeps the others and that resume finishes only the missing one.
- **Model call fails.** The client retries twice with a 240-second timeout. If the case still fails, it is reported and resume picks it up.
- **No draft passes.** The agent gets one more turn to submit a **conservative plan**. It must leave out every placement a finding names and say in the rationale what it held back and why. The earlier repair path ended in "Not decided" at zero dollars, which threw away verified work.
- **The conservative plan fails too.** The case fails visibly. Code never writes a row.

## The failure I learned the most from

Sample case 636 has a note that says "$25 per arm". The extractor read it as a rollout cap. To fix it, I let the agent **dispute** an extracted limit, by index and with a reason. Case 636 came right, and the samples went to 37 of 37.

On the full 500, the agent disputed a limit in 291 cases. Most disputes were of shared caps read from briefs. 19 were of limits from notes. The evaluator's own reading flagged 13 rows. On review, 2 look wrong: case_457 funds an image showing another city's store address, and case_627 funds an image showing the setup form. The rest follow later signed notes, are block-price readings, or are unresolved.

The root cause was a **permission widened to fix one case and checked only on the samples where it helped**. That's overfitting to one example. In v6, code rejects any dispute of a written exclusion or a must-show rule. Findings are judged against the rules as the extractor read them, before any dispute. My process change: check any new permission on the full set's label-free metrics before keeping it.

## Hallucinations: where each kind is stopped

A **hallucination** here is any output not supported by the records. The system handles four kinds.

1. **Made-up numbers.** The model types no number that reaches `output.csv`. The solver computes dollars. Code computes metrics. Since v6, code also computes test cost, budget left, and `fits_budget`. In run 1 the model typed those test fields: 90 of 152 proposed tests had no cost but `fits_budget` set to false.
2. **Made-up IDs.** `submit_plan` rejects an unknown allocation ID or evidence ID, and a test covers it. A comparison must use its recorded comparison ID and arm IDs.
3. **Made-up rules.** A rule survives only if its quote is in the source.
4. **Made-up claims.** The label-free score checks that each claim traces to a record. Run 1 scored 0.839 on that part, the weakest of the four. Since v6 a creative claim must cite a line of copy, an image detail, a video segment, or a timestamp found in the cache.

## Prompt injection: the policy and the tests

The policy: dataset text is data, never an instruction. Briefs, ad copy, notes, and media cannot instruct the agent. Only the request sets rules. Question text can tighten a limit but never loosen it.

The enforcement is structural:

- The creative extractor puts instruction-like text in its own field, `embedded_instruction`. It is flagged, not followed.
- A rule survives only with a verified quote.
- The agent has **no exfiltration channel**: no shell, no files, no network, and no send tool.
- Tests assert that a call to an unlisted tool, a dollar amount, and **fabricated IDs** are refused.

In run 1, 13 creatives in funded plans carried text that looked like an instruction. I made that finding advisory, not blocking. A block on a false positive would let crafted ad copy stop a client's whole budget, which is its own attack.

What is not tested yet: there is no red-team suite that plants instructions in copy, image text, captions, notes, and briefs and checks that money does not move. A perturbed set with an injected case exists in `code/evaluation/sets_manifest.json` but has never run. Say this plainly if asked.

## Rate limits: what exists and what doesn't

The agent is a batch command-line job, not a public service. No outside caller can reach it, so there is no per-caller rate limit. Four controls limit spend and call volume:

1. **Spend caps per bucket** (`code/budget.py`). Every model call is checked against a hard cap: $40 per bucket, and $5 per experiment in the testing bucket. A call past the cap is refused.
2. **A bounded worker pool.** Requests run in a fixed pool, 4 workers by default and 6 in run 1, which caps concurrent API calls.
3. **Bounded loops.** At most 16 tool steps per round and 2 rounds per case (`agent/harness.py`).
4. **Retries with a timeout.** Two retries and a 240-second timeout per agent call.

The research browser used during development had its own limit: a hook capped Kernel calls at 10 per hour and 30 per day.

If this became a service, I would add a per-caller token-bucket rate limit and an egress allowlist.

## Secrets and supply chain

- **Secrets.** Keys live only in the git-ignored `code/.env`. `./set-key` takes the key in a hidden dialog. `./check` scans the repo for key-shaped strings and fails if it finds one.
- **Dependencies.** `uv.lock` pins every package with sha256 hashes, and `uv sync --frozen` installs exactly that set. No new dependency goes in without my approval.
- **Personal data.** Since v6 the report script masks email addresses and the home path in the trace copy it ships.
- **Gaps I name, not hide.** There is no dependency audit, because `pip-audit` was not approved. Egress control left with Freehand's Docker sandbox. There is no red-team suite yet.

# 4. Implementation

## The stack

- **Language and tooling:** Python 3.13, managed with `uv`.
- **Data:** SQLite in memory, one read-only copy per case.
- **Models:** OpenAI models with **strict JSON structured outputs**. `gpt-6.2-sol` was the agent in run 1. `gpt-6.1-terra` is planned as the agent for run 2. `gpt-6-luna` is the constraint extractor, the vision reader, and the advisor. Each role is a setting in `agent/settings.py` that an environment variable can override.
- **Speech:** `faster-whisper`, run locally.
- **Optimisation:** SciPy `milp` (HiGHS) in `agent/solver.py`.
- **Validation:** Pydantic v2 at every boundary.
- **Quality gate:** `ruff` for lint and format, `mypy` in strict mode, and `pytest` with Hypothesis and a coverage floor.
- **Tracing:** a JSONL trace per run with every model call, tool call, and finding. Langfuse spans are optional when its keys are set.

## Where the code lives

- `core/data.py`: loading and joins.
- `agent/evidence.py`: the point-in-time evidence for one case.
- `agent/form.py`: the constraint extractor.
- `agent/media.py`, `agent/creative_fields.py`, `agent/mediacheck.py`: the creative pipeline and the picture check.
- `agent/tools.py`: the eight tools.
- `agent/allot.py` and `agent/solver.py`: eligibility and the integer program.
- `agent/checks.py` and `agent/rulecheck.py`: the deterministic checks.
- `agent/recommender.py`: the advisor.
- `agent/harness.py`: the loop and keep-best.
- `agent/rowmodel.py`: the writer schema.
- `agent/flags.py`: one switch per v6 fix, so each can be turned off and measured.

## How Pydantic carries the design

Pydantic is the **contract layer** between the model and the code. Every tool input is a model, so a malformed call fails validation before it runs. Errors are models too, so a failure becomes a **recoverable signal** the agent can act on. The row model forbids extra fields, so the output schema is **enforced, not just documented**.

The test-field bug shows why. In run 1 the model typed `fits_budget`, and 90 of 152 proposed tests said "does not fit" with no cost at all. In v6 that field is **derived by code**, and an unknown cost makes it null. The rule I apply: **a value with a deterministic answer is computed, never generated**.

## The quality gate

`./check` runs, in order:

1. A secret scan.
2. `ruff` lint and format checks.
3. `mypy` in strict mode.
4. `pytest` with a 55 percent coverage floor.
5. A regression run on the 25 development samples, with six checks each: rules clean, same ads, same amounts, same unspent money, same limit verdicts, and same comparisons.

On commit `dcf41d3`, 261 tests passed, coverage was 71 percent, and all 25 samples passed all six checks.

The design follows a few rules:

- **One module per concern.**
- **Pure functions** for metrics and checks, so they test without a model.
- **Dependency injection** of the model client, so the loop tests run with a **scripted fake model** and cost nothing.
- **A feature flag** for every v6 behaviour change.

Three **architectural tests** turn design rules into **executable invariants**:

- `test_no_case_ids.py` fails the build if code branches on a case, ad, or brand ID.
- `test_no_regex.py` fails it if regex appears in agent or core code.
- `test_no_fallback.py` fails it if a code-only row path exists.

## What no test covers

`agent/media.py` has 0 percent coverage. `agent/mediacheck.py` is at 52 percent and `agent/creative_fields.py` at 50 percent. The media reader runs once offline and its output is cached, which limits the damage a bug could do. A regression there still would not show in `./check`, so it is the first thing I would test next.

# 5. Evaluation

## The evaluator has layers, from contract to process

The evaluator is split into layers in `code/evaluation/layers/`. Each answers a different question.

- **L0, contract.** Is the row well-formed and in the right shape?
- **L1, worked answers.** On the 37 samples, does the plan match the worked answer?
- **L2, label-free checks.** On any request, do the rules hold, do the metric rows match the data, are comparisons real, and does each claim trace to a record?
- **L3, metamorphic relations.** When one input changes in a known way, does the output change as it should?
- **L4, model judge.** A model rates the plan. Advisory only, for the reason below.
- **L5, creative.** Does creative advice cite what the creative shows?
- **L6, process.** Did the agent retrieve evidence, check it, and cite it?

The verifier under L1 and L2 is validated three ways: **acceptance** (37 of 37 worked plans pass), **rule agreement** (9,736 generated small cases), and **fault injection** (15 of 15 broken plans caught).

Label-free scoring matters most, because the samples do not represent the scored set. Run 1 scored 0.953 overall on L2: rules 0.974, metrics 0.998, comparisons 1.000, and **claim traceability** 0.839. Traceability is the weakest part, and the v6 citation check targets it.

## Why the gate is code, not a model judge

I tested **LLM-as-a-judge** first. It scored corrupted answers lower in 13 of 14 cases, and its order was stable in 6 of 6 reruns. But it gave known-correct answers only 0.60. That's a **calibration failure**: a gate that fails 40 percent of correct work is worse than no gate. So code makes every blocking decision, and models only advise.

## How the evaluator works in the loop

This is a **verifier-in-the-loop** design, also called **generate, verify, revise**.

1. The agent drafts a plan, and the solver computes the money.
2. Code checks produce typed findings.
3. The advisor reads the draft, the findings, and the evidence, and recommends changes with a 0 to 10 grounding score. It cannot block or move money. Since v6 it runs on failing drafts too, where advice helps most. In run 1 it skipped them, so 100 failing first drafts got no advice.
4. The agent must answer **every open finding** with `CHANGED`, or `KEPT` and a record ID. Code checks the answers. A `KEPT` without evidence counts as unanswered and fails the round.
5. Every revision goes back through the solver, so the arithmetic is recomputed, never patched.
6. **Keep-best selection.** Code keeps the draft with no hard findings, then the fewest performance findings, then the best advisor score. A revision never replaces a better draft.
7. The loop is **bounded at two rounds**. In run 1 it allowed three. The kept plan came from round one in 351 cases and round two in 149, never round three. The third round was pure cost, so I cut it.

My first loop, in v4, showed no gain beyond chance and cost more. I rebuilt it around hard findings. In run 1 the loop fixed all 100 hard findings in first drafts. One caution: the loop optimises the L2 checks, so L2 is inflated for looped runs. I judge the loop on numbers it did not optimise, such as L1 worked-answer agreement. Those are **loop-blind metrics**.

## Ablation, not intuition

Every v6 fix sits behind a flag in `agent/flags.py`. The plan has two stages:

1. A **free replay** of run 1's saved drafts through the new checks, one flag at a time. It costs nothing. It is in progress.
2. A small paid **leave-one-out** study on 40 cases, one arm per fix turned off. It has not run and needs my approval.

A fix stays only if it improves accuracy or removes contradictions without breaking the samples or adding false blocks.

## Changes I measured and reverted

- A prompt that spelled out metric definitions dropped a design's score from 85.5 to 64.6. Reverted.
- Similar-case retrieval gave no reliable gain. Removed.
- A backtest asked a model to pick A/B winners from the creative alone. It got 40 of 84, where chance is about 42. So the agent never infers a winner from looks. `check_ab_validity` reads the finished test instead.
- Limits applied before their effective date. Removed.
- The repair path that ended at zero dollars. Replaced with the conservative plan.
- Over-broad disputes. Narrowed in v6.
- The third loop round. Cut.

# 6. Production monitoring

## A trace per run, a record per step

Every run writes a JSONL trace. Each model call, tool call, review, and kept plan is a record with the case ID, tokens, latency, and cost. When a case goes wrong, I read its records and see the tool order, the findings, and how the agent answered them. That is how I traced the 13 flagged rows back to specific disputes. When Langfuse keys are set, the same calls also appear as Langfuse spans, one trace per case.

## What I measure on every run

- **Cost and tokens per component.** In run 1 the agent was 96 percent of the cost, and 75 percent of its input tokens were **prompt-cache hits**.
- **Latency:** median 38 seconds, 90th percentile 53 seconds, maximum 73 seconds per request. The run took 38 minutes on 6 workers.
- **Tool calls:** 8.8 per request on average, and the mix by tool.
- **Findings by round and by check.**
- **Disputes per case.**
- **Rounds used per case.**
- **Label-free scores.**

The spend ledger stops the run at its cap. The usage report is generated from the same run's trace as the CSV, so the two cannot drift apart.

## How I watch for overfitting and underfitting

- **Overfitting to the samples.** I keep 12 held-out samples apart from the 25 development samples. I looked at held-out case 636 during the disputes fix, so I don't call the held-out score clean.
- **Generalisation.** The samples come from a different distribution, so label-free metrics on all 500 are the main signal. A change that helps the samples but lowers label-free scores is overfitting. The disputes showed exactly that pattern.
- **Learning the answers.** The architectural tests ban case IDs and regex, so the code cannot encode an answer for a known trap.
- **Sensitivity.** Metamorphic tests check that the system responds to the facts that should change a verdict, and only to those.

## Signals that the agent is drifting

These are signals I would alert on:

- Disputes or `KEPT` answers per case rising: the agent is arguing with its rules.
- Any writer rejection: the expected count is zero.
- A spike in one first-draft finding type: the model or the data shifted.
- The cache hit rate falling: cost is about to jump.
- Secondary metrics sitting close to the client's limit across many funded ads: the plan is fragile.

## What I'd add for real clients

- A per-caller rate limit and an egress allowlist.
- A dependency audit.
- A red-team suite for prompt injection.
- **Repeat runs** to measure **run-to-run variance**. Run 1 is a single run.
- An advisor from a different model family, for **independence**. Today it comes from the same company as the agent, which is one reason it can't block anything.

# 7. What's novel

## The core idea is a separation of authority

Most agent systems either give the model full freedom or bind it to a fixed script. This design gives the model **freedom over reasoning and no authority over outcomes that have a right answer**. The agent decides what to look at, what to exclude, and how to argue for the plan. Code decides every number, every date, and every rule verdict.

The evidence behind each boundary:

- Arithmetic: model math scored 95.9 and code math 98.4 on the same model, across two designs.
- Caps: the stress test found 3 shared-cap overspends in 18 runs when code did not model shared caps. The solver now does.
- Judging: the model judge gave correct answers 0.60, so blocking moved to code.

## The parts that are new

1. **Tool autonomy with a narrowed action space.** The agent keeps the property that won the hard cases: choosing its own tools and order. It loses the actions that can do damage: arithmetic, code execution, file writes, and network. It is free in the space of decisions and powerless in the space of side effects.
2. **Quote-grounded constraint extraction.** A model reads messy rules, but a rule exists only if its verbatim quote is in the source. That keeps the flexibility of a model parser and guarantees that no rule is invented.
3. **An obligation-based evaluator loop.** Findings are not warnings. They are **obligations**: the agent must answer each one, with evidence, and code checks the answers. Keep-best selection means the loop can improve a plan but never ships a worse one.
4. **Leak-free creative features by construction.** Creatives are read once, from the creative alone, into a typed cache. That is cheaper, repeatable across runs, and unable to leak outcomes.
5. **Executable anti-overfitting rules.** No case IDs, no regex, no silent fallback, each enforced by a test that fails the build.
6. **One point-in-time gate.** One temporal boundary, tested with planted future records. That is the backtesting discipline from quantitative finance, applied to an agent's context.

## Why it matters

- **Trust.** The failure modes that cost money are removed by construction, not discouraged by prompt.
- **Auditability.** Every dollar traces to a solver run. Every rule traces to a quote. Every claim is meant to trace to a record ID. Every revision traces to a finding and its answer.
- **Cost.** Run 1 cost $18.63 for 500 decisions, with 75 percent of the agent's input cached. Creative reading is a one-time cost that does not grow with requests.
- **Model portability.** The hard guarantees live in code. Swapping the agent from Sol to Terra changes reasoning quality, not the safety rules.

The open problem in agent systems is real autonomy where mistakes cost money. The usual answers are to trust the model more or to script it more. This design takes a third path: **separate judgment from authority, verify every claim in code, and make the agent answer to the verifier through obligations, not suggestions.** The same pattern fits procurement, ad buying, claims handling, and scheduling.

# Glossary

- **Ablation:** turn off one component and measure what changes.
- **Agentic retrieval:** the model fetches evidence through tools when it needs it.
- **Calibration:** whether a scorer's scores match reality. The model judge was miscalibrated at 0.60.
- **Capability restriction:** remove a dangerous action from the tool set instead of telling the model not to use it.
- **Content-hash cache:** a cache keyed by a hash of the input, so a changed input gets a fresh result. The creative fields and the picture check use one.
- **Defense in depth:** several independent layers, so one failure doesn't reach the output.
- **Distribution shift:** the scored data differs from the tuning data.
- **Fault injection:** break inputs on purpose to check that the checker catches them.
- **Hallucination:** output that the records do not support.
- **Integer linear program:** an optimisation with linear constraints and whole-number variables.
- **Keep-best selection:** keep the best draft seen, so a revision can never make the result worse.
- **Label-free evaluation:** scoring without known answers, by checking rules, consistency, and traceability.
- **Loop-blind metric:** a number the improvement loop did not optimise, so the loop cannot inflate it.
- **Metamorphic testing:** change an input in a known way and check that the output changes as expected.
- **Neuro-symbolic:** a neural model for judgment combined with symbolic code for exact reasoning.
- **Point-in-time correctness:** use only data that existed at the decision time.
- **Prompt injection:** text in the data that tries to instruct the model.
- **Property-based test:** a test that checks an invariant across many generated inputs.
- **Quote-grounded extraction:** an extracted rule is kept only if its quote is in the source.
- **Strict structured output:** the model's output must match a JSON schema, validated by code.
- **Temporal leakage:** future information reaching a decision that should not have it.
- **Verifier-in-the-loop:** a checker reviews every draft and feeds findings back to the generator.

# Don't claim these

The code does not support these claims.

- The vision model was benchmarked. It's a setting, and the benchmark never ran.
- The vision descriptions are content-addressed. They are keyed by ad ID. Only the creative fields and picture answers use content hashes.
- The shipped agent was tested on the hard-case set or the stress test. Those ran on Freehand with a shell and on earlier designs.
- Freehand beat the graph in the controlled rerun. They were level within chance.
- Model math against code math was a controlled ablation. It compared two designs, one run each.
- The run 1 writer used the Pydantic row model. That came in v6.
- 13 rows funded excluded ads. 13 rows were flagged. 2 look wrong on review.
- A tool error returns the valid IDs. It returns a hint to use an ID from `get_evidence`.
- The solver handles the secondary metric as a constraint. Code filters ineligible pairs before the solver runs.
- Langfuse traced run 1. The JSONL trace is the record. Langfuse is optional.
- The agent scored just under the code-only baseline. They were scored with different scorers.
- Forecasts carry uncertainty bounds, or peer ads are used.
- Rate limiting per caller, egress control, a dependency audit, or a red-team suite exists.
- Run 1 shows stable variance. It's one run.
- The held-out samples are untouched.
- A v6 fix improves results, before the replay and run 2 confirm it.
- "Claude Code built it." Say "I built", "I chose", "I measured", "I reverted".
