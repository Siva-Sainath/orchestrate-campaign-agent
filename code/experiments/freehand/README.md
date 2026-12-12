# Microsoft Freehand trial (2026-12-12)

Runs the harness at commit 67a9683 in a container, one case at a time. Freehand has no sandbox of its own, so
never run it on the host. Each case folder holds the sqlite files, briefs, problem statement, field guide and a
one-row request.csv. It never holds the worked answers. config.json caps cost at $0.40 a case.

    docker build -t freehand-eval .
    docker run --rm -v CASE_DIR:/work -v HOME_DIR:/freehand-home -e OPENAI_API_KEY freehand-eval \
      --provider openai-responses --model gpt-6.2-sol --effort medium --json -p "$(cat task.txt)"

Results: 37 runs, 6.2 model calls and $0.084 a case on average. Its plans do not follow our field layout:
it cites file names as evidence IDs, which our rule check treats as invented (score 0 as written).
