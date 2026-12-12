"""The solver splits money; whatever it is given, it never breaks a limit."""

from hypothesis import given, settings
from hypothesis import strategies as st
from solver import Group, Option, solve


def opt(name: str, gain: float, **limits: int | None) -> Option:
    return Option((name, "s"), gain, **limits)


def test_the_cheaper_placement_is_filled_first() -> None:
    assert solve([opt("b", 0.1), opt("a", 0.5, cap=40)], [], 100) == {
        ("a", "s"): 40,
        ("b", "s"): 60,
    }


def test_a_shared_cap_binds_its_members_together() -> None:
    group = Group(frozenset({("a", "s"), ("b", "s")}), dollars=50)
    got = solve([opt("a", 0.5), opt("b", 0.4), opt("c", 0.1)], [group], 100)
    assert got == {("a", "s"): 50, ("c", "s"): 50}


def test_a_block_is_bought_whole_or_not_at_all() -> None:
    assert solve([opt("a", 0.9, block=150)], [], 100) == {}
    assert solve([opt("a", 0.9, block=80), opt("b", 0.1)], [], 100) == {
        ("a", "s"): 80,
        ("b", "s"): 20,
    }


def test_only_one_block_is_bought() -> None:
    got = solve([opt("a", 0.5, block=40), opt("b", 0.4, block=40)], [], 100)
    assert got == {("a", "s"): 40}


def test_a_count_limit_is_respected() -> None:
    group = Group(frozenset({("a", "s"), ("b", "s")}), count=1)
    assert solve([opt("a", 0.5, cap=30), opt("b", 0.4)], [group], 100) == {("b", "s"): 100}


def test_nothing_worth_buying_leaves_the_money() -> None:
    assert solve([opt("a", -0.2)], [], 100) == {}


def test_equal_gain_goes_to_the_first_in_order() -> None:
    assert solve([opt("a", 0.5, cap=100), opt("b", 0.5)], [], 100) == {("a", "s"): 100}


options = st.lists(
    st.tuples(
        st.floats(-1, 5, allow_nan=False),
        st.one_of(st.none(), st.integers(0, 200)),
        st.one_of(st.none(), st.integers(1, 200)),
    ),
    max_size=6,
)


@settings(max_examples=150, deadline=None)
@given(options, st.tuples(st.integers(0, 300), st.integers(0, 300), st.integers(0, 3)))
def test_no_input_breaks_a_limit(
    raw: list[tuple[float, int | None, int | None]], limits: tuple[int, int, int]
) -> None:
    budget, shared, most = limits
    given_options = [opt(str(i), g, cap=cap, block=block) for i, (g, cap, block) in enumerate(raw)]
    half = frozenset(o.key for o in given_options[::2])
    groups = [Group(half, dollars=shared), Group(half, count=most)]
    got = solve(given_options, groups, budget)
    assert sum(got.values()) <= budget
    assert sum(v for k, v in got.items() if k in half) <= shared
    assert sum(k in half for k in got) <= most
    assert sum(o.block is not None and o.key in got for o in given_options) <= 1
    for o in given_options:
        dollars = got.get(o.key, 0)
        assert dollars == 0 or o.gain > 0
        assert o.block is None or dollars in (0, o.block)
        assert o.cap is None or dollars <= o.cap
