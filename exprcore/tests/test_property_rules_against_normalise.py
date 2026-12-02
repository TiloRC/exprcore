import pytest

from exprcore.assumptions import declare_function, false, true
from exprcore.core import Many, declare_constant, declare_kind
from exprcore.normalising import declare_properties, normalise, property_rules
from exprcore.rewriting import rewrite, rule
from exprcore_logic import And, Not, Or
from exprcore_numbers import (
    Add,
    BoolKind,
    IsInteger,
    Lt,
    Mul,
    Ne,
    NumberKind,
    Pow,
    Rational,
    log,
    sin,
)
from exprcore_numbers.arithmetic_rules import rules as arithmetic_rules

x, y, z = (NumberKind(name) for name in "xyz")
p, q = BoolKind("p"), BoolKind("q")
n = NumberKind

FUNCTIONS = [Add, Mul, Pow, And, Or, Not]
RULES = [r for F in FUNCTIONS for r in property_rules(F)]

Word = declare_kind("RulesWord")
w, empty = Word("w"), declare_constant("rules_empty", Word)
Join = declare_function("RulesJoin", Many(Word), returns=Word, domain=true)
declare_properties(Join, is_associative=True, identity_element=empty)

CountIsLiteral = declare_function("RulesCountIsLiteral", NumberKind, returns=BoolKind, domain=true)
COUNTS = [NumberKind("m"), NumberKind("n")]


def flattened_sorted_evaluated(e):
    return normalise(e, only_properties=["is_associative", "is_commutative"])


def until_nothing_changes(step, e):
    for _ in range(100):
        after = step(e)
        if after == e:
            return e
        e = after
    raise AssertionError(f"still changing after 100 steps: {e!r}")


def rewritten(e, ask=None, rules=RULES):
    return until_nothing_changes(lambda e: rewrite(e, rules, ask), e)


def agree(e, ask=None, rules=RULES):
    by_properties = flattened_sorted_evaluated(normalise(e, ask))
    by_rules = flattened_sorted_evaluated(rewritten(e, ask, rules))
    return by_properties == by_rules or f"normalise gives {by_properties!r}, the rules give {by_rules!r}"


def only_for_literal_counts(r):
    counts = [CountIsLiteral(count) for count in r.variables if count in COUNTS]
    if not counts or "copies" not in r.name:
        return r
    needed = counts if r.condition is None else [*counts, r.condition]
    return rule(r.pattern, r.replacement, when=And(*needed), name=r.name)


def parts(condition, ask):
    if not condition.is_atom and condition.head == And:
        return [part for arg in condition.args for part in parts(arg, ask)]
    if not condition.is_atom and condition.head == CountIsLiteral:
        return [BoolKind(condition.args[0].is_literal)]
    condition = normalise(condition, ask)
    return list(condition.args) if not condition.is_atom and condition.head == And else [condition]


def asked_in_normal_parts(ask):
    ask = ask or (lambda condition: False)
    return lambda condition: all(part == true or part != false and ask(part) is True for part in parts(condition, ask))


def counts_beside_several_factors():
    m, k = COUNTS
    for several in (2, 3, 4):
        factors = [NumberKind(f"a{i}") for i in range(several)]
        yield rule(Add(Mul(*factors), Mul(m, *factors)), Mul(Add(1, m), *factors), name="add_copy_and_copies")
        yield rule(Add(Mul(m, *factors), Mul(k, *factors)), Mul(Add(m, k), *factors), name="add_copies_and_copies")


RULES_FOR_LITERAL_COUNTS = [only_for_literal_counts(r) for r in [*RULES, *counts_beside_several_factors()]]
ONE_OR_NO_WRITTEN_COPIES = [r for r in arithmetic_rules if r.name in ("pow_one", "pow_zero")]


def agree_with_the_recorded_differences_set_aside(e, ask=None):
    ask = asked_in_normal_parts(ask)

    def rewritten_with(rules, e):
        return until_nothing_changes(lambda e: flattened_sorted_evaluated(rewrite(e, rules, ask)), e)

    def with_one_or_no_copies_unwritten(e):
        return rewritten_with(RULES_FOR_LITERAL_COUNTS + ONE_OR_NO_WRITTEN_COPIES, e)

    by_properties = with_one_or_no_copies_unwritten(rewritten_with(RULES_FOR_LITERAL_COUNTS, normalise(e, ask)))
    by_rules = with_one_or_no_copies_unwritten(rewritten_with(RULES_FOR_LITERAL_COUNTS, flattened_sorted_evaluated(e)))
    return by_properties == by_rules or f"after normalise {by_properties!r}, the rules alone give {by_rules!r}"


