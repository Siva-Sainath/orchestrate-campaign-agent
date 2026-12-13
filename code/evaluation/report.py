"""Write evaluation.md and usage_report.md from one scored run, and stage its trace.

python3 evaluation/report.py --trace ../output.trace.jsonl --csv ../output.csv

Everything in the two reports is counted from the trace, the CSV and the spend ledger: nothing is
typed by hand. The trace copy put in code/traces has the home path and e-mail addresses masked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
sys.path[:0] = [str(CODE / "core"), str(CODE)]

from data import DATASET, load_cases, parse_plan, read_csv  # noqa: E402
from rules import check  # noqa: E402

PROVIDER = "OpenAI"
ROLES = {"form0": "limit reader", "form1": "limit reader", "recommender": "advisor"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
ONE_OFF = {
    "media-notes": ("gpt-6-luna", "one-off creative reading: image and video notes"),
    "creative-fields": ("gpt-6-luna", "one-off creative reading: typed fields"),
}


def role(stage: str) -> str:
    if stage in ROLES:
        return ROLES[stage]
    if stage.startswith(("round", "conservative")):
        return "agent"
    return {"media_question": "picture question"}.get(stage, stage)


def read_trace(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(x) for x in handle if x.strip()]


def mask(text: str, home: str) -> str:
    return EMAIL.sub("<email>", text.replace(home, "~"))


def stage_copy(trace: Path, out: Path) -> str:
    """Write the masked trace under code/traces and return its sha256."""
    out.parent.mkdir(parents=True, exist_ok=True)
    home = str(Path.home())
    digest = hashlib.sha256()
    with trace.open(encoding="utf-8") as src, out.open("w", encoding="utf-8") as dst:
        for line in src:
            clean = mask(line, home)
            dst.write(clean)
            digest.update(clean.encode())
    return digest.hexdigest()


def ledger_rows(ledger: Path, experiment: str) -> dict[str, float]:
    spent, calls, tokens_in, tokens_out = 0.0, 0, 0, 0
    if ledger.exists():
        for line in ledger.read_text().splitlines():
            row = json.loads(line)
            if row["experiment"] == experiment:
                spent += row["usd"]
                if row.get("in"):
                    calls += 1
                    tokens_in += row["in"]
                    tokens_out += row.get("out", 0)
    return {"usd": spent, "calls": calls, "in": tokens_in, "out": tokens_out}


def usage_report(trace: list[dict[str, Any]], sha: str, ledger: Path) -> str:
    cases = {r["case"] for r in trace if r.get("stage") == "done"}
    n = max(len(cases), 1)
    by_model: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    by_role: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in trace:
        if "usd" not in r or "model" not in r:
            continue
        for bucket in (by_model[r["model"]], by_role[r["model"], role(r["stage"])]):
            bucket["calls"] += 1
            bucket["in"] += r["in"]
            bucket["cached"] += r["cached"]
            bucket["out"] += r["out"]
            bucket["usd"] += r["usd"]
    lines = [
        "# Token usage and cost: the run that produced output.csv",
        "",
        f"Requests in the run: {n}. Provider for every model: {PROVIDER}.",
        "Costs use the list prices in `code/budget.py` (input, cached input and output per million",
        "tokens).",
        f"Trace file `traces/{sha[:12]}.jsonl` sha256: `{sha}`.",
        "",
        "## Per model",
        "",
        "| model | provider | calls | input tokens | cached input | output tokens | cost USD |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    tot: dict[str, float] = defaultdict(float)
    for name, b in sorted(by_model.items()):
        lines.append(_row(name, b))
        for k, v in b.items():
            tot[k] += v
    lines += [_row("**all models in the run**", tot), ""]
    lines += [
        "## Per role in the run",
        "",
        "| model | role | calls | input tokens | cached input | output tokens | cost USD |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for (name, what), b in sorted(by_role.items()):
        lines.append(_row(f"{name} | {what}", b))
    lines += ["", "## One-off runs that built the caches the run reads", ""]
    lines += [
        "| model | run | calls | input tokens | output tokens | cost USD |",
        "|---|---|---:|---:|---:|---:|",
    ]
    extra = 0.0
    for experiment, (name, what) in ONE_OFF.items():
        got = ledger_rows(ledger, experiment)
        extra += got["usd"]
        lines.append(
            f"| {name} | {what} | {got['calls']:.0f} | {got['in']:.0f} | {got['out']:.0f} | "
            f"{got['usd']:.4f} |"
        )
    all_tokens = tot["in"] + tot["out"]
    lines += [
        "",
        "## Totals and per-request averages (over the requests in the run)",
        "",
        f"- Model calls in the run: {tot['calls']:.0f} ({tot['calls'] / n:.2f} per request)",
        f"- Input tokens: {tot['in']:.0f}; output tokens: {tot['out']:.0f}; total {all_tokens:.0f}",
        f"- Average tokens per request: {all_tokens / n:.0f}"
        f" (input {tot['in'] / n:.0f}, output {tot['out'] / n:.0f})",
        f"- Estimated cost of the run: ${tot['usd']:.4f}; per request ${tot['usd'] / n:.4f}",
        f"- Plus the one-off creative readings above: ${extra:.4f}",
        f"- All-in: ${tot['usd'] + extra:.4f}",
        "",
    ]
    return "\n".join(lines)


def _row(name: str, b: dict[str, float]) -> str:
    cells = (
        f"{b['calls']:.0f} | {b['in']:.0f} | {b['cached']:.0f} | {b['out']:.0f} | {b['usd']:.4f}"
    )
    tail = "" if "|" in name else f" {PROVIDER} |"
    return f"| {name} |{tail} {cells} |"


def evaluation_report(
    trace: list[dict[str, Any]], rows: dict[str, dict[str, str]], root: Path
) -> str:
    requests = DATASET / "marketing_requests.csv"
    cases = load_cases(requests, root)
    reviews: dict[str, list[dict[str, Any]]] = defaultdict(list)
    tools: dict[str, Counter[str]] = defaultdict(Counter)
    kept: dict[str, dict[str, Any]] = {}
    for r in trace:
        if r.get("stage") == "review":
            reviews[r["case"]].append(r)
        elif r.get("stage") == "tool":
            tools[r["case"]][r["tool"]] += 1
        elif r.get("stage") == "kept":
            kept[r["case"]] = r
    out = [
        "# Evaluation: one verdict per scored request",
        "",
        "Written by `evaluation/report.py` from the run trace and `output.csv`. Verdict rules:",
        "PASS = the written row breaks no hard rule in `core/rules.py` and the kept",
        "draft has no hard finding. PASS-OPEN = PASS with performance findings still open",
        "(the agent KEPT its choice with a record ID). PASS-CONSERVATIVE = both rounds left a hard",
        "finding and the agent-written conservative plan passed the hard checks and the writer",
        "rules. FAIL = anything else. `first` is the first",
        "draft's findings (hard/performance/advice), `final` the kept draft's.",
        "",
        "| case_id | verdict | rounds | first | final | evidence steps | funded | advisor |"
        " reason |",
        "|---|---|---:|---|---|---|---|---|---|",
    ]
    totals: Counter[str] = Counter()
    for case_id in sorted(rows, key=lambda c: int(c.split("_")[1])):
        rounds = reviews.get(case_id, [])
        broken = check(cases[case_id], parse_plan(rows[case_id]))
        turn = kept.get(case_id, {}).get("turn", 0)
        final = next((r for r in rounds if r["turn"] == turn), None)
        conservative = final is None and bool(rounds)
        first = _count(rounds[0]["findings"]) if rounds else "n/a"
        last = _count(final["findings"]) if final else "conservative"
        hard = final and any(f["severity"] == "hard" for f in final["findings"])
        perf = final and any(f["severity"] == "performance" for f in final["findings"])
        verdict = "FAIL" if broken or hard else ("PASS-OPEN" if perf else "PASS")
        if conservative and not broken:
            verdict = "PASS-CONSERVATIVE"
        totals[verdict] += 1
        funded = ", ".join(
            f"{a['ad_variant_id']}@{a['scope']['scope_id']} ${a['allocation_usd']}"
            for a in json.loads(rows[case_id]["allocations_json"])
        )
        score = (final or {}).get("advice") or {}
        names = ", ".join(f"{k}x{v}" for k, v in sorted(tools[case_id].items()))
        why = _reason(broken, final)
        out.append(
            f"| {case_id} | {verdict} | {len(rounds)} | {first} | {last} | {names} | "
            f"{funded or 'none'} (unallocated ${rows[case_id]['unallocated_budget_usd']}) | "
            f"{score.get('grounding_score', 'n/a')} | {why} |"
        )
    out += ["", "## Totals", ""] + [f"- {k}: {v}" for k, v in sorted(totals.items())]
    return "\n".join(out) + "\n"


def _count(findings: list[dict[str, Any]]) -> str:
    c = Counter(f["severity"] for f in findings)
    return f"{c['hard']}/{c['performance']}/{c['advice']}"


def _reason(broken: list[str], final: dict[str, Any] | None) -> str:
    if broken:
        return "writer rules: " + "; ".join(broken[:2]).replace("|", "/")
    if final is None:
        return "the rounds left a hard finding; the agent wrote one conservative plan that passed"
    open_items = [f for f in final["findings"] if f["severity"] != "advice"]
    if not open_items:
        return "no open hard or performance finding"
    worst = open_items[0]
    return f"{worst['check_id']}: {worst['observed'][:110]}".replace("|", "/")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, default=HERE)
    parser.add_argument("--traces", type=Path, default=CODE / "traces")
    parser.add_argument("--ledger", type=Path, default=CODE / "spend.jsonl")
    args = parser.parse_args()
    trace = read_trace(args.trace)
    rows = read_csv(args.csv)
    sha = _stage(args.trace, args.traces)
    (args.out_dir / "usage_report.md").write_text(usage_report(trace, sha, args.ledger))
    (args.out_dir / "evaluation.md").write_text(evaluation_report(trace, rows, DATASET))
    print(f"wrote {args.out_dir}/evaluation.md and usage_report.md; trace sha256 {sha}")
    return 0


def _stage(trace: Path, folder: Path) -> str:
    tmp = folder / "staging.jsonl"
    sha = stage_copy(trace, tmp)
    final = folder / f"{sha[:12]}.jsonl"
    for old in folder.glob("*.jsonl"):
        if old != tmp:
            old.unlink()
    tmp.rename(final)
    return sha


if __name__ == "__main__":
    sys.exit(main())
