import json
from collections import Counter
from pathlib import Path

import pytest
import sets
from data import DATASET, load_cases, read_csv
from evidence import Evidence, case_file
from strata import STRATA, membership


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, object]]:
    out = tmp_path_factory.mktemp("sets")
    return out, sets.build(out)


def test_sizes(built: tuple[Path, dict[str, object]]) -> None:
    out, manifest = built
    assert len(read_csv(out / "T.csv")) == 25
    assert len(read_csv(out / "H.csv")) == 12
    assert len(read_csv(out / "S.csv")) == 48
    assert len(manifest["M"]) == 16  # type: ignore[arg-type]
    assert len(manifest["P"]) == 12  # type: ignore[arg-type]


def test_every_stress_case_has_its_stratum_pattern(built: tuple[Path, dict[str, object]]) -> None:
    requests, evidence = read_csv(DATASET / "marketing_requests.csv"), Evidence()
    for name, cases in built[1]["S"].items():  # type: ignore[attr-defined]
        assert len(cases) == 6
        for case_id in cases:
            assert STRATA[name](case_file(requests[case_id], evidence), evidence), (name, case_id)


def test_the_same_seed_gives_the_same_sets(built: tuple[Path, dict[str, object]]) -> None:
    requests = read_csv(DATASET / "marketing_requests.csv")
    assert sets.pick_stress(membership(requests, Evidence())) == built[1]["S"]


def test_every_relation_is_used(built: tuple[Path, dict[str, object]]) -> None:
    used = Counter(m["relation"] for m in built[1]["M"])  # type: ignore[attr-defined]
    assert set(used) == set(sets.RELATIONS)


def test_planted_future_rows_leave_the_case_file_unchanged(
    built: tuple[Path, dict[str, object]],
) -> None:
    requests = read_csv(DATASET / "marketing_requests.csv")
    for entry in built[1]["M"]:  # type: ignore[attr-defined]
        if entry["relation"] == "future_row":
            root = Path(entry["folder"])
            request = requests[entry["case"]]
            assert case_file(request, Evidence(root), root) == case_file(request, Evidence())


def test_removing_the_best_ad_removes_it_from_the_results(
    built: tuple[Path, dict[str, object]],
) -> None:
    for entry in built[1]["M"]:  # type: ignore[attr-defined]
        if entry["relation"] == "remove_best" and entry["removed_ad"]:
            root = Path(entry["folder"])
            request = next(iter(read_csv(root / "requests.csv").values()))
            assert entry["removed_ad"] not in {r.ad for r in Evidence(root).results(request)}


def test_a_tightened_cap_is_in_force(built: tuple[Path, dict[str, object]]) -> None:
    for entry in built[1]["M"]:  # type: ignore[attr-defined]
        if entry["relation"] == "tighten_cap":
            root = Path(entry["folder"])
            case = load_cases(root / "requests.csv", root)[entry["case"]]
            for scope, usd in entry["caps"].items():
                assert case.scopes[scope].cap_cents == round(usd * 100)


def test_a_mirrored_pair_swaps_the_two_ads(built: tuple[Path, dict[str, object]]) -> None:
    requests = read_csv(DATASET / "marketing_requests.csv")
    for entry in built[1]["P"]:  # type: ignore[attr-defined]
        root, (a, b) = Path(entry["folder"]), entry["swapped"]
        before = {(r.ad, r.scope): r.spend for r in Evidence().results(requests[entry["case"]])}
        after = {(r.ad, r.scope): r.spend for r in Evidence(root).results(requests[entry["case"]])}
        swap = {a: b, b: a}
        assert after == {(swap.get(ad, ad), s): spend for (ad, s), spend in before.items()}
    assert json.dumps(built[1])