def everything(condition):
    return True


def x_is_not_zero(condition):
    return condition == Ne(x, 0)


def without_y_or_z(condition):
    return not {y, z} & atoms(condition)


def not_that_a_symbol_is_an_integer(condition):
    return IsInteger not in atoms(condition)


def atoms(e):
    if e.is_atom:
        return {e}
    return {e.head}.union(*(atoms(arg) for arg in e.args))


def test_the_rules_of_the_number_and_logic_functions():
    assert [repr(r) for r in RULES] == [
        "Rule(Add(a, 0), a, name='add_identity')",
        "Rule(Add(a, a), Mul(2, a), name='add_two_copies')",
        "Rule(Add(a, Mul(m, a)), Mul(Add(1, m), a), name='add_copy_and_copies')",
        "Rule(Add(Mul(m, a), Mul(n, a)), Mul(Add(m, n), a), name='add_copies_and_copies')",
        "Rule(Mul(a, 1), a, name='mul_identity')",
        "Rule(Mul(a, 0), 0, name='mul_absorbing')",
        "Rule(Mul(a, a), Pow(a, 2), name='mul_two_copies')",
        (
            "Rule(Mul(a, Pow(a, m)), Pow(a, Add(1, m)), "
            "when=And(Or(Gt(re(m), 0), Ne(a, 0)), Or(Gt(re(Add(1, m)), 0), Ne(a, 0))), name='mul_copy_and_copies')"
        ),
        (
            "Rule(Mul(Pow(a, m), Pow(a, n)), Pow(a, Add(m, n)), "
            "when=And(Or(Gt(re(m), 0), Ne(a, 0)), Or(Gt(re(n), 0), Ne(a, 0)), Or(Gt(re(Add(m, n)), 0), Ne(a, 0))), "
            "name='mul_copies_and_copies')"
        ),
        (
            "Rule(Pow(Pow(base, first), second), Pow(base, Mul(first, second)), "
            "when=And(IsInteger(second), Or(Gt(re(first), 0), Ne(base, 0))), name='pow_applied_twice')"
        ),
        "Rule(And(a, true), a, name='and_identity')",
        "Rule(And(a, false), false, name='and_absorbing')",
        "Rule(And(a, a), a, name='and_idempotent')",
        "Rule(Or(a, false), a, name='or_identity')",
        "Rule(Or(a, true), true, name='or_absorbing')",
        "Rule(Or(a, a), a, name='or_idempotent')",
        "Rule(Not(Not(p)), p, name='not_applied_twice')",
    ]


def test_the_rules_for_counted_copies_need_a_function_that_adds_the_counts():
    Scaled = declare_kind("RulesScaled")
    s = Scaled("s")
    Sum = declare_function("RulesSum", Many(Scaled), returns=Scaled, domain=true)
    Each = declare_function("RulesEach", NumberKind("times"), s, returns=Scaled, domain=true)
    declare_properties(Sum, is_associative=True, repetition=Each(2, s))

    Gaussian = declare_kind("RulesGaussian", literals=complex, convert={int: complex})
    Turned = declare_function("RulesTurned", Gaussian("turns"), s, returns=Scaled, domain=true)
    Whole = declare_function("RulesWhole", Many(Scaled), returns=Scaled, domain=true)
    declare_properties(Whole, is_associative=True, repetition=Turned(2, s))

    assert [r.name for r in property_rules(Sum)] == [
        "rulessum_two_copies", "rulessum_copy_and_copies", "rulessum_copies_and_copies",
    ]
    assert [repr(r) for r in property_rules(Whole)] == [
        "Rule(RulesWhole(a, a), RulesTurned((2+0j), a), name='ruleswhole_two_copies')",
    ]


