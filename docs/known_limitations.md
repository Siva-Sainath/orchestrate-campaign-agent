# Known limitations

Each line has the number that shows it. All numbers come from the run files named in `docs/run_choice.md`.

- The real score is UNKNOWN. Only the 37 worked samples have answers, and the system was tuned on them.
- The 14 picture labels (`code/tests/golden/pictures.json`) are by-eye, by Claude, per ad and not per placement. Run 4
  funds 2 of the 10 "blocked" ads, and the labels cannot say whether those two are wrong.
- 14 of 500 requests fund nothing. Most hold back because the picture check finds no ad that shows the required
  element; 2 of the 9 labelled fundable cases are still missed.
- Claims and citations are the weakest automated score. The offline evaluator's claims part is 0.807 in run 4
  against 0.844 in run 2. Run 4 has 11 requests with a recommendation that cites nothing (run 2: 7) and 19 with a
  citation not found in the creative cache (run 2: 9). One cause is UNKNOWN; the near-limit rule that asks for the
  margin in the rationale raised the number of claim-bearing rationales from 256 to 359.
- 22 requests report a completed comparison that the code calls invalid. They are reported, not credited. Whether
  that matches what a grader expects is UNKNOWN.
- 28 requests fund an ad that shows prices outside USD. The plan says nothing for some of them.
- Forecast rows: 20 requests carry `projected` metrics. Whether a request asks for a forecast is the agent's
  judgment. One over-use appeared on a slice and was fixed in the prompt (agent-v6); run 4 does not repeat it, but
  there is no label set for it.
- Peer benchmarks: 32 requests cite a peer ad. Code computes the differences; whether the peer is a fair benchmark is
  the agent's judgment, and no peer labels exist.
- The loop gains were measured on one 69-request slice with one run per arm (`docs/loop_ablation.md`). Allocation
  differences between two runs of the same slice were 1 of 50 and 1 of 69, so noise is small for money and larger
  for wording.
- Run 4 changed 21 allocations against run 2 and 10 against run 3. Which of them a grader prefers is UNKNOWN.
- No Anthropic or other second-vendor model checks the OpenAI agent; the advisor is the same vendor.
- No dependency vulnerability scan (`pip-audit` not installed, needs network).
- `code/agent/media.py`, the one-time creative reader, has no test coverage.
