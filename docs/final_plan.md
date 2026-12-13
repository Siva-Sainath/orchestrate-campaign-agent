# Final plan: from run 3 to a staged submission

Written 13 Dec 2026, 11:25 IST, for a Sonnet session to execute. Code freeze 14:30 IST. Close 18:00 IST.
Siva submits. Nothing in this plan uploads or submits anything.

## Rules that override everything here

1. `output.csv` is written only by `python3 code/main.py`. Never edit, patch, merge or post-process it.
   A partial run is an experiment and never becomes part of `output.csv`.
2. Every row comes from the agent. No fallback, no baseline and no code-written row (`tests/test_no_fallback.py`).
3. The schema stays exactly as `dataset/sample_output.csv` uses it. The writer refuses unknown keys, and
   `evaluation/regress.py` fails on any new key. Never add a field that the samples do not use.
4. No regex or keyword parsing in `code/agent` or `code/core`. No branch on a case ID outside tests.
5. Never skip, weaken or delete a test to get green. If a test must change because behaviour changed on
   purpose, say so in the commit message and in `log.txt`.
6. Never print, log or commit a key. Never commit `output.csv`, run CSVs, traces or generated reports.
7. Paid spend only in bucket `run2`. The budget for this plan is about $10 on top of the $18.40 already spent
   in `run2` (cap $40). Stop and ask Siva if a step would pass $30 in total.
8. Commit with no Co-Authored-By trailer. Push to `origin` and `public`.

## Why the work has been slow, and the faster shape

A full run takes 45 to 80 minutes: about 40 seconds of model calls per request (two rounds, about 8 tool
calls, two reader calls, one advisor call), over 500 requests and 8 workers. Each fix was tested with a full
run, so each loop cost an hour.

The faster shape is: test each fix on a targeted slice of about 40 requests (5 minutes, under $1), and do only
one more full run, with 12 workers.

## Step 0. Run 3 finishes (about 11:40)

Run 3 used commit `2b6ffc8`. It writes `output.csv`, `output.trace.jsonl` and `output.rows.jsonl` at the
repository root. Wait for it. Do not start another paid run while it is running.

```
cd code
PYTHONPATH=core:evaluation uv run python evaluation/regress.py ../output.csv ../synthetic_data/v6/run2.csv --samples ../synthetic_data/v7/samples.csv
cp ../output.csv ../synthetic_data/v7/run3.csv
cp ../output.trace.jsonl ../synthetic_data/v7/run3.trace.jsonl
```

Record the gate result, the picture-label tally and the list of changed rows in `docs/run3_vs_run2.md`.
Read every changed row that funds nothing, and every `WORSE` line. For each real problem: add a regression
test that fails before the fix, fix the code, run `./check`.

## Step 1. Sample check on the current code (about 11:50, about $0.70)

The working tree holds the v8 fixes (reader prompt for creative-kind rules, caption and call to action in the
picture question) plus their 3 regression tests. `./check` passes with 286 tests.

```
cd code
AGENT_MODEL=gpt-6.1-terra uv run python main.py --requests ../dataset/sample_marketing_requests.csv \
  --out ../synthetic_data/v8/samples.csv --bucket run2 --experiment samples-v8 --workers 8 --fresh
PYTHONPATH=core:evaluation uv run python evaluation/main.py score ../synthetic_data/v8/samples.csv
```

The gate is 37/37 dollar-exact and 25/25 on every development check. If it fails, stop and fix before any
full run.

## Step 2. Targeted slice (about 12:00, under $1)

Build `synthetic_data/v8/slice_requests.csv` from `dataset/marketing_requests.csv` (same columns), with:
the 14 cases in `code/tests/golden/pictures.json`, every case that funds nothing in run 2 or run 3, and every
case the gate listed as changed. Run it into `synthetic_data/v8/slice.csv` with `--experiment slice-v8`.
Score it with `evaluation/picture_labels.py` and the rule audit (`evaluation/audit.py`).

Gate for going on: no money-rule break, picture labels no worse than the better of run 2 and run 3 on
`blocked_funded`, and better on `fundable_funded`.

## Step 3. Free fixes that close audit gaps (in parallel with Step 2)

Each one is a check in `code/agent/rulecheck.py` that produces a `performance` finding the agent must answer
(model judgment), computed only from structured fields (deterministic). Each needs a test in
`code/tests/test_planted.py` with a planted case that fires and a clean case that does not.

1. **Language comparison.** When a funded plan credits a comparison whose arms differ in ad copy language,
   check the arms' scope `language` in `case_scopes` against each other. Finding: the comparison mixes
   audience language with copy language.
