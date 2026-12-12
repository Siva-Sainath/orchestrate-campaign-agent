# Packaging checklist: code.zip, secrets, SBOM

Read this before building any submission file. Sources of truth: SUBMISSION.md, agent_trace_instructions.md.
Status words: TESTED = run on this machine (2026-12-13). PLANNED = not yet run or not yet built.
Nothing here changes the repo layout; that waits for the benchmark and the user's review.

## 1. Stage by allow-list, never zip the working folder
PLANNED. Build a clean `submission-stage/` from tracked files under code/ (`git ls-files code`), then copy in the three
things that are untracked but required: scored traces, evaluation/evaluation.md, evaluation/usage_report.md.
Exclude: .venv, node_modules, build/, dist/, caches, .coverage, spend ledgers, .env, data/, dataset/, output.csv,
.git, nested archives, .claude/.
Do not ship code/memory/case_index.json (holds sample answers). Decide at review whether media notes ship as a cache.

## 2. Secrets and settings
- Real values only in code/.env (mode 600) or the shell. Neo4j and Langfuse passwords stay in files outside git.
- Ship .env.example with every name and EMPTY values; defaults live in agent/settings.py.
  OPEN (TESTED): LANGFUSE_HOST and the *_MODEL lines currently have values.
- Names listed today: OPENAI_API_KEY, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_HOST, READER_MODEL,
  ANALYST_MODEL, VISION_MODEL, PLANNER_MODEL, CRITIC_MODEL, FREEHAND_MODEL, EXTRACTOR_MODEL, JUDGE_MODEL,
  NEO4J_ENV_FILE. PLANNED test: every name the code reads is listed (DATASET_DIR is read but not listed).
- A missing required key must stop with a message naming it. PLANNED: check this on a clean machine.
- After submission: rotate the OpenAI key and delete the local Langfuse and Neo4j passwords.

## 3. Secret scan, on the archive and not only the folders
PLANNED. Unzip code.zip and chat_transcript.zip (including agent-trace.zip inside it) into a fresh temp folder and scan:
sk- and sk-lf-/pk-lf- keys, NEO4J_AUTH and password assignments, private key blocks, the user's email and name.
`./check` scans folders for sk- keys only. A dedicated scanner (gitleaks or trufflehog) is not installed.
Coding-agent traces and log.txt are the likeliest leak: they hold tool output and account details. Review and redact.

## 4. SBOM
- TESTED: `cd code && uv export --format cyclonedx1.5 --no-dev > sbom.cdx.json` works (uv 0.10.11): 54 Python
  packages, no licences and no file hashes.
- Not covered by that file, list by hand in an SBOM notes section: Docker images (python:3.12-slim,
  neo4j:5-community, the Langfuse stack), FreeHand installed from git at a fixed commit, apt packages, the Whisper
  model download, and the OpenAI models used.
- PLANNED: `uvx pip-audit` on the exported requirements for known vulnerabilities; record the result.
- Pin images by digest and record the digest.
- The challenge does not ask for an SBOM. It is an extra, so it must never delay a required file.
  CISA's 2026 minimum elements also expect a licence and a signature per the search summary; ours has neither.

## 5. Prove the zip before upload
PLANNED, in order: list contents; scan (section 3); extract to an empty folder; `uv sync --frozen`; `./check`
equivalent; run the documented one-line command with only the kickoff inputs and a key in the environment;
compare 500 rows and header. User reviews the file listing. The user uploads.

## Sources
https://docs.astral.sh/uv/concepts/projects/export/
https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html
https://www.cyber.gov.au/publication/2026-minimum-elements-for-a-software-bill-of-materials-sbom

## Trial run, 2026-12-13 01:40 IST
Deadline on the public landing page: challenge ends 13 Dec 2026 12:30 UTC (6:00 PM IST), AI interview closes 13:30 UTC.
Confirm in the logged-in challenge page. File rules and scoring are login-gated.
- TESTED, FAILS: a zip of tracked code/ (98 files, 588K) does not run when unpacked elsewhere: code/core/data.py takes
  ROOT as two folders above itself, so it cannot find the dataset. Fix before packaging.
- MISSING: README.md. evaluation/evaluation.md and evaluation/usage_report.md exist but are EMPTY.
- MISSING: one command that writes all 500 rows to output.csv, documented.
- TESTED, CLEAN: no real key or password in session traces, log.txt, run traces or git history; no key-shaped string,
  email or home path in the trial zip.
- Session traces do contain the user's email address: redact in the staged copies.
- Langfuse's ai-gateway listened on all network interfaces (port 3031); stopped. Start it again only bound to 127.0.0.1.
