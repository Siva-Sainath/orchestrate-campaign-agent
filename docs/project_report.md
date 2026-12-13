# Are the Campaigns Working? Project record

This document records the HackerRank Orchestrate December 2026 project from the first session to now. It covers what you asked, what was built, what each test showed, and what you decided. Read it before the AI interview.

Sources are the session log `log.txt`, the git history, `decisions.tsv`, `code/DECISIONS.md`, the run files under `synthetic_data/`, and your notes "Orchestrate decision history" and "Orchestrate decision sheet". Times are India Standard Time (IST). A figure that no file supports is marked UNKNOWN.

**Status at 13 Dec 2026, about 08:00 IST.** Run 1 finished all 500 requests on `gpt-6.2-sol` for $18.63, with 0 rule breaks in the writer's check. Its output is backed up in `~/orchestrate-backups/`. A background agent is building the v6 fixes; run 2 on `gpt-6.1-terra` has not started. Nothing is submitted. Code freeze is 14:30 IST and the challenge closes at 18:00 IST.

## 1. The challenge

A marketing agency runs 30 client campaigns. There are 500 client requests. For each request you decide which ads get money, in which placements, and how much of a fixed budget each gets. The plan must also protect a second metric that the client names, such as "uninstalls at or below 10%".

Evidence carries dates. A plan may use only what was known on the request's decision date, called `as_of`. A report counts once it is published. A spending limit counts once it is in effect. A record dated on `as_of` itself counts.

The submission has three parts:

1. `output.csv` with 500 rows, one per request, in a fixed column format (`dataset/output_json.md`).
2. `code.zip` with the code, `evaluation/evaluation.md` and `evaluation/usage_report.md`.
3. `chat_transcript.zip` with `log.txt` and the agent traces.

You must build two things: an agent that turns evidence into a plan, and an evaluator. The evaluator checks what evidence the agent used, whether its comparisons support its claims, and whether the plan stays within the client's limits (`problem_statement.md`).

Thirty-seven requests come with worked answers. You split them into 25 development cases for tuning and 12 held-out cases that are looked at rarely (`code/evaluation/sets_manifest.json`).

## 2. How the system works today

The agent is a model with six typed tools. Code does every calculation and every check. A second model gives advice. The agent revises its plan at most once.

```
 Request row        Campaign tables          Ad images and videos
     |                    |                          |
     +------> as_of gate (code) <-------+   Vision + speech, once per ad (gpt-6-luna)
                    |                   |                    |
        +-----------+-----------+       |          Creative fields cache (code)
        |                       |       |                    |
  Evidence pack (code)   Limit reader x2 (gpt-6-luna)        |
        |                       |                            |
        +---------> Agent (gpt-6.2-sol in run 1) <-----------+  via read_creative
                          |
        +-----------------+------------------+
        |                 |                  |
  read-only tools   plan_allocation      submit_plan
  (evidence,        -> whole-dollar      (words, tests,
   reports, A/B)       solver (code)      evidence)
                          |
                Code checks -> findings
                          |
                Advisor (gpt-6-luna), advice only
                          |
          findings left? --yes--> agent answers each one, round 2 (max 2)
                          |no
                Keep best draft -> writer gate (code)
                          |
                output.csv  ->  evaluation.md, usage_report.md
```

One request moves through these steps:

