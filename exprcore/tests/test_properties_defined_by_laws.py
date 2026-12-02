from functools import cache

import pytest

from exprcore.assumptions import BoolKind, declare_function, false, true
from exprcore.core import Many
from exprcore.normalising import declare_properties, normalise, property_rules
from exprcore_logic import Or
from exprcore_numbers import Gt, Ne, NumberKind, re

x, y, a, b, p = NumberKind("x"), NumberKind("y"), NumberKind("a"), NumberKind("b"), BoolKind("p")

Add = declare_function("Add", Many(NumberKind), returns=NumberKind, domain=true)
Mul = declare_function("Mul", Many(NumberKind), returns=NumberKind, domain=true)
Pow = declare_function("Pow", x, a, returns=NumberKind, domain=Or(Ne(x, 0), Gt(re(a), 0)))
sin = declare_function("sin", NumberKind, returns=NumberKind, domain=true)
Eq = declare_function("Eq", NumberKind, NumberKind, returns=BoolKind, domain=true)
IsInteger = declare_function("IsInteger", NumberKind, returns=BoolKind, domain=true)
And = declare_function("And", Many(BoolKind), returns=BoolKind, domain=true)
Not = declare_function("Not", BoolKind, returns=BoolKind, domain=true)

not_defined_yet = pytest.mark.xfail(strict=True, raises=ImportError, reason="define_property is not written yet")


built_in_today = pytest.mark.xfail(
    strict=True, raises=(AssertionError, pytest.fail.Exception), reason="the core still has these properties built in",
)

SHORT_FORMS = {
    "is_idempotent": True,
    "does_nothing_twice": True,
    "is_its_own_inverse": True,
    "same_arguments_give": 0,
    "identity_element": 0,
    "right_identity_element": 0,
    "left_identity_element": 0,
    "absorbing_element": 0,
    "right_absorbing_element": 0,
    "left_absorbing_element": 0,
}


def one(name):
    return declare_function(name, NumberKind, returns=NumberKind, domain=true)


def two(name, returns=NumberKind):
    return declare_function(name, NumberKind, NumberKind, returns=returns, domain=true)


def many(name):
    return declare_function(name, Many(NumberKind), returns=NumberKind, domain=true)


def rules_of(F):
    return {rule.pattern: rule.replacement for rule in property_rules(F)}


@built_in_today
@pytest.mark.parametrize("name, value", SHORT_FORMS.items())
def test_a_property_that_has_not_been_defined_is_refused(name, value):
    Plain = two(f"Plain_{name}")
    with pytest.raises(TypeError, match=f"^{name} is not a defined property$"):
        declare_properties(Plain, **{name: value})
    assert dict(Plain.properties) == {}


def test_associative_and_commutative_need_no_definition_and_no_law_is_applied():
    Bag = declare_function(
        "Bag", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate=lambda *numbers: NumberKind(sum(number.value for number in numbers)),
    )
    declare_properties(Bag, is_associative=True, is_commutative=True)
    assert property_rules(Bag) == []
    assert normalise(Bag(x, x)) == Bag(x, x)
    assert normalise(Bag(y, 0, x)) == Bag(0, x, y)
    assert normalise(Bag(y, Bag(2, x), 3)) == Bag(5, x, y)


@not_defined_yet
def test_a_property_defined_under_any_name_is_applied_only_where_it_is_declared():
    from exprcore.normalising import F, define_property, x

    define_property(
        "keeps_one_of_equal_arguments",
        laws={
            F(x, x):
                x,
        },
    )
    Kept, Plain = two("Kept"), two("Plain")
    declare_properties(Kept, keeps_one_of_equal_arguments=True)
    assert normalise(Kept(y, y)) == y
    assert normalise(Plain(y, y)) == Plain(y, y)
    assert property_rules(Plain) == []


@cache
def the_short_forms():
    from exprcore.normalising import F, a, define_property, e, v, x, z

    define_property(
        "is_idempotent",
        laws={
            F(x, x):
                x,
        },
    )
    define_property(
        "does_nothing_twice",
        laws={
            F(F(x)):
                F(x),
            F(F(x, a), a):
                F(x, a),
        },
    )
    define_property(
        "is_its_own_inverse",
        laws={
            F(F(x)):
                x,
        },
    )
    define_property(
        "same_arguments_give",
        given=v,
        laws={
            F(x, x):
                v,
        },
    )
    define_property(
        "identity_element",
        given=e,
        laws={
            F(x, e):
                x,
            F(e, x):
                x,
        },
    )
    define_property(
        "right_identity_element",
        given=e,
        laws={
            F(x, e):
                x,
        },
    )
    define_property(
        "left_identity_element",
        given=e,
        laws={
            F(e, x):
                x,
        },
    )
    define_property(
        "absorbing_element",
        given=z,
        laws={
            F(x, z):
                z,
            F(z, x):
                z,
        },
    )
    define_property(
        "right_absorbing_element",
        given=z,
        laws={
            F(x, z):
                z,
        },
    )
    define_property(
        "left_absorbing_element",
        given=z,
        laws={
            F(z, x):
                z,
        },
    )


