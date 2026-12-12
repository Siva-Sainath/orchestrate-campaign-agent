# Interview record

How the solution works, every change in order with what it did to the numbers, and the decisions behind it.
Mistakes and evaluator gaps: see the vault note "Orchestrate mistakes and evaluator gaps".

## 1. The flow today (before the redesign)

```
marketing_requests.csv (500 rows)
   │  one row = one client question with as_of date, budget, objective, secondary limit
   ▼
agent/run.py            reads requests, runs one case per worker, writes output.csv + trace.jsonl
   ▼
agent/evidence.py       loads the 8 SQLite tables; case_file() returns only this case's rows up to as_of
   ▼
design (one of):        single.py   one model with tools look_up / preview / submit
                        pipeline.py read_rules → advise, two model calls
                        graph.py    in-memory graph of the case, one model call
                        agentic.py  model queries an in-memory SQLite of the case, check_plan, submit
   ▼
agent/baseline.py       rules-only planner: ranks, applies caps, fills budget   ← to be removed (decision D-15)
   ▼
core/rules.py check()   budget, eligibility, caps, evidence dates; any break → fallback to baseline
   ▼
output.csv row + trace
```

Evaluator today: `evaluation/bench.py` scores a run against the 37 worked answers (money 50, metrics 25,
evidence 10, comparisons 10, unallocated 5; any rule break = 0). Rationale, creative advice and proposed
tests get no score. `evaluation/audit.py` checks all 500 for rule breaks only.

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
