# Run choice: which run is submitted

Chosen: run 4. `output.csv` sha256 `0774308f464a75126761afb9fde97a96dc0f11f7cf44d3b21fadb7f824ee7870`, written by
`python3 code/main.py --bucket run2 --experiment run4 --workers 12 --fresh` at 12:21 to 12:46 IST on 13 Dec 2026,
agent `gpt-6.1-terra`, reader and advisor `gpt-6-luna`, 2 rounds. Code commit `7db5dc9`. Backup:
`~/orchestrate-backups/output_run4_2026-12-13_1246IST_0774308f464a.csv` with its trace. Cost of the run: $8.20.

## Gate output (`scripts/stage_gate.sh`, free)

Against run 3 (PASS):

    money-rule breaks: new 0, old 0
    picture labels: new {fundable_funded 7, fundable_missed 2, blocked_kept_out 8, blocked_funded 2},
                    old {fundable_funded 4, fundable_missed 5, blocked_kept_out 8, blocked_funded 2}
    samples dollar-exact: 37/37
    rows funding nothing: new 14, old 20

Against run 2 (FAIL on one line):

    money-rule breaks: new 0, old 0
    picture labels: new {7, 2, 8, 2}, old {fundable_funded 2, fundable_missed 7, blocked_kept_out 10, blocked_funded 0}
    samples dollar-exact: 37/37
    rows funding nothing: new 14, old 26
    WORSE: picture labels: more blocked ads funded than before

## Why run 4 anyway

- The one failing line is `blocked_funded`: 2 against 0. The two ads are `ad_220` (case_435) and `ad_203` (case_627).
  The labels are per ad. The rules are per placement, and the notes for these two ads name different requirements in
  different placements. The agent funded each ad in the placement whose latest signed note its footage can meet
  (for `ad_203` the generated draft appears from 7.5 s in the cached frame notes). UNKNOWN whether either funding is
  wrong: the labels are by-eye and unconfirmed. Run 3 has the same two.
- Run 4 funds a fundable ad in 7 of 9 labelled cases; run 2 funded 2 of 9 and run 3 4 of 9.
- Run 4 funds nothing in 14 requests; run 2 in 26 and run 3 in 20.
- Money: 0 rule breaks in all three; 571 of 571 funded lines have a confirmed second metric that passes.
- Run 4 adds peer evidence (32 requests cite a peer ad) and projected rows for forecast questions (20 requests).
- Run 4 is worse on citations: 11 requests with a recommendation that cites nothing (run 2: 7; run 3: 6) and 19 with a
  citation not in the creative cache (run 2: 9; run 3: 7). See `docs/known_limitations.md`.

## Not chosen

- Run 2 (`badc0e4`): fewest blocked ads funded, but misses 7 of 9 fundable ads and funds nothing in 26 requests.
- Run 3 (`2b6ffc8`): fails the gate against run 2 on the same line and is worse than run 4 on every other line.

## Packaging

`code.zip` is built from the cleanup commit that follows `7db5dc9`. The commits after `7db5dc9` change no agent or
core behaviour: dead code removed, form models made strict (606 recorded forms still validate), evidence tools
labelled, prose fixed, new tests and offline evaluator parts. Proof: `./check` green, and the gate above.
