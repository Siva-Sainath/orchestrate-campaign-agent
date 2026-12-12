# Working rules for this repo (in addition to AGENTS.md)

Mistakes already made here. Each has a test or check named beside it; keep them passing.
1. No rules-only planner, no fallback and no code-written row. The agent writes every plan; code checks it and the
   solver computes every dollar. A case the agent cannot fix is reported and the CSV is not written.
   Test: tests/test_no_fallback.py
2. No regex or keyword parsing of questions, briefs or notes in code/agent or code/core. Check: ruff banned import of `re` there.
3. One as_of gate for every read: limits only once in effect, reports only once published and settled, pending is null.
   Test: tests/test_gate.py (includes a planted future row that must change nothing)
4. No branches or constants keyed on case_id outside tests and test-set files. Test: tests/test_no_case_ids.py
5. Do not tune on the 37 samples alone; they lack the hard patterns. Use the stress slice from the 500.
6. One run is not a result. Repeat, report intervals, recompute every number from its file before reporting.
7. Model choices (agent, vision, judge) are settings, benchmarked before chosen.
8. Never print, log or commit a key. `./check` scans for key-shaped strings.
9. The user decides architecture and anything that changes the output contract. Ask with options and a recommendation.
10. Before building any submission file, read PACKAGING.md and work through it.
