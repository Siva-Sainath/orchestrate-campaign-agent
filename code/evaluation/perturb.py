"""Change one fact in a copy of the data, where the right verdict is known in advance.

Evidence tool for the interview and the project report: not used to produce output.csv.
"""

from __future__ import annotations

import csv
import json
import shutil
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from data import DATASET, ROOT, cents, load_cases, parse_plan, read_csv
from rules import check

FAR_FUTURE = "2099-01-01"
OUT = ROOT / "synthetic_data"


@dataclass(frozen=True)
class Sample:
    requests: dict[str, dict[str, str]]
    plans: dict[str, dict[str, str]]

    def funded(self) -> Iterator[tuple[str, str, str, int]]:
        for case_id, row in self.plans.items():
            for a in json.loads(row["allocations_json"]):
                amount = cents(a["allocation_usd"])
                yield case_id, a["scope"]["scope_id"], a["ad_variant_id"], amount


@dataclass(frozen=True)
class Variant:
    name: str
    change: Callable[[Path, Sample], None]
    breaks: Callable[[dict[str, str]], bool]


def _run(database: Path, sql: str, rows: list[tuple[object, ...]]) -> None:
    with closing(sqlite3.connect(database)) as db, db:
        db.executemany(sql, rows)


def _add_limits(folder: Path, rows: list[tuple[object, ...]]) -> None:
    sql = (
        "insert into ad_limits (limit_id, scope_id, ad_id, max_spend_usd, remaining_capacity,"
        " effective_on, reported_on, reason) values (?, ?, ?, ?, ?, ?, ?, 'synthetic')"
    )
    _run(folder / "ad_limits.sqlite", sql, rows)


def block_scopes(folder: Path, sample: Sample) -> None:
    rows: list[tuple[object, ...]] = [(scope,) for _, scope, _, _ in sample.funded()]
    _run(
        folder / "case_scopes.sqlite",
        "update case_scopes set eligible = 0 where scope_id = ?",
        rows,
    )


def cut_caps(folder: Path, sample: Sample) -> None:
    rows: list[tuple[object, ...]] = [((c - 100) / 100, s) for _, s, _, c in sample.funded()]
    sql = "update case_scopes set max_spend_usd = ? where scope_id = ?"
    _run(folder / "case_scopes.sqlite", sql, rows)


def _new_limit(
    sample: Sample, reported: str | None, capacity: int | None
) -> list[tuple[object, ...]]:
    rows: list[tuple[object, ...]] = []
    for n, (case_id, scope, ad, amount) in enumerate(sample.funded()):
        day = reported or sample.requests[case_id]["as_of"]
        ceiling = (amount if capacity == 0 else amount - 100) / 100
        rows.append((f"syn_{n}", scope, ad, ceiling, capacity, day, day))
    return rows


def lower_limit_published(folder: Path, sample: Sample) -> None:
    _add_limits(folder, _new_limit(sample, None, None))


def lower_limit_after_cutoff(folder: Path, sample: Sample) -> None:
    _add_limits(folder, _new_limit(sample, FAR_FUTURE, None))


def no_capacity_left(folder: Path, sample: Sample) -> None:
    _add_limits(folder, _new_limit(sample, None, 0))


def raise_budget(folder: Path, sample: Sample) -> None:
    rows = [{**r, "budget_usd": str(float(r["budget_usd"]) + 10)} for r in sample.requests.values()]
    with (folder / "sample_marketing_requests.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def publish_evidence_late(folder: Path, sample: Sample) -> None:
    cited: list[tuple[object, ...]] = [
        (FAR_FUTURE, e["source_id"])
        for row in sample.plans.values()
        for e in json.loads(row["evidence_refs_json"])
        if e["source_id"].startswith("outcome-report")
    ]
    sql = "update outcome_reports set reported_on = ? where report_id = ?"
    _run(folder / "outcome_reports.sqlite", sql, cited)


def _spends(plan: dict[str, str]) -> bool:
    return plan["allocations_json"] != "[]"


VARIANTS = (
    Variant("scope_blocked", block_scopes, _spends),
    Variant("cap_cut", cut_caps, _spends),
    Variant("lower_limit_published", lower_limit_published, _spends),
    Variant("lower_limit_after_cutoff", lower_limit_after_cutoff, lambda _: False),
    Variant("no_capacity_left", no_capacity_left, _spends),
    Variant("budget_raised", raise_budget, lambda _: True),
    Variant("evidence_late", publish_evidence_late, lambda p: "outcome-report" in str(p)),
)


def build(variant: Variant, out: Path) -> Path:
    folder = out / variant.name
    folder.mkdir(parents=True, exist_ok=True)
    for source in [*DATASET.glob("*.sqlite"), DATASET / "sample_marketing_requests.csv"]:
        shutil.copyfile(source, folder / source.name)
    sample = Sample(
        read_csv(DATASET / "sample_marketing_requests.csv"),
        read_csv(DATASET / "sample_output.csv"),
    )
    variant.change(folder, sample)
    return folder


def score(variant: Variant, folder: Path) -> tuple[int, int]:
    """How many sample plans get the verdict this change should cause."""
    plans = read_csv(DATASET / "sample_output.csv")
    cases = load_cases(folder / "sample_marketing_requests.csv", folder)
    right = sum(
        bool(check(cases[c], parse_plan(row))) == variant.breaks(row) for c, row in plans.items()
    )
    return right, len(plans)


def main() -> int:
    wrong = 0
    for variant in VARIANTS:
        right, total = score(variant, build(variant, OUT))
        wrong += total - right
        print(f"{variant.name:26} {right}/{total} verdicts as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
