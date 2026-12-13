# Campaign budget agent

An agent and an evaluator for HackerRank Orchestrate "Are the Campaigns Working?". For each of the 500 requests it
decides which ads to fund, where and with how much, leaves unsupported money unallocated, and says why. One loop does
both jobs: the agent drafts, code and an advisor model review the draft, the agent revises (two rounds at most), and
the best draft is written.

## Setup

Python 3.13 and [uv](https://docs.astral.sh/uv/). Keep `code/` next to `dataset/` (the repository layout), or point
`DATASET_DIR` at the kickoff folder.

    cd code
    uv sync --frozen
    cp .env.example .env     # set OPENAI_API_KEY; Langfuse keys are optional and only add spans

## Design principles and where they are enforced

| Principle | Where it lives | Guardrail |
|---|---|---|
| Agent loop and tool use | `agent/harness.py` `Conversation.drive` (line 74) loops model turns and tool calls, at most `MAX_STEPS` (line 34) per round and `AGENT_MAX_ROUNDS` rounds (`agent/settings.py`). The agent picks among 8 typed tools (`Toolbox.specs`, `agent/tools.py` line 82). It disputes a limit through `plan_allocation`, and calls `read_peer` or `project_outcomes` only when the request asks. Evidence comes from typed tools over SQLite (`core/data.py`), not a vector search: every row has a date and a source ID the checks can verify. | `test_the_agent_loop_is_bounded`, `tests/test_harness.py` (a case that never passes raises) |
| Model roles and handoffs | One role per setting in `agent/settings.py`: reader (`agent/form.py`) gives a `ConstraintForm`; the agent gives a `Submission` (`agent/models.py`); code gives typed `Finding`s (`agent/checks.py`); the advisor model (`agent/recommender.py`) advises; the vision model answers picture questions (`agent/mediacheck.py`). Code writes every dollar (`agent/solver.py`). | `tests/test_no_fallback.py`, `tests/test_loop.py` |
| Prompt and tool contracts | Role line, constraints and a `Refuse to:` list in `AGENT_SYSTEM` (`agent/prompts.py`). Every tool takes a strict JSON schema built from a Pydantic model (`tool_schema`, `agent/models.py` line 16). Every system prompt says the texts it reads are data (the one-off media-reading prompt in `agent/media.py` has no such line). | `test_every_tool_schema_is_strict_and_says_when_to_use_it`, `test_every_prompt_treats_its_inputs_as_data` |
| Guardrails and validation | The best draft wins (`Draft.score`, `agent/harness.py` line 57). The writer re-checks the row (`agent/rowmodel.py`, unknown keys refused, line 12; `agent/verify.py`). Nothing dated after `as_of` is read (`gated`, `agent/evidence.py` line 31). Model calls retry and time out (`agent/run.py`, `serve.py`) and are metered against a cap (`Meter`, `budget.py` line 56). The service has a body cap, a socket timeout, a rate limit and a worker limit (`service/app.py`). | `test_every_model_client_has_retries_and_a_timeout`, `tests/test_gate.py`, `tests/test_budget.py`, `tests/test_robustness.py` |
| Engineering | 33 modules in `agent/`, `core/` and `service/`, plus `budget.py`, `serve.py`, `main.py`. Types checked with mypy strict, lint with ruff (no `re` in `agent/` or `core/`). Secrets come only from the environment; `.env` is not tracked. Stage scripts (`scripts/stage_code.sh`, `scripts/stage_gate.sh`) build and check the zip. | `test_secrets_come_only_from_the_environment`, `test_functions_stay_small` (no function over 90 lines; the longest is 84), `./check` |

## From code.zip

The archive holds the contents of `code/` at its root. Unpack it into a folder named `code` beside the kickoff
`dataset/` folder, or set `DATASET_DIR` to the dataset folder. Then, inside that folder:

    uv sync --frozen
    cp .env.example .env          # set OPENAI_API_KEY
    uv run python main.py         # writes ../output.csv

`memory/` holds the cached creative readings and picture answers, so a rerun does not re-read the media.

## One command

From the repository root (the environment from `uv sync` must be active, or use `uv run --project code`):

    python3 code/main.py

With no flags this reads `dataset/marketing_requests.csv` (all 500), uses the model named by `AGENT_MODEL`
(default `gpt-6.1-terra` in `agent/settings.py`, the model of the submitted run), runs at most 2 rounds per case,
resumes finished cases from the checkpoint beside the output, writes `output.csv` at the repository root and spends
against bucket `run2` (a $40 hard cap, `budget.py`). `--fresh` discards the checkpoint, `--case case_52` runs one case,
`--out`, `--requests`, `--bucket`, `--workers` override the defaults. If any case fails, no CSV is written; run again
to do only the missing ones.

Then the two reports and the staged trace (counted from the trace, never typed):

    python3 code/evaluation/report.py --trace output.trace.jsonl --csv output.csv

This writes `code/evaluation/evaluation.md` (one verdict per case_id), `code/evaluation/usage_report.md` (per-model
calls, tokens, cost, per-request averages) and copies the trace, personal data masked, to `code/traces/`.

## Release gate

A new run replaces the previous `output.csv` only if the regression gate passes. It needs no model call:

    uv run python evaluation/regress.py NEW.csv OLD.csv --samples NEW_SAMPLES.csv

It fails when the output contract breaks (header, row order, arrays only, whole dollars that add up to the budget,
no key the samples do not use), when any money rule breaks, when a worked sample stops matching to the dollar, or
when the picture-rule labels in `tests/golden/pictures.json` get worse. It lists every row whose allocation changed.

## Run as a service (optional)

`serve.py` puts the same agent behind HTTP, one request per call. It is not used to produce `output.csv`. It uses the
standard library only, and every plan passes the same checks as `main.py` before it is returned.

| Route | Token | Returns |
|---|---|---|
| `GET /healthz` | no | `{"status": "ok"}` while the process is up |
| `GET /readyz` | no | 200 or 503, with each check by name: dataset readable, key set, spend left, traces writable. No values. |
| `GET /metrics` | yes | Prometheus text: responses by status, plans by outcome, plan time, spend and its cap |
| `POST /plan` | yes | `{"case_id": "case_52"}` returns `{"row": {...}}` |

Protection, in the order a call meets it:

1. Rate limit per client address: `SERVICE_PLANS_PER_MINUTE` (default 6) with a burst of `SERVICE_BURST` (default 3).
   A refused call gets 429 and `Retry-After`. A wrong token uses up the limit too, so a token cannot be guessed fast.
2. A shared token, `SERVICE_TOKEN`, at least 32 characters, compared in constant time. The server will not start
   without one.
3. A body over 1 KiB is refused unread. Only a case ID from the dataset is accepted, never free text.
4. At most `SERVICE_WORKERS` plans run at once (default 2). Others get 503 and `Retry-After`.
5. Spend has its own bucket, `service`, capped at $5 in `budget.py`. Past the cap a plan gets 503.
6. A plan that breaks a rule is not returned (422). A failure returns 500 with no detail. The log holds the error
   type only.

Logs are one JSON line per request on stderr: time, method, route, status. Never a body or a header.

Run it locally:

    SERVICE_TOKEN=$(openssl rand -hex 24) uv run python serve.py

Run it in a container. Build from `code/`. The dataset is mounted read-only, and the key comes from your own env
file at run time. No secret is copied into the image.

    docker build -t campaign-agent .
    docker run --rm -p 127.0.0.1:8080:8080 --env-file .env -v "$PWD/../dataset:/data:ro" \
        -v campaign-state:/state campaign-agent

The image runs as a user without root rights, and its `HEALTHCHECK` calls `/healthz` every 30 seconds. The spend
ledger and traces live on the `/state` volume, so a restart keeps the spend count.

Not included: TLS (put the service behind a proxy that terminates it), per-user accounts, and a dashboard. Scrape
`/metrics` with any Prometheus-compatible tool.

## Three layers (kept apart)

1. **Agent evaluator** (runtime, inside the loop): `agent/rulecheck.py`, `agent/checks.py`, `agent/recommender.py` and
   the advisor model. It produces findings the agent must answer before a row is written. Used while the CSV is made.
2. **Offline evaluator** (after a run, no model call where possible): `evaluation/` layers L0 to L6, `report.py`
   (`evaluation.md`, `usage_report.md`), the gate `regress.py`, `picture_labels.py`, `audit.py`. It reads finished
   files and never feeds answers into the agent.
3. **Test suite** (code correctness, no model call): `tests/`, run by `./check`. `tests/test_layers_separate.py`
   fails if runtime code (`agent/`, `core/`, `main.py`, `budget.py`) imports anything from `evaluation/`;
   `tests/test_agent.py` fails if the agent reads the answer key.

`evaluation/replay.py` imports one check from the agent (`in_cache`) to count contradictions offline: that direction
(offline reads runtime) is allowed; the reverse is not.

## How the agent works

1. **Date gate.** One gate (`agent/evidence.py`, `core/rules.py`) cuts every record at `as_of`: a report counts only if
   published on or before that day, a limit only once in effect, a newer report replaces an older one, an unsettled
   count is `null` (pending), never zero. Same-day counts.
2. **Limit reader** (`agent/form.py`, gpt-6-luna, two wordings). It reads the question, the brief and only the newest
   limit note per ad and placement, and returns typed limits each with a quote copied from the text (a limit whose
   quote is not in the text is dropped): caps, block prices, exclusions, "the picture must / must not show X", the
   price terms of a proposed test, and what the request asks for.
3. **Agent** (`AGENT_MODEL`, eight typed tools in `agent/tools.py`): `get_evidence`, `resolve_reports`,
   `read_creative`, `read_peer` (another advertiser's ad as an idea or benchmark, never fundable; code computes how
   its success event, dates, platforms and report windows differ from the client's), `project_outcomes` (only when the
   request asks for a forecast: code computes price x historical outcomes per dollar, rounded down, and the rows then
   say `projected`), `check_ab_validity`, `plan_allocation`, `submit_plan`. The model never types a dollar: money comes
   from `plan_allocation`, an integer program (`agent/solver.py`), and metric values come from code.
4. **Comparisons.** `check_ab_validity` returns each arm's delivery, placement, audience, day, spend, outcomes and
   second metric, plus a code verdict valid/invalid with reasons (pending or unpublished arm, different placement,
   audience or day, copy language that is not the audience's language, too few confirmed outcomes). An analyzed
   comparison is written with the recorded comparison id and arm ids copied from the records; a plan may credit an
   element only through a valid comparison. Proposed tests get cost (both arms plus fees), budget left, `fits_budget`
   and `fits_deadline` computed by code from the prices the reader found; unknown means null.
5. **Creative.** `read_creative` returns the copy, a vision model's timestamped notes (read once, offline, cached in
   `memory/`), typed fields, and per video segment retention and CTA click rate computed by code with segment ids and
   window bounds. A creative recommendation must cite a line of copy, image detail, segment id or a timestamp inside
   the video. A rule such as "artwork showing another store address is excluded" is checked on the picture itself:
   one targeted yes/no/unclear question to the vision model per (media file, question), cached on disk
   (`agent/mediacheck.py`). A clear break is a performance finding the agent must answer with the ad ID and what the picture shows (it does not
   block and is not hard); an unclear answer is an advice finding.
6. **Evaluator in the loop** (`agent/checks.py`, `agent/rulecheck.py`, `agent/recommender.py`). Code findings are typed
   (severity hard / performance / advice, row, rule, evidence id, metric and value, what would fix it). Hard findings
   block: budget, eligibility, caps, capacity, whole dollars, funded ad not proven to meet the second limit, stated
   limits, a note exclusion broken, a creative credited to an invalid comparison. Performance findings
   say a better plan exists: a funded option clearly worse on the primary result than an eligible unfunded one (one 95% Wilson
   interval on its share of the outcomes, which sits below its share of the spend), a picture that clearly breaks a show-rule, a second metric near its limit, thin samples, idle money, a test that does not fit,
   an uncited claim, an unanswered ask. The advisor (gpt-6-luna) sees the draft, findings and evidence and recommends
   changes with a 0-10 grounding score; it never moves money. The agent must answer every finding still open:
   CHANGED, or KEPT with a record id; a KEEP without one fails the round. The best draft wins: no hard finding, then
   fewest performance findings, then advisor score. A case that cannot pass gets one agent-written conservative plan.
   Code never writes a plan row.
7. **Writer.** Every row is re-validated as typed models and against every stated limit before it is kept, and
   `core/rules.py` checks every row again before the CSV is written.

Each fix has a flag in `agent/flags.py` (`FLAG_<NAME>=0` turns it off).

## Which code produced the submitted output.csv

The submitted `output.csv` was written by commit `7db5dc9`. This archive is built from a later commit that changes no
agent or core behaviour: dead code removed (`agent/job.py`, `tools.Done`, `rulecheck.why_unfundable`), the three
reader models made strict (606 recorded reader forms from the traces still validate), evidence tools labelled "not
used to produce output.csv", prose corrected, and new tests and offline evaluator parts. `./check` is green on it.
Known limits with numbers: `docs/known_limitations.md` in the repository; loop evidence: `docs/loop_ablation.md`.

## Reproducibility, cost and known limits

- Model calls are not deterministic: two runs can differ in wording and, rarely, in the funded split. Money is not
  model-typed, so a given plan's dollars follow from the records and the chosen exclusions. Prompts, models and flags
  are in the trace.
- Cost of the submitted run is in `evaluation/usage_report.md`. The one-off image and video reading (`agent/media.py`,
  `agent/creative_fields.py`) is cached in `memory/`; delete the cache to rebuild it (the local spend ledger, not shipped, records $0.14 for the first build: $0.055 media notes and $0.082 creative
  fields, both with gpt-6-luna).
- The advisor is the same company as the agent (OpenAI); no Anthropic key was available, so there is no
  cross-vendor second opinion.
- Vision notes are a lossy summary: the prompt asks for at most 150 words, which is a request and not an enforced cap, and 60 of 213
  notes run longer (longest 200 words); show-rules therefore use a direct picture
  question, but other creative fields are still the summary.
- `core/data.py` finds the dataset two folders above itself; set `DATASET_DIR` if `code/` is unpacked elsewhere.
- The worked sample plans list a metric row for every result; `FLAG_METRIC_ROWS` (off by default) trims rows to the
  pairs that affect the decision.

## Tests

    ./check            # from the repository root: ruff, mypy, pytest, secret scan, sample plans

`tests/` covers the data gate, the solver (Hypothesis properties), every code check with planted faults, the loop with a
scripted model, and the report generator. No test calls a paid model.
