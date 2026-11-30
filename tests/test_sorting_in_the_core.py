import itertools
import random
from functools import cmp_to_key

import pytest

from exprcore._core import _compare_expressions, _sorted_expressions, declare_kind
from exprcore_numbers import BoolKind, NumberKind, sin

ids = itertools.count()
comparisons = []


class Player:
    def __init__(self, seed):
        self.number, self.seed = next(ids), seed

    def __lt__(self, other):
        comparisons.append((self.number, other.number))
        low, high = sorted((self.number, other.number))
        low_wins = random.Random(f"{self.seed} {low} {high}").random() < 0.5
        return low_wins if self.number == low else not low_wins

    def __repr__(self):
        return f"Player({self.number})"


Tournament = declare_kind("Tournament", literals=Player)
Float = declare_kind("Float", literals=float)


def sorted_by_python(items):
    return sorted(items, key=cmp_to_key(_compare_expressions))


def comparisons_and_result(sort, items):
    comparisons.clear()
    result = sort(items)
    return list(comparisons), [id(item) for item in result]


@pytest.mark.parametrize("size", [0, 1, 2, 3, 10, 63, 64, 65, 130, 700, 2000])
def test_an_order_that_is_not_transitive_is_sorted_with_the_comparisons_python_makes(size):
    for seed in range(5):
        rng = random.Random(f"{size} {seed}")
        repeated = Tournament(Player(seed))
        items = [repeated if rng.random() < 0.1 else Tournament(Player(seed)) for _ in range(size)]
        if seed % 2:
            items.sort(key=lambda item: item.value.number)
        expected = comparisons_and_result(sorted_by_python, items)
        assert comparisons_and_result(_sorted_expressions, items) == expected


def error(sort, items):
    with pytest.raises(Exception) as raised:
        sort(items)
    return type(raised.value), str(raised.value)


x, y, p = NumberKind("x"), NumberKind("y"), BoolKind("p")


@pytest.mark.parametrize("items", [
    [x, y, p],
    [sin(x), NumberKind(1), 1, y],
    [Float(1.5), Float(float("nan")), Float("t")],
    [Tournament(Player(0)), Tournament(Player(0)), NumberKind(2)],
])
def test_an_error_is_the_one_python_raises(items):
    assert error(_sorted_expressions, items) == error(sorted_by_python, items)


class Ranked:
    def __init__(self, rank):
        self.rank = rank

    def __lt__(self, other):
        comparisons.append((self.rank, other.rank))
        return self.rank < other.rank


Rank = declare_kind("Rank", literals=Ranked)


def runs_of_mixed_lengths(seed):
    rng = random.Random(seed)
    ranks = []
    while len(ranks) < 3000:
        run = sorted(rng.random() for _ in range(rng.choice([1, 2, 5, 40, 100, 400])))
        ranks += run if rng.random() < 0.5 else run[::-1]
    return [Rank(Ranked(rank)) for rank in ranks]


@pytest.mark.parametrize("seed", range(4))
def test_runs_of_mixed_lengths_are_merged_in_the_order_python_merges_them(seed):
    items = runs_of_mixed_lengths(seed)
    assert comparisons_and_result(_sorted_expressions, items) == comparisons_and_result(sorted_by_python, items)