SAME_UP_TO_FORM = {
    "order": (Add(y, x, 0), None, Add(x, y), Add(y, x)),
    "nesting": (Add(Add(y, 0), Add(x, z)), None, Add(x, y, z), Add(y, Add(x, z))),
    "one argument": (Add(Mul(x, 1)), None, x, Add(x)),
    "no argument": (Add(x, Mul()), None, Add(1, x), Add(x, Mul())),
    "literals not evaluated": (Add(Mul(2, x), Mul(3, x)), None, Mul(5, x), Mul(Add(2, 3), x)),
    "a literal is a copy": (Mul(2, 2, x), None, Mul(4, x), Mul(Pow(2, 2), x)),
}

GAP_IN_THE_RULES = {
    "a rule cannot ask that a count is a literal, so a symbol is a count":
        (Add(x, Mul(x, y)), None, Add(x, Mul(x, y)), Mul(Add(1, y), x)),
    "a rule cannot ask that a count is a literal, so a literal is counted":
        (Add(2, Mul(2, x)), None, Add(2, Mul(2, x)), Mul(Add(1, x), 2)),
    "a rule cannot ask that a count is a literal, so powers of a symbol add":
        (Mul(x, Pow(x, y)), everything, Mul(x, Pow(x, y)), Pow(x, Add(1, y))),
    "no rule says that no copies are the identity":
        (Mul(x, Pow(x, -1)), everything, n(1), Pow(x, Add(1, -1))),
    "no rule says that one copy is the argument":
        (Mul(Pow(x, 2), Pow(x, -1)), everything, x, Pow(x, Add(2, -1))),
    "no rule says that no copies are the identity, and then the power of no copies is applied twice":
        (Pow(Mul(y, Pow(y, -1)), y), everything, Pow(1, y), Pow(y, Mul(Add(1, -1), y))),
}

OMISSION_IN_NORMALISE = {
    "the absorbing element absorbs every argument or none":
        (Mul(0, x, log(x)), None, Mul(0, x, log(x)), Mul(0, log(x))),
    "the absorbing element of Or absorbs every argument or none":
        (Or(true, p, Lt(x, y)), None, Or(true, p, Lt(x, y)), Or(true, Lt(x, y))),
    "copies of an argument not known to have a value are not counted":
        (Mul(log(x), log(x)), None, Mul(log(x), log(x)), Pow(log(x), 2)),
}

OMISSION_IN_REWRITE = {
    "literals are not evaluated, so the identity is not seen":
        (Add(1, y, -1), None, y, Add(1, y, -1)),
    "literals are not evaluated, so the absorbing element is not seen":
        (Add(x, Mul(-1, x)), None, n(0), Mul(Add(1, -1), x)),
    "literals are not evaluated first, so a rule applies to them":
        (Pow(Pow(2, 3), x), everything, Pow(8, x), Pow(2, Mul(3, x))),
    "a condition is asked as written, not evaluated":
        (Pow(Pow(x, 3), -1), None, Pow(x, -3), Pow(Pow(x, 3), -1)),
    "a condition is asked as written, so three copies are not counted":
        (Mul(x, x, x), None, Pow(x, 3), Mul(Pow(x, 2), x)),
    "a domain is asked as written, so a power is not known to have a value":
        (Mul(0, Pow(x, 2)), None, n(0), Mul(0, Pow(x, 2))),
    "a condition is asked whole, not part by part":
        (Mul(Pow(x, -1), Pow(x, -2)), x_is_not_zero, Pow(x, -3), Mul(Pow(x, -1), Pow(x, -2))),
    "a condition that evaluates to false is asked":
        (Pow(Pow(x, 2), Rational(1, 2)), everything, Pow(Pow(x, 2), Rational(1, 2)), Pow(x, Mul(2, Rational(1, 2)))),
    "a count beside several factors is not matched":
        (Add(Mul(2, x, y), Mul(x, y)), None, Mul(3, x, y), Add(Mul(2, x, y), Mul(x, y))),
}

NOT_SET_ASIDE = [Pow(Mul(y, Pow(y, -1)), y)]

DISAGREEMENTS = {**GAP_IN_THE_RULES, **OMISSION_IN_NORMALISE, **OMISSION_IN_REWRITE}


def examples(table):
    return pytest.mark.parametrize("e, ask, by_properties, by_rules", list(table.values()), ids=list(table))


