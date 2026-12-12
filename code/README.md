# Campaign budget agent

An agent for HackerRank Orchestrate, "Are the Campaigns Working?". For each request it decides which ads to fund,
where, and with how much, leaving unsupported money unallocated and saying why.

Status: in development. The design is not locked; Freehand is the current recommendation.

## Setup

Needs Python 3.13, [uv](https://docs.astral.sh/uv/) and Docker. Run from a checkout of the repository, in `code/`.

    uv sync --frozen
    cp .env.example .env          # add OPENAI_API_KEY; Langfuse keys are optional
    docker build -t freehand-eval experiments/freehand

The image build downloads Microsoft FreeHand from GitHub at a pinned commit.

## Produce output.csv

    uv run python main.py --design freehand --requests ../dataset/marketing_requests.csv \
        --out ../output.csv --bucket final --workers 4

Finished rows are saved as they arrive. If any case fails, no CSV is written: run the same command with `--resume`
to do only the missing ones. `--fresh` discards saved rows. `--bucket final` sets the spend cap for a full run.

## How a case is answered

1. One date gate reads the case's records. Nothing published after `as_of` is visible, a limit applies only once it
   is in effect, a newer report replaces an older one, and an unsettled count is pending, never zero.
2. A model reads limits stated in words, twice, each with an exact quote.
3. The agent plans. In the Freehand design it queries the case's SQLite file and computes with code it writes.
4. Code checks the plan: budget, eligibility, caps, capacity, whole dollars, and that every funded ad is proven to
   pass the second metric. A plan that breaks a rule goes back once; if it still does, the row says "Not decided".

Completed A/B tests are reported with their real test and arm IDs. A new test is proposed when the question asks
for one or more evidence would change the decision.

## How decisions are reviewed

    uv run python evaluation/evaluate.py ../output.csv --requests ../dataset/marketing_requests.csv --name final

This checks the output format, compares with the worked samples where the request matches, recomputes metric rows,
checks that numbers in the text are traceable, and scores the planning path. `--judge` adds a model judge; it gave
the worked answers only 0.60, so treat its scores as a rough signal.

`evaluation/rsi.py` is an experimental improvement loop: it hands back failed checks and keeps a revision only when
it is strictly better. It is not part of the product run.

## Cost and nondeterminism

Freehand on gpt-6.2-sol measured about $0.07 and 43 s a case (24 cases). Models are settings (`<ROLE>_MODEL`).
Model output varies between runs, so two runs will not give identical rows.

## Development

    ../check        # lint, types, tests, rule verification

Design history and measured results: [DECISIONS.md](DECISIONS.md).
