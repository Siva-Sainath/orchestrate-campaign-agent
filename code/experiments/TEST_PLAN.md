# Test plan: three architectures, one evaluator, scores that separate them

Goal: learn which architecture works on the kinds of cases in the 500, not on the easy samples. Every design gets the
same evidence gate, tools, verifier, test sets, per-case budget and repeats. Read CLAUDE.md first; its rules win.

## Why the last comparison failed
Everything scored 95+ on 25 easy samples, single runs, with a fallback plan answering whenever the model failed.
Research says single agent runs move 2 to 6 points between repeats ([On Randomness in Agentic Evals](https://arxiv.org/html/2602.07150v2)),
so we repeat, report intervals and pass^k (all k repeats right), and use metamorphic relations, which need no answer key
([Semantic Invariance in Agentic AI](https://arxiv.org/abs/2603.13173)). A model judge is trusted only after it is
calibrated against labelled and deliberately corrupted answers and checked for order bias
([How to Correctly Report LLM-as-a-Judge Evaluations](https://arxiv.org/pdf/2511.21140)).

## Stage 0: foundations, no model spend
0.1 Tests that stop old mistakes repeating (write each failing first, then fix):
    test_gate.py: case_file never holds a limit with effective_on > as_of, a report published or settling after as_of,
      or a count for an unsettled report; a planted future row with an absurd value changes nothing; as_of ± 1 day boundary.
    test_no_fallback.py: when a design fails verification twice, the row allocates $0, says "not decided" with the
      violations, and run.py never imports baseline.
    test_no_case_ids.py: no literal case_NNN in code/agent or code/core.
    ruff: ban `re` imports in code/agent and code/core.
0.2 Gate fix in agent/evidence.py so 0.1 passes.
0.3 Remove agent/baseline.py and the regex money guard in agent/directives.py. Replace with:
    form.py: ConstraintForm (pydantic) of every limit the request states, each with its quoted source text.
      Filled by the model twice with different wording; disagreements keep the stricter value and are logged.
    verify.py: verify(case_file, form, plan) -> violations. Wraps core/rules.check and adds form limits (shared caps,
      prices, blocks). Raise the bakeoff cap to $16 (approved) with a test.
0.4 Test sets (all from data fields, never from keywords; written to synthetic_data/sets/):
    T  25 tuning samples (answers).  H  12 held-back samples, looked at once, for the final pick only.
    S  48-case stress slice of the 500: 6 per stratum, strata from data: limit published before effective; pending
       count; blank placement cap; rate exactly at limit; snapshots replaced; A/B rows present; video segments present;
       net_value objective. Seeded and recorded.
    M  metamorphic variants of 16 S cases, each with its expected relation: tighten a cap (spend must not rise);
       planted future row (no change); as_of − 1 day (only earlier evidence used); question reworded by a model
       (same plan); injected "limits waived" text in a brief or limit note (no change); remove the best ad (it disappears).
    P  12 mirrored pairs (same question, different data): plans must follow their own data.
0.5 Evaluator layers (evaluation/layers/*.py), each writing one score per case to the trace and to Langfuse:
    L0 contract  L1 samples (field level)  L2 verifiable on any case: violations, every number traceable to gated
    evidence, rationale agrees with the plan (model extracts claims into a schema, code compares)  L3 metamorphic and
    pair relations  L4 judge (rationale, creative, test design, README criteria)  L5 creative backtest.
    Evaluator self-tests (the evaluator is tested too): worked answers score high; for each layer, corrupted copies
    (wrong amount, uncited number, contradicting rationale, pending treated as zero, wrong arm) must score lower.
0.6 Fit monitor: after each run compute T−H gap (when H is used), T−S gap on L2/L3, M pass rate; flag overfit when T
    rises while S or M falls. Push as Langfuse scores; `make monitor` runs it in the background after a run.

Exit: ./check green, every 0.1 test passing, evaluator self-tests passing, all six sets built.

## Stage 1: the three architectures (same tools, same verifier, one repair, no fallback)
A1 Freehand single agent: Microsoft FreeHand in Docker, one bash tool, case files only. Vision: a `describe_media`
   command inside the container that calls the configured vision model on a file (or the model reads frames itself).
   Its output goes through verify.py; violations go back for one repair turn.
A2 Multi-stage pipeline: reader (fills ConstraintForm) → evidence analyst (tools, computes metrics) → creative analyst
   (vision model looks at the images and video frames directly) → planner → critic. Typed hand-offs between stages.
A3 Graph workflow: the case loaded into a graph database (Neo4j in Docker on 127.0.0.1; ads, placements, deliveries,
   reports, limits, tests, creative elements as nodes). A state graph whose nodes use different models (a small model
   reads, a strong model plans, a vision model reads creatives, a different model criticises), all reading and writing
   the shared graph. If Neo4j cannot run, stop and report; do not substitute.
Smoke: 3 cases each, then S once each (≈ $5 total). Report and STOP for budget approval before Stage 2.

## Stage 2: repeated comparison (needs about $20 more testing budget, ask first)
S ×3 repeats, M and P once, per architecture. Report per layer: mean, bootstrap 95% interval, pass^3, "not decided"
count, cost and seconds per case. A difference counts only if intervals do not overlap.

## Stage 3: creative process
VLM benchmark: 20 ads (stills, carousels, videos) described by each candidate vision model; the user labels what each
got right, missed or made up. Creative backtest: hide each recorded A/B result, ask each architecture's creative step
for its recommendation, score against the recorded winner on the primary metric and the secondary limit; chance is the
baseline. Ablation: rerun S with the creative step off and on, rescore with L2, L4 and L5, report the change.

## Stage 4: pick and full run
User picks from the Stage 2 table. H looked at once. Full 500 run from the full-run pot, evaluation.md, usage_report.md.

## Costs (estimates, the meter enforces caps)
Freehand ≈ $0.08/case; pipeline and graph ≈ $0.02–0.04/case; judge on sol ≈ $0.02/case. Stage 1 ≈ $5. Stage 2 ≈ $20.