2. **Peer benchmark.** When a row cites a delivery or outcome of an ad whose `ad_source` is a peer, check that
   the peer's measurement window and success event match the client's. Finding: the peer number is used as a
   benchmark without a comparable window.

If either check cannot be built from structured fields alone, drop it and record why in `log.txt`. Do not
add keyword matching. These checks change agent behaviour, so they must land before the final run, or not
at all.

## Step 4. Final full run (start by 12:15, ends about 12:55, about $8)

Commit the code first, so `code.zip` can name the commit.

```
cd code
AGENT_MODEL=gpt-6.1-terra uv run python main.py --bucket run2 --experiment run4 --workers 12 --fresh
cp ../output.csv ../synthetic_data/v8/run4.csv
cp ../output.trace.jsonl ../synthetic_data/v8/run4.trace.jsonl
PYTHONPATH=core:evaluation uv run python evaluation/regress.py ../output.csv ../synthetic_data/v7/run3.csv --samples ../synthetic_data/v8/samples.csv
```

If the run hits rate limits at 12 workers, stop it and rerun with `--workers 8` (it resumes finished cases).

## Step 5. Choose the submitted run (about 13:00)

Choose by the gate: no contract problem, no money-rule break, samples 37/37, and the best picture-label tally.
If run 4 fails the gate against run 3, choose run 3 (or run 2, by the same rule). The chosen run's CSV must
be byte-identical to the file the run wrote: put it back with `cp` from its backup, never by editing.
Record the choice and the reason in `docs/run_choice.md` and `log.txt`.

The commit that produced the chosen run is the commit to package. Run 2 is `badc0e4`, run 3 is `2b6ffc8`,
run 4 is the Step 4 commit. If it is not HEAD, package from a worktree of that commit.

## Step 6. Reports and code.zip (about 13:10)

```
python3 code/evaluation/report.py --trace output.trace.jsonl --csv output.csv
scripts/stage_code.sh            # writes code.zip; refuses on any key, email or home path
```

Then prove the zip, in an empty folder: unzip, `uv sync --frozen`, `uv run pytest -q`, `uv run python
main.py --help`. Check that `evaluation/evaluation.md` has one verdict per `case_id` (500) and that
`evaluation/usage_report.md` names the trace of the chosen run. Show Siva the file list.

## Step 7. Chat transcript (Siva runs the last part after this session closes)

Write `scripts/stage_traces.sh`. It copies Claude Code sessions `34ce87d7-8873-4580-8929-03817c98595e`
(with its `subagents/`) and `a4887a7d-7803-40f5-9555-77f12420e33d` from `~/.claude/projects/-Users-siva/`,
and Antigravity CLI `brain/9894a20e-d651-4586-8f64-19b19249c445/.system_generated/logs/transcript.jsonl`, into
`agent-trace/claude-code/` and `agent-trace/antigravity/`. It masks every email address, the full name from
`git config user.name`, `$HOME`, the host name and anything key-shaped, then scans the staged copies and
refuses to zip on any hit. It builds `agent-trace.zip`, then:

```
python3 -m zipfile -c chat_transcript.zip log.txt agent-trace.zip
python3 -m zipfile -l chat_transcript.zip
```

`log.txt` must also be scanned. Record the redactions in `log.txt` before zipping. The current session must
be closed first, so its final messages are in the trace.

## Step 8. Docs (about 13:20)

Update `docs/project_report.md` and `docs/interview_script.md` with the chosen run's numbers, each one
recomputed from its file. Update the Obsidian note `~/Documents/Notes/Understanding what I have built.md`.
Use the technical-writing rules: short sentences, one name per thing, UNKNOWN where nothing proves a claim.

## Done means

- `output.csv`, `code.zip` and `chat_transcript.zip` at the repository root, each checked as above.
- `./check` exits 0 on the packaged commit.
- The gate output for the chosen run is in `docs/run_choice.md`.
- Siva has the list of open gaps (below) and has said go before anything is uploaded.

## Known gaps after this plan (say these in the interview, do not hide them)

- The real score is UNKNOWN. Only the 37 samples have answers, and the system was tuned on them.
- The picture labels are 14 cases labelled by Claude by eye, not by Siva.
- Claims and citations are the weakest automated score (0.84 in run 2).
- No dependency vulnerability scan: `pip-audit` is not installed and needs network and Siva's yes.
- `agent/media.py`, the one-time creative reader, has no test coverage.
- One run per configuration. The model is not deterministic.
