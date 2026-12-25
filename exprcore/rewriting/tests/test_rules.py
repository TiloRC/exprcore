import exprcore_numbers.arithmetic_rules
import pytest
from exprcore.essentials.booleans import true
from exprcore.rewriting import flat, is_flat, is_unordered, rule, unordered
from exprcore_logic import And
from exprcore_numbers import Add, BoolKind, Lambda, Mul, Ne, NumberKind, Pow, declare_function, symbol, symbols
from exprcore.core import literal_constant

a, b = symbols("a b", NumberKind)


def test_stored_fields():
    r = rule(a * b / b, a, when=Ne(b, 0), name="example")
    assert (r.pattern, r.replacement, r.condition, r.name) == (
        Mul(Mul(a, b), Pow(b, -1)), a, Ne(b, 0), "example"
    )
    assert r.variables == (a, b) and r.erased == (b,)
    assert repr(r) == "Rule(Mul(Mul(a, b), Pow(b, -1)), a, when=Ne(b, 0), name='example')"


def test_arithmetic_rules():
    [mul_zero] = [r for r in exprcore_numbers.arithmetic_rules.rules if r.pattern == a * 0]
    assert mul_zero.replacement == literal_constant(0, NumberKind)
    assert mul_zero.condition is None
    assert mul_zero.erased == (a,)
    assert is_unordered(Add) and is_flat(Add) and is_unordered(Mul) and is_flat(Mul)
    assert not is_unordered(Pow) and not is_flat(Pow)


def test_rule_on_booleans():
    p = symbol("p", BoolKind)
    r = rule(And(p, true), p)
    assert r.replacement.kind is BoolKind and r.variables == (p,)


def test_refusals():
    with pytest.raises(ValueError, match="cannot be a bare symbol"):
        rule(a, a + 0)
    with pytest.raises(TypeError, match="pattern's kind NumberKind, got BoolKind"):
        rule(a + 0, a < b)
    with pytest.raises(TypeError, match=r"^NumberKind takes a literal of type int or Fraction, got float: 0\.5$"):
        rule(a + 0, 0.5)
    with pytest.raises(TypeError, match=r"or a value that BoolKind accepts, got bool: True$"):
        rule(And(symbol("p", BoolKind), true), True)
    with pytest.raises(ValueError, match="b is in the condition only"):
        rule(a + 0, a, when=Ne(b, 0))
    with pytest.raises(TypeError, match="must be a BoolKind expression, got True"):
        rule(a + 0, a, when=True)
    with pytest.raises(ValueError, match="two symbols named a of different kinds"):
        rule(Ne(a, 0), symbol("a", BoolKind))
    with pytest.raises(ValueError, match="cannot contain a Lambda yet"):
        rule(Lambda(b, b)(a), a)
    with pytest.raises(ValueError, match="already recorded as unordered"):
        unordered(Add)
    with pytest.raises(ValueError, match="arguments all have one kind"):
        unordered(declare_function("Pair", NumberKind, BoolKind, returns=NumberKind))
    with pytest.raises(ValueError, match="flat needs a function taking any number"):
        flat(Pow)
    with pytest.raises(TypeError, match="expects a declared function, got a"):
        is_flat(a)