1. **Date filter.** Code reads the campaign tables and keeps only records published and in effect on or before `as_of` (`code/core/data.py`, `code/agent/evidence.py`). Pending results stay empty, never zero.
2. **Creative reading, done once per ad.** Before any run, `gpt-6-luna` described every ad image and sampled video frames. A local speech model transcribed the audio. A second pass turned each description into fields such as the text shown, cities, currency, claims, and any hidden instruction (`code/agent/media.py`, `code/agent/creative_fields.py`). These readings use only the ad itself, never its results, so they cannot leak future data.
3. **Limit reader.** Some limits exist only as words in the question, the brief, or a note on an ad limit. `gpt-6-luna` reads that text twice and returns typed rules. Code drops any rule whose quote is not in the text (`code/agent/form.py`). Since v6, the reader sees only the newest note for each ad and placement.
4. **Agent.** The agent model gets a short system prompt and six tools (`code/agent/tools.py`). It cannot run code or write files.
	- `get_evidence` returns the request, brief, placements, ads, and limits.
	- `resolve_reports` returns each ad's numbers, computed by code.
	- `read_creative` returns the cached creative fields for one ad.
	- `check_ab_validity` returns facts about a finished A/B test and, since v6, a code verdict.
	- `plan_allocation` takes the agent's exclusions and sends them to a whole-dollar solver (`code/agent/solver.py`). The agent never types an amount.
	- `submit_plan` takes the agent's words: comparisons, creative advice, evidence, and rationale.
5. **Review.** Code checks the plan for budget, eligibility, caps, the second metric, evidence use, comparison IDs, citations, and safety (`code/agent/checks.py`). Each problem becomes a finding marked hard, performance, or advice.
6. **Advisor.** `gpt-6-luna` reads the draft and the findings and suggests changes. It cannot move money or block a plan (`code/agent/recommender.py`). Since v6 it runs on every round, failing drafts included.
7. **Revision.** If findings remain, the agent must answer each one as changed or kept, with evidence. Every revision goes back through the solver. There are at most 2 rounds (`code/agent/harness.py`).
8. **Keep best and write.** Code keeps the best draft. If no draft passes, the agent writes one cautious plan. If that also fails, the case fails and no CSV is written. The writer checks every row again and refuses to write unknown keys (`code/agent/rowmodel.py`).

Each v6 fix sits behind a switch in `code/agent/flags.py`, so you can turn one off and measure what it changes.

## 3. Timeline: your questions and what happened

Each entry gives your request, then what was done and what it showed. Requests are condensed from `log.txt` and the chat.

### 12 December

| Time | Your request | What happened |
|---|---|---|
| 18:55 | Set up the challenge page, the HackerRank MCP, and clone the repo. | Repo cloned. MCP added but never signed in. `log.txt` started. |
| 19:02 | Design a workflow where you stay in control and can explain every decision. | Checklist written in your notes. Four open points raised for you. |
| 19:09 | Add pstack skills and a test plan. Explain the problem first. | Problem explained from the data and one sample case. |
| 19:21 | Research architectures and models, audit security, explain the dataset. Money math must not be hard-coded. | Design note with two architectures. Injection scan of the data: 0 hits. |
| 19:23 | Talk to me as a teammate (/bro). | Style saved. |
| 19:26 | How did we decide that? Everything must be tested, evaluated, and logged. | The recommendation was untested. `decisions.tsv` started. |
| 19:33 | Build the verification suite first, benchmark storage, check over- and underfitting. | Rule checker, sample scorer with a held-back set, and a storage benchmark built. 37 of 37 worked plans pass. |
| 19:39 | Is net value per case? Who should produce output.csv? List functions with models. | Net value is per request. The CSV must come from running our code. Function table added. |
| 19:47 | Go deeper on models, settings, and proven architectures for campaign analysis. | Marketing-measurement research added to the design note. |
| 19:52 | Use Kernel for research without wasting credits. Rate-limit the agent. | Kernel MCP added with a call-cap hook. No Kernel calls made. |
| 19:55 | Condense the research so I can choose each part. | Decision sheet written for you to fill in. |
| 20:18 | No Gemini for video. Python with uv. Clean-code rules. Get testing ready. | Clean-code skills, uv, speech model, and unit tests set up. SQLite chosen. |
| 20:22 | What key is needed? Keys only in env files, never in chat. | Empty git-ignored `.env`, read blocked, secret scan added to `./check`. |
| 20:26 | Try the agy tool on a video. | agy read on-screen text well but not audio. Speech handled by faster-whisper. |
| 20:27 | Paste my OpenAI key safely. | `./set-key` takes the key in a hidden dialog. The key was never shown. |
| 20:30 | Set aside credits for testing models. | Spending meter with testing and run buckets. |
| 20:36 | Keep a decision history. $10 testing budget. Generate synthetic data. | Seven data changes with known verdicts. Four rewording settings compared. A tie bug found and fixed. |
| 20:44 | How were synthetic cases scored? Build the program and a trusted benchmark. | Plain-code solver, 100-point scorer, and verifier built. Baseline 97.3 development, 98.1 held-out. |
| 21:30 | Test three architectures with a proper score. Separate agent and evaluator. | Four designs built and scored. About $2.63 spent. |
| 22:02 | Try Freehand properly, check the hard cases, set up Langfuse and a private repo. | 68 cases had future limits applied too early. Fixed. Freehand 12 of 12 on hard cases. |
| 22:30 | Are the mistakes from Freehand? Test under tighter constraints. Check for invented claims. | Freehand broke no money rule. 18 stress runs per design. |
| 23:01 | Why does it work? Add case retrieval and media reading. How do we judge advice? | Retrieval gave no reliable gain. A/B winner prediction was at chance. |
| 23:22 | Benchmark vision models instead of hard-coding one. Enforce clean code. | Vision model made a setting. Benchmark never run. |
| 23:32 | New phased plan, Phases 0 to 12. Catch up first. | Leakage and coverage gaps found. Opus asked for the Phase 0 plan. |
| 23:47 | Ban the rules-only run, regex, and hard-coding. Record mistakes and every change. | `code/DECISIONS.md` written. Ban recorded as D-15. |