@cache
def the_number_and_logic_functions():
    the_short_forms()

    declare_properties(
        Add,
        is_associative=True,
        is_commutative=True,
        identity_element=0,
        repetition={
            Add(Mul(a, x), Mul(b, x)):
                Mul(Add(a, b), x),
        },
        inverse={
            Add(x, Mul(-1, x)):
                0,
        },
    )
    declare_properties(
        Mul,
        is_associative=True,
        is_commutative=True,
        identity_element=1,
        absorbing_element=0,
        repetition={
            Mul(Pow(x, a), Pow(x, b)):
                Pow(x, Add(a, b)),
        },
        inverse={
            Mul(x, Pow(x, -1)):
                1,
        },
    )
    declare_properties(
        Pow,
        right_identity_element=1,
        left_absorbing_element=1,
        applied_twice={
            Pow(Pow(x, a), b):
                Pow(x, Mul(a, b)),
        },
        applied_twice_when=IsInteger(b),
        applied_to_each={
            Pow(Mul(x, y), a):
                Mul(Pow(x, a), Pow(y, a)),
        },
        applied_to_each_when=IsInteger(a),
    )
    declare_properties(
        And,
        is_associative=True,
        is_commutative=True,
        is_idempotent=True,
        identity_element=true,
        absorbing_element=false,
        inverse={
            And(p, Not(p)):
                false,
        },
    )
    declare_properties(Not, is_its_own_inverse=True)
    declare_properties(
        Eq,
        same_arguments_give=true,
    )
    declare_properties(
        sin,
        passes_through={
            sin(Mul(-1, x)):
                Mul(-1, sin(x)),
        },
    )


@not_defined_yet
def test_a_property_with_nothing_given_is_declared_with_true():
    the_short_forms()
    Larger = two("Larger")
    declare_properties(Larger, is_idempotent=True)
    assert rules_of(Larger) == {Larger(x, x): x}
    assert normalise(Larger(y, y)) == y


@not_defined_yet
def test_a_property_with_something_given_is_declared_with_that_value():
    the_short_forms()
    Same = two("Same", returns=BoolKind)
    declare_properties(Same, same_arguments_give=true)
    assert rules_of(Same) == {Same(x, x): true}
    assert normalise(Same(y, y)) == true


@not_defined_yet
def test_only_the_law_that_fits_the_number_of_arguments_is_declared():
    the_short_forms()
    Round, RoundTo = one("Round"), two("RoundTo")
    declare_properties(Round, does_nothing_twice=True)
    declare_properties(RoundTo, does_nothing_twice=True)
    assert rules_of(Round) == {Round(Round(x)): Round(x)}
    assert rules_of(RoundTo) == {RoundTo(RoundTo(x, a), a): RoundTo(x, a)}


@not_defined_yet
def test_a_declaration_where_no_law_fits_the_number_of_arguments_is_refused():
    the_short_forms()
    with pytest.raises(TypeError):
        declare_properties(one("Negate"), is_idempotent=True)


@not_defined_yet
def test_a_declaration_where_no_law_fits_the_kinds_is_refused():
    the_short_forms()
    with pytest.raises(TypeError):
        declare_properties(two("Equal", returns=BoolKind), identity_element=0)


@not_defined_yet
def test_a_commutative_function_has_one_identity_rule():
    the_short_forms()
    Sum = many("Sum")
    declare_properties(Sum, is_associative=True, is_commutative=True, identity_element=0)
    assert rules_of(Sum) == {Sum(x, 0): x}


@not_defined_yet
def test_a_function_that_is_not_commutative_has_an_identity_rule_for_each_side():
    the_short_forms()
    Join = many("Join")
    declare_properties(Join, is_associative=True, identity_element=0)
    assert rules_of(Join) == {Join(x, 0): x, Join(0, x): x}


@not_defined_yet
def test_an_identity_element_on_one_side_has_one_rule_and_stays_on_the_other_side():
    the_short_forms()
    Power = two("Power")
    declare_properties(Power, right_identity_element=1)
    assert rules_of(Power) == {Power(x, 1): x}
    assert normalise(Power(1, y)) == Power(1, y)


@not_defined_yet
def test_a_law_with_an_associative_function_directly_inside_itself_is_dropped():
    the_short_forms()
    Least = many("Least")
    declare_properties(Least, is_associative=True, is_idempotent=True, does_nothing_twice=True)
    assert rules_of(Least) == {Least(x, x): x}


@not_defined_yet
def test_a_law_written_in_full_is_the_rule():
    the_number_and_logic_functions()
    assert rules_of(Not) == {Not(Not(p)): p}
    assert rules_of(Eq) == {Eq(x, x): true}
    assert rules_of(sin) == {sin(Mul(-1, x)): Mul(-1, sin(x))}


@not_defined_yet
@pytest.mark.parametrize("expression, normal_form", [
    (Not(Not(p)), p),
    (Eq(x, x), true),
    (Pow(x, 1), x),
    (Pow(1, x), NumberKind(1)),
    (And(p, Not(p)), false),
    (Add(x, Mul(-1, x)), NumberKind(0)),
    (sin(Mul(-1, x)), Mul(-1, sin(x))),
])
def test_the_declared_laws_are_applied(expression, normal_form):
    the_number_and_logic_functions()
    assert normalise(expression) == normal_form


@not_defined_yet
def test_a_law_is_applied_where_the_domain_of_its_left_side_holds():
    the_number_and_logic_functions()
    assert normalise(Mul(x, Pow(x, -1)), lambda condition: condition == Ne(x, 0)) == NumberKind(1)
    assert normalise(Mul(x, Pow(x, -1))) == Mul(x, Pow(x, -1))


@not_defined_yet
def test_a_law_with_a_condition_is_applied_where_the_condition_holds():
    the_number_and_logic_functions()
    assert normalise(Pow(Pow(x, a), b), lambda condition: condition == IsInteger(b)) == Pow(x, Mul(a, b))
    assert normalise(Pow(Pow(x, a), b)) == Pow(Pow(x, a), b)
