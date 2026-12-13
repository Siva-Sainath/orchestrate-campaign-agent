# Tradeoffs log: free ablation on run 1 (Block 5)

Source: `code/evaluation/ablation.py` on `synthetic_data/v5/run1.csv` and its trace (run 1, before the fixes).
A fix that changes what the model does cannot be replayed without a paid call (no paid ablation arms were
allowed), so those cells say UNKNOWN. Counts are cases of 500 that the fix would have flagged in run 1.

| flag | flagged of 500 (examples) | what is counted |
|---|---|---|
| newest_notes (F1) | 142 (case_50, case_54, case_62) | a superseded note was in effect and shown to the reader |
| must_show_limit (F2) | UNKNOWN | needs the new reader (paid) to find show-rules |
| no_exclusion_disputes (F3) | 8 (case_52, case_93, case_236) | note-excluded placement funded in run 1 |
| pre_dispute_check (F4) | 13 (case_52, case_93, case_138) | stated limit broken in the funded plan |
| writer_limits (F5) | 105 (case_41, case_47, case_52) | row-model or stated-limit failures |
| comparison_rejects (F6) | 22 (case_52, case_58, case_85) | analyzed but invalid comparison |
| citation_check (F7) | 100 (case_41, case_62, case_72) | cites nothing or text not in the cache (advice only for the latter) |
| computed_test_fields (F8) | 91 (case_41, case_47, case_52) | null cost with fits_budget false |
| advisor_on_fail (F9) | 100 (case_41, case_47, case_48) | no round was advised |
| secondary_guard (F10) | 0 | funded without a proven second metric (the verifier already blocked it) |
| safety_claims (F11) | 37 (case_57, case_63, case_64) | recommendation repeats an ad claim |
| pending_and_as_of (F12) | 0 | no brief has a dated line; gate tested in tests/test_gate.py |
| video_segments (F13) | 26 (case_71, case_86, case_126) | cases with segment rows now computed in code |
| metric_rows (F14) | off by default | the 37 worked samples list every result (270 of 270); open decision |
| request_asks (F15) | UNKNOWN | needs the new reader (paid) |

Golden sets (`tests/golden/`, run in `tests/test_golden.py`): notes 30 of 30 correct, citations 15 of 15 correct. Both
are labelled from the spec and the data, and the code was written before the labels were read back, but the notes
labels for real cases are the newest ad_limits row, which is also what `core/rules.current_limit` picks: they test
the reader's input, not a hidden answer. Precision and recall per flag on these sets: 1.0 and 1.0 (false blocks 0).
Single-flag samples-exact runs: UNKNOWN (not run: they would be paid). All flags on: 37 of 37 dollar-exact
(`synthetic_data/v6/samples.csv`).

## Decisions taken and why

- F14 off: the worked samples list a metric row for every result, so trimming rows would move away from them.
- partial_window not produced: no worked sample uses it and `window_days` differs by campaign, not by completeness.
- "Not in the cache" citation text is advice, not performance: 225 of 500 run-1 recommendations paraphrase the
  image instead of quoting it, so a stricter rule would force a second round almost everywhere.
- fits_deadline only from a date the question states; `decision_deadline` is never used (UNKNOWN meaning).