### 13 December

| Time | Your request | What happened |
|---|---|---|
| 00:02 | Put the mistakes into skills with tests. Plan fair runs of three designs. Sonnet executes. | `CLAUDE.md` rules tied to tests. `TEST_PLAN.md` written. Executor started. |
| 01:02 | Stages 0 and 1 of the test plan. | One date gate, stated-limit reader, test sets, evaluator layers, and three designs built and run. Testing spend reached $15.32 of $16. |
| 01:03 | Research guardrails. Restructure the repo only after the benchmark. | `PACKAGING.md` written. Restructure gate recorded. |
| 01:54 | Do 8 samples overfit? Where is the edge-case suite? Write a handoff document. | Handoff document written. Untested traps listed. |
| 02:07 | Build plan v2: catch up and give the mistake table. | Found that a crash lost the whole run and the loop could drop a verified plan. |
| 02:26 | Harden: no crash loss, trustworthy Langfuse, README. | Fixed with tests first. Testing cap raised to $40. |
| 02:49 | Make a public fork. | History checked for secrets, fork pushed. Budget solver built. |
| 03:17 | Lock Freehand. | D-19 recorded. |
| 04:42 | v5: build the typed-tool agent and evaluator loop, produce output.csv, do not submit. | Six typed tools, code checks, advisor, and loop built. Old designs removed. Samples 36 of 37, then case_04 and case_636 fixed. |
| 05:45 | Run 1. | 500 of 500, $18.63, 0 writer rule breaks. Samples rerun: 96.4 development, 96.9 held-out. |
| about 05:50 | Is the 3-round cap per case? The client's limits must win. Give a cleaner report and back up the output. | Yes, per case. Output backed up with its hash. |
| about 06:00 | Are we overfitting to the traps we found? How is the math done? | Code does all money math through the solver. Overfitting risks listed. |
| about 06:20 | Read-only audit, questions A1 to F2, with file and line evidence. | Audit answered. Found that disputes could override written client exclusions. |
| about 06:50 | Read-only architecture: diagram and walkthrough. | `docs/architecture.tldraw`, `.png`, and `.md` written. |
| about 07:05 | Is reading creatives ahead of time "time travel"? | No. It uses only the ad itself, never results. Served-version risk noted. |
| about 07:15 | v6 plan: fix every run 1 mistake, test, ablate, then wait for my go. | Plan checked. Multimodal tests and request-ask findings added. Time cut agreed. |
| 07:20 | Proceed with Sonnet, recheck what we missed, generate output.csv, compare with run 1. | Background agent started on v6 and run 2. |
| 07:30 | Build a project website. Then: output.csv must keep the accepted schema at any cost. | Schema check sent to the agent as top priority. Website built and later taken down at your request. |
| 08:00 | Write it properly as a document. | This document. |