@examples({**SAME_UP_TO_FORM, **DISAGREEMENTS})
def test_what_normalise_gives_and_what_the_rules_give(e, ask, by_properties, by_rules):
    assert (normalise(e, ask), rewritten(e, ask)) == (by_properties, by_rules)


@examples(SAME_UP_TO_FORM)
def test_normalise_and_the_rules_differ_in_form_only(e, ask, by_properties, by_rules):
    assert by_properties != by_rules and agree(e, ask) is True


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="a law of normalise that no rule can state")
@examples(GAP_IN_THE_RULES)
def test_the_rules_say_what_normalise_applies(e, ask, by_properties, by_rules):
    assert agree(e, ask) is True


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="normalise leaves what the rules rewrite")
@examples(OMISSION_IN_NORMALISE)
def test_normalise_does_what_the_rules_do(e, ask, by_properties, by_rules):
    assert agree(e, ask) is True


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="rewrite does not evaluate, or asks a condition as written")
@examples(OMISSION_IN_REWRITE)
def test_rewrite_does_what_normalise_does(e, ask, by_properties, by_rules):
    assert agree(e, ask) is True


@examples(DISAGREEMENTS)
def test_each_disagreement_is_one_of_the_differences_set_aside(e, ask, by_properties, by_rules):
    if e in NOT_SET_ASIDE:
        pytest.xfail("the fuzz test does not ask that a symbol is an integer")
    assert agree_with_the_recorded_differences_set_aside(e, ask) is True


def test_a_condition_that_evaluates_to_false_makes_rewrite_change_the_value():
    e = Pow(Pow(x, 2), Rational(1, 2))

    assert normalise(IsInteger(Rational(1, 2))) == false
    assert normalise(e, everything) == e
    assert flattened_sorted_evaluated(rewritten(e, everything)) == Pow(x, 1)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="the identity rule is written for the right only, and matches two arguments only")
@pytest.mark.parametrize("e", [Join(empty, w), Join(w, empty, w)])
def test_the_rules_remove_an_identity_that_is_not_commutative(e):
    assert normalise(e) != e and rewritten(e, rules=property_rules(Join)) == normalise(e)


def number(rng, depth=3):
    if depth == 0 or rng.random() < 0.3:
        return rng.choice([x, y, x, y, z, n(0), n(1), n(2), n(-1), n(3), log(x), sin(y)])
    f = rng.choice([Add, Add, Mul, Mul, Pow])
    arity = 2 if f == Pow else rng.choice([2, 2, 3])
    return f(*(number(rng, depth - 1) for _ in range(arity)))


def condition(rng, depth=3):
    if depth == 0 or rng.random() < 0.3:
        if rng.random() < 0.2:
            return Lt(number(rng, 1), number(rng, 1))
        return rng.choice([p, q, p, q, true, false])
    f = rng.choice([And, Or, Not])
    arity = 1 if f == Not else rng.choice([2, 2, 3])
    return f(*(condition(rng, depth - 1) for _ in range(arity)))


def number_or_condition(rng):
    return number(rng) if rng.random() < 0.7 else condition(rng)


ASKS = [None, everything, without_y_or_z]


def for_every_ask(check, asks=ASKS):
    def holds(e, rng):
        for ask in asks:
            outcome = check(e, ask)
            if outcome is not True:
                return f"{outcome} when asking {getattr(ask, '__name__', ask)}"
        return True

    return holds


@pytest.mark.fuzz
@pytest.mark.xfail(reason="the examples of DISAGREEMENTS")
def test_normalise_agrees_with_the_property_rules(fuzz):
    fuzz.check(number_or_condition, for_every_ask(agree))


@pytest.mark.fuzz
def test_normalise_agrees_with_the_property_rules_once_the_recorded_differences_are_set_aside(fuzz):
    asks = [None, not_that_a_symbol_is_an_integer]
    fuzz.check(number_or_condition, for_every_ask(agree_with_the_recorded_differences_set_aside, asks))


@pytest.mark.fuzz
def test_flattening_sorting_and_evaluating_leaves_what_normalise_gives(fuzz):
    def holds(e, rng):
        for ask in ASKS:
            normal = normalise(e, ask)
            if flattened_sorted_evaluated(normal) != normal:
                return f"{normal!r} becomes {flattened_sorted_evaluated(normal)!r}"
        return True

    fuzz.check(number_or_condition, holds)
