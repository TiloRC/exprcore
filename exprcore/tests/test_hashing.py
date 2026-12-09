import os
import subprocess
import sys
from fractions import Fraction

import pytest

from exprcore.core import Lambda, declare_kind
from exprcore_logic import And
from exprcore_numbers import Add, BoolKind, Mul, NumberKind, Pow, Rational, sin

x, y = NumberKind("x"), NumberKind("y")


def built_twice():
    name = "x_" + str(1)
    return [
        (x + y, Add(x, y)),
        (Mul(2, x), Mul(NumberKind(2), NumberKind("x"))),
        (NumberKind(Fraction(4, 2)), NumberKind(2)),
        (Rational(2, 4), NumberKind(Fraction(1, 2))),
        (NumberKind(name), NumberKind("x_1")),
        (NumberKind(2**200), NumberKind(2**199 * 2)),
        (NumberKind(-(2**100)), NumberKind(-(2**100))),
        (Lambda(x, sin(x) * y), Lambda(NumberKind("x"), Mul(sin(x), y))),
        (And(BoolKind("p"), BoolKind("q")), And(BoolKind("p"), BoolKind("q"))),
        (Pow(x + 1, Rational(-1, 3)), Pow(Add(x, 1), Fraction(-2, 6))),
    ]


def test_equal_expressions_built_differently_are_equal_and_hash_equally():
    for a, b in built_twice():
        assert a is not b
        assert a == b and hash(a) == hash(b)


class CaseFolded(str):
    def __eq__(self, other):
        return isinstance(other, str) and self.casefold() == other.casefold()

    def __hash__(self):
        return hash(self.casefold())


class Plain(str):
    pass


class NeverEqual(str):
    def __eq__(self, other):
        return False

    __hash__ = str.__hash__


class Unhashable(str):
    __hash__ = None


class Delegating(str):
    def __hash__(self):
        return str.__hash__(self)


class StaticHash(str):
    __hash__ = staticmethod(str.__hash__)


class FoldingHash:
    def __get__(self, name, owner):
        if name is None:
            return str.__hash__
        return lambda: hash(name.casefold())


class DescribedFold(CaseFolded):
    __hash__ = FoldingHash()


class CountingMeta(type):
    looked_up = 0

    def __getattribute__(cls, attribute):
        if attribute == "__hash__":
            CountingMeta.looked_up += 1
            raise AttributeError(attribute)
        return super().__getattribute__(attribute)


class Counted(str, metaclass=CountingMeta):
    pass


def assert_same_symbol(m, n):
    a, b = NumberKind(m), NumberKind(n)
    assert a == b and b == a and hash(a) == hash(b)
    assert {a: 1}[b] == {b: 1}[a] == 1
    assert sin(a) == sin(b) and sin(b) == sin(a)


def test_a_name_of_a_str_subclass_is_compared_and_hashed_by_its_own_methods():
    a, b = NumberKind(CaseFolded("X")), NumberKind(CaseFolded("x"))
    assert a == b and hash(a) == hash(b) and {a: 1}[b] == 1
    assert sin(a) == sin(b) and hash(sin(a)) == hash(sin(b))
    never = NeverEqual("x")
    assert NumberKind(never) != NumberKind(never)
    assert sin(NumberKind(never)) != sin(NumberKind(never))
    with pytest.raises(TypeError, match="unhashable literal in expression"):
        hash(sin(NumberKind(Unhashable("x"))))


def test_a_name_of_a_str_subclass_that_keeps_the_hash_of_str_equals_the_same_str():
    a, b = NumberKind(Plain("x")), NumberKind("x")
    assert a == b and b == a and hash(a) == hash(b) and {a: 1}[b] == {b: 1}[a] == 1
    assert sin(a) == sin(b) and hash(sin(a)) == hash(sin(b))
    assert NumberKind(NeverEqual("x")) != b and b != NumberKind(NeverEqual("x"))


def test_a_name_of_a_str_subclass_with_its_own_hash_equals_the_same_exact_str():
    assert_same_symbol(CaseFolded("X"), "x")
    assert_same_symbol(Delegating("a"), "a")