## 4. Every test, and what it showed

The tests fall into five groups. Each row says what question the test answered.

### Tests of the checker and the data

| Test | Question it answered | Result | Source |
|---|---|---|---|
| Rule checker on worked answers | Does the checker accept every correct plan? | 37 of 37 worked plans pass | `log.txt`, 12 Dec 19:33 |
| Small-world check | Does the checker match the written rules? | 9,736 small generated cases agree | `code/evaluation/verify_rules.py` |
| Planted breaks | Does the checker catch broken plans? | 15 of 15 deliberate breaks caught | `log.txt`, 12 Dec 19:33 |
| Storage benchmark | Which store is fast enough? | SQLite in memory, 0.26 ms per case. JuiceFS dropped | `code/DECISIONS.md` D-1 |
| Data changes with known answers | Does a plan flip when the data says it should? | 7 kinds of change on 37 cases, expected verdict in all. Found a tie bug, fixed | `code/evaluation/perturb.py` |
| Question rewording | Can a model reword questions without changing numbers? | Numbers kept in all 4 settings | Decision history note |
| Date gate tests | Can a future record reach the model? | A planted future row changes nothing | `code/tests/test_gate.py` |

### Tests of designs

| Test | Question it answered | Result | Source |
|---|---|---|---|
| Plain-code baseline | What score does code alone reach? | 97.3 development, 98.1 held-out (one look). Later banned as a fallback | `code/DECISIONS.md` section 2 |
| Round 1: four designs on `gpt-6-luna` | Which shape works: tools, pipeline, graph, or model math? | Graph, tools, and plain code within one case of each other | Decision history note |
| Hard cases | Do designs get the 12 hardest cases right? | Freehand 12 of 12. Earlier designs 10 of 12 | `code/DECISIONS.md` section 2 row 7 |
| Constraint stress test | Does a design overspend when limits tighten? | Freehand 0 of 18 overshoots. Graph 3 of 18 | `code/evaluation/stress.py` |
| Case retrieval | Do similar solved cases help? | No reliable gain | `code/DECISIONS.md` section 2 row 9 |
| A/B backtest | Can a model pick the winning ad from the creative alone? | 40 of 84, chance is about 42 | `code/evaluation/backtest.py` |
| Stage 1: three designs, one checker | Freehand, pipeline, and graph on the same verifier | See the table below | `synthetic_data/eval/*_S16`, `*_T8` |
| Four-arm rerun | Is Freehand level with graph when the test is fair? | Level. No gap beyond chance | `code/DECISIONS.md` section 4 |
| Budget solver | Does the solver reproduce worked splits? | 25 of 25 development allocations | `code/DECISIONS.md` section 6 |

Stage 1 and the four-arm rerun, from `synthetic_data/eval/*.summary.json`. "Sample score" is agreement with worked answers on 8 development cases. "Label-free" checks rules, metrics, comparisons, and claims without answers.

| Run | Cases | Sample score | Label-free | Cost per case |
|---|---|---|---|---|
| Freehand, 8 samples | 8 | 80.1 | 86.7 | $0.103 |
| Pipeline, 8 samples | 8 | 74.7 | 97.8 | $0.034 |
| Graph, 8 samples | 8 | 83.4 | 98.8 | $0.032 |
| Freehand, `gpt-6.2-sol` (rerun) | 24 | 91.7 | 98.2 | $0.072 |
| Freehand + loop, `gpt-6.2-sol` | 24 | 91.8 | 99.8 | $0.099 |
| Graph, `gpt-6.2-sol` (rerun) | 24 | 89.1 | 96.9 | $0.061 |
| Graph + loop, `gpt-6.2-sol` | 24 | 90.7 | 99.9 | $0.086 |

### Tests of the evaluator

| Test | Question it answered | Result | Source |
|---|---|---|---|
| Judge self-test | Does the model judge score corrupted answers lower? | Lower in 13 of 14. Order stable 6 of 6. Worked answers scored only 0.60 | `synthetic_data/eval/judge_selftest.json` |
| Loop rerun (v4) | Does an improve loop raise accuracy? | No gain beyond chance, more cost | `code/DECISIONS.md` section 4 |

### Tests of the agent and its loop (v5, v6)

| Test | Question it answered | Result | Source |
|---|---|---|---|
| Scripted-model loop tests | Does the loop send back failures and keep the best? | Pass | `code/tests/test_harness.py`, `code/tests/test_loop.py` |
| Tool limits | Can the model call another tool, pass a dollar amount, or cite a fake ID? | All refused | `code/tests/test_harness.py` |
| Row model | Does the row model accept all 37 worked rows and refuse unknown keys? | Pass | `code/tests/test_run.py` and v6 commits 1365ec4, e8c6e29 |
| Golden sets | Do the new note and citation checks label 30 note cases and 15 citation cases correctly? | Built in 8aaf4a9. Your confirmation of the labels is pending | `code/tests/` |

### Full runs

| Run | Model | Cases | Result | Cost | Source |
|---|---|---|---|---|---|
| v5 samples, first | `gpt-6.2-sol` | 37 | 36 of 37 pass. Development 96.2, held-out 95.1 | $1.40 | `synthetic_data/eval/v5-samples.summary.json` |
| v5 samples, disputes on | `gpt-6.2-sol` | 37 | 37 of 37 dollar-exact. Development 96.4, held-out 96.9 | $1.38 | `synthetic_data/v5/samples2.csv` |
| Run 1 | `gpt-6.2-sol` | 500 | 0 failed cases, 0 writer rule breaks, label-free 95.3, 13 rows flagged by the evaluator | $18.63 | `synthetic_data/eval/run1.summary.json` |
| Run 2 | `gpt-6.1-terra` | 500 | Not run yet | UNKNOWN | — |

Run 1 in detail, from its trace:

- 58 cases needed 1 round, 197 needed 2, and 245 needed 3.
- The kept plan came from round 1 in 351 cases and from round 2 in 149.
- First drafts had 100 hard findings: 96 comparison ID problems and 4 limit problems. All were fixed in the final plans.
- The agent disputed a written limit in 291 cases. v6 blocks disputes of written exclusions.
- Of the 13 flagged rows, 2 look wrong (case_457 and case_627), 4 are block-price readings that are probably right, and the rest follow the notes or are UNKNOWN.

## 5. Decisions

You decide architecture and anything that changes the output. Claude proposes. These are the decisions that shaped the system, oldest first.