def test_names_of_str_subclasses_that_are_equal_and_hash_alike_give_the_same_symbol():
    assert_same_symbol(Plain("a"), Delegating("a"))
    assert_same_symbol(DescribedFold("X"), DescribedFold("x"))


def test_a_name_is_hashed_by_calling_its_hash_and_not_by_looking_up_hash_on_its_class():
    with pytest.raises(TypeError, match="unhashable literal in expression"):
        hash(NumberKind(StaticHash("x")))
    looked_up = CountingMeta.looked_up
    name = Counted("x")
    assert_same_symbol(name, name)
    assert CountingMeta.looked_up == looked_up


@pytest.mark.skipif(sys.version_info >= (3, 12), reason="the recursion limit counts calls from C only before 3.12")
def test_an_expression_built_at_the_recursion_limit_is_hashable():
    def deepest(value):
        try:
            built = deepest(value)
        except RecursionError:
            built = None
        if built is None:
            try:
                built = NumberKind(value)
            except RecursionError:
                pass
        return built

    for value in (1 << 300, "\ud800", Plain("\ud800")):
        built = deepest(value)
        assert built == NumberKind(value) and hash(built) == hash(NumberKind(value))


def test_minus_one_and_minus_two_hash_differently():
    assert hash(NumberKind(-1)) != hash(NumberKind(-2))
    assert hash(Mul(-1, x)) != hash(Mul(-2, x))


def test_literals_of_different_types_with_equal_values_are_different():
    IntOrBool = declare_kind("IntOrBool", literals=(int, bool))
    for number, truth in ((1, True), (0, False)):
        assert type(IntOrBool(truth).value) is bool and type(IntOrBool(number).value) is int
        assert IntOrBool(number) != IntOrBool(truth)
        assert hash(IntOrBool(number)) != hash(IntOrBool(truth))


def similar_expressions():
    symbols = [NumberKind(f"x{i}") for i in range(500)] + [NumberKind(c) for c in "abcdefghijklmnopqrstuvwxyz"]
    for coefficient in range(-200, 200):
        for symbol in symbols:
            yield Mul(coefficient, symbol)
    for i in range(250):
        for j in range(250):
            yield Add(Pow(symbols[i % 50], i), j)


def test_structurally_similar_expressions_rarely_collide():
    hashes = [hash(e) for e in similar_expressions()]
    assert len(hashes) > 250_000
    if sys.hash_info.width == 64:
        assert len(set(hashes)) == len(hashes)
    low_bits = {h & 0xFFFF_FFFF for h in hashes}
    assert len(hashes) - len(low_bits) < 60


def test_integers_whose_products_fold_to_all_ones_under_the_golden_ratio_multiplier_hash_differently():
    five = [-730704517569662592, -6878877579455372075, 6878877579455372074, 730704517569662591, 4112007255848680780]
    assert len({hash(NumberKind(n)) for n in five}) == 5


def test_integers_that_differ_in_bits_63_and_68_hash_differently():
    assert hash(NumberKind(2**63)) != hash(NumberKind(2**68))
    assert hash(NumberKind(2**63 + 5)) != hash(NumberKind(2**68 + 5))


def test_powers_of_two_hash_differently():
    assert len({hash(NumberKind(1 << i)) for i in range(63)}) == 63
    assert len({hash(NumberKind(-(1 << i))) for i in range(64)}) == 64


def test_hashes_of_integers_and_bools_do_not_depend_on_the_python_hash_seed():
    code = (
        "from exprcore.core import declare_kind\n"
        "from exprcore_numbers import Add, Mul, NumberKind, Pow\n"
        "K = declare_kind('K', literals=(int, bool))\n"
        "print(hash(Mul(2, Pow(3, -1))), hash(Add(-1, 2**200)), hash(K(True)), hash(K(-(2**300))))"
    )
    path = os.pathsep.join(p for p in sys.path if p)
    outputs = {
        subprocess.run(
            [sys.executable, "-c", code], env={**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": path},
            capture_output=True, text=True, check=True,
        ).stdout
        for seed in ("1", "2", "3")
    }
    assert len(outputs) == 1