| ID | When | Decision | Who | Status |
|---|---|---|---|---|
| D-1 | 12 Dec | SQLite, read-only, one in-memory copy per case | Claude, listed as not confirmed in your notes | Active |
| D-2 | 12 Dec | OpenAI models with strict JSON | You (your key) | Active |
| D-3 | 12 Dec | Limits apply only once in effect | You (your correction) | Active |
| D-4 | 12 Dec | 25 development and 12 held-out samples | Claude, listed as not confirmed in your notes | Active |
| D-5 | 12 Dec | Testing and run budgets | You | Changed several times. Now $40 per bucket |
| D-7 | 12 Dec | Vision model is a setting, benchmarked before choosing | You | Setting exists. Benchmark never run |
| D-15 | 12 Dec | Ban the rules-only planner, regex, and hard-coding | You | Active, enforced by tests |
| D-19 | 13 Dec 02:55 | Lock Freehand as the design | You | Replaced by D-21 at 04:29 |
| D-21 | 13 Dec 04:29 | Agent works only through six typed tools | You (v5 plan) | Active |
| D-22 | 13 Dec 04:29 | Code checks plus an advisor, best plan kept | You (v5 plan) | Active. Rounds cut from 3 to 2 in v6 |
| D-23 | 13 Dec 04:29 | Code never writes a row | You | Active |
| D-25 | 13 Dec 04:42 | The agent may dispute a misread stated limit | Claude, to confirm | Narrowed in v6: written exclusions can no longer be disputed |
| D-26 | 13 Dec 04:42 | Creative fields read once per ad and cached | Claude | Active |
| v6 | 13 Dec 07:20 | Fifteen fixes behind switches, two-round loop, Terra for run 2 | You | In progress |

### Where the records disagree

Both sides are shown. None is picked.

1. Your notes list the $65 full-run cap as not confirmed. `code/DECISIONS.md` D-5 records it as approved.
2. Your notes list the 25 and 12 sample split (D-4) and SQLite (D-1) as not confirmed. The decision record treats both as decided.
3. Your notes set a $10 testing budget. The code now caps testing at $40.
4. The decision sheet picks Anthropic models and a "sort and fill" money split. The code uses OpenAI models and an integer solver. No dated decision records the switch.
5. D-19 locks Freehand. D-21 removes Freehand's shell and gives the agent typed tools. The code follows D-21.
6. D-25 says written limits cannot be disputed. The run 1 code allowed disputes of note limits.
7. You asked for rate limits so no outsider can abuse the agent. The code has spend caps only.
8. Your notes still list "apply caps before their effective date?" as open. D-3 settled it.
9. Six of the ten decisions in your notes have a blank "My reason" column. The interview will ask why.

## 6. Open questions and gaps

These items were decided but not built, built but not tested, or required but never discussed.

1. **Personal data in traces.** You asked for your email and personal details to be removed before packaging. Check that the v6 report script does this before you build the zips.
2. **Rate limits.** Only spend caps exist. The project is a command-line tool, so request rate limits may not apply. You have not confirmed that.
3. **Dependency audit.** `pip-audit` was never approved as a new dependency.
4. **Network lockdown.** The Freehand Docker sandbox left with Freehand. Nothing limits network access now.
5. **Forecasts.** The spec asks for uncertainty bounds when a request asks for a forecast. Nothing builds them.
6. **Peer ads.** They are dropped, so a request that asks for peer ideas gets none.
7. **Vision benchmark.** D-7 asked for one. It was never run.
8. **Repeat runs.** `CLAUDE.md` rule 6 says one run is not a result. Run 1 is a single run.
9. **`fits_deadline`.** No worked answer sets it, so the right date to compare against is UNKNOWN.
10. **Served media.** Some notes say "check the media as served". The dataset has one undated file per ad. The code assumes that file is the served one.
11. **Tuning leak.** The creative-fields prompt was adjusted after seeing its output on all 221 ads, scored cases included.
12. **Same-company advisor.** There is no Anthropic key, so the advisor is an OpenAI model like the agent.

## 7. What is left

1. Finish the v6 fixes and tests. A background agent is doing this now.
2. Confirm the golden labels for the note and citation checks.
3. Run 2 on `gpt-6.1-terra`: the 37 samples first, then a 10-case cost check, then all 500 written to `output.csv` at the repo root. The output must match the accepted schema exactly.
4. Generate `evaluation.md` and `usage_report.md` from run 2.
5. Compare run 2 with run 1.
6. Remove personal data from traces, build the three zips per `PACKAGING.md`, and scan every zip for secrets.
7. Fill in your own reasons in the decision notes.
8. Submit, only on your explicit go.

## Updating this document

The run figures come from the files named in each table. After run 2, add its row from `synthetic_data/eval/` and the run 2 report.
