import pytest

from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import Lambda, Many, declare_kind
from exprcore_logic import Not
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import Add, IsInteger, Lt, Mul, Ne, NumberKind, Pow, Rational, log

x, y, n = NumberKind("x"), NumberKind("y"), NumberKind("n")
first, second = NumberKind("first"), NumberKind("second")
yes = lambda condition: True
n_is_an_integer = lambda condition: condition == IsInteger(n)
x_is_not_zero = lambda condition: condition == Ne(x, 0)

VectorKind = declare_kind("AppliedTwiceVectorKind")
v = VectorKind("v")
Rotate = declare_function("AppliedTwiceRotate", v, NumberKind("angle"), returns=VectorKind, domain=true)
declare_properties(Rotate, applied_twice={Rotate(Rotate(v, first), second): Rotate(v, Add(first, second))})

term = NumberKind("term")
Scale = declare_function("AppliedTwiceScale", NumberKind("count"), term, returns=NumberKind, domain=true)
declare_properties(Scale, applied_twice={Scale(second, Scale(first, term)): Scale(Mul(second, first), term)})

PathKind = declare_kind("AppliedTwicePathKind")
a, b, c = PathKind("a"), PathKind("b"), PathKind("c")
earlier, later = PathKind("earlier"), PathKind("later")
Then = declare_function("AppliedTwiceThen", Many(PathKind), returns=PathKind, domain=true)
declare_properties(Then, is_associative=True)
Before = declare_function("AppliedTwiceBefore", PathKind, PathKind, returns=PathKind, domain=true)
Move = declare_function("AppliedTwiceMove", VectorKind, PathKind, returns=VectorKind, domain=true)
declare_properties(Move, applied_twice={Move(Move(v, earlier), later): Move(v, Then(earlier, later))})
Act = declare_function("AppliedTwiceAct", PathKind, VectorKind, returns=VectorKind, domain=true)
declare_properties(Act, applied_twice={Act(later, Act(earlier, v)): Act(Before(later, earlier), v)})

IsSmall = declare_function("AppliedTwiceIsSmall", NumberKind, returns=BoolKind, domain=true)
Shift = declare_function("AppliedTwiceShift", v, NumberKind("distance"), returns=VectorKind, domain=true)
declare_properties(
    Shift,
    applied_twice={Shift(Shift(v, first), second): Shift(v, Add(first, second))},
    applied_twice_when=IsSmall(first),
)

Root = declare_function("AppliedTwiceRoot", term, NumberKind("degree"), returns=NumberKind, domain=Ne(term, 0))
declare_properties(Root, applied_twice={Root(Root(term, first), second): Root(term, Mul(first, second))})

p, q = BoolKind("p"), BoolKind("q")
Flip = declare_function("AppliedTwiceFlip", BoolKind, returns=BoolKind, domain=true)
declare_properties(Flip, applied_twice={Flip(Flip(p)): p})
Halve = declare_function("AppliedTwiceHalve", NumberKind, returns=NumberKind, domain=true)
declare_properties(Halve, applied_twice={Halve(Halve(x)): Mul(Rational(1, 4), x)})
Clamp = declare_function("AppliedTwiceClamp", NumberKind, NumberKind, returns=NumberKind, domain=true)
declare_properties(Clamp, applied_twice={Clamp(Clamp(x, first), second): Clamp(x, 0)}, applied_twice_when=Ne(second, 0))


def test_a_power_of_a_power_is_one_power_where_the_outer_exponent_is_an_integer():
    assert normalise(Pow(Pow(x, 3), -1)) == Pow(x, -3)
    assert normalise(Pow(Pow(x, Rational(1, 2)), 2)) == Pow(x, 1)
    assert normalise(Pow(Pow(x, 2), Rational(1, 2))) == Pow(Pow(x, 2), Rational(1, 2))
    assert normalise(Pow(Pow(x, 2), Rational(1, 2)), yes) == Pow(Pow(x, 2), Rational(1, 2))


def test_every_level_is_joined():
    assert normalise(Pow(Pow(Pow(x, 2), 3), 2)) == Pow(x, 12)
    assert normalise(Pow(Pow(Pow(x, Rational(1, 2)), Rational(1, 2)), 4)) == Pow(x, 1)
    assert normalise(Rotate(Rotate(Rotate(Rotate(v, 1), x), 2), x)) == Rotate(v, Add(3, Mul(2, x)))


def test_a_literal_result_is_evaluated():
    assert normalise(Pow(Pow(2, x), 0), yes) == NumberKind(1)
    assert normalise(Pow(Pow(Pow(2, x), Add(1, Mul(-1, x))), 0), yes) == NumberKind(1)


def test_a_power_of_a_power_stays_where_the_inner_power_may_have_no_value():
    assert normalise(Pow(Pow(x, -1), -1)) == Pow(Pow(x, -1), -1)
    assert normalise(Pow(Pow(x, -1), -1), x_is_not_zero) == Pow(x, 1)
    assert normalise(Pow(Pow(x, y), 2)) == Pow(Pow(x, y), 2)
    assert normalise(Pow(Pow(x, y), 2), yes) == Pow(x, Mul(2, y))
    assert normalise(Pow(Pow(0, -1), -1), yes) == Pow(Pow(0, -1), -1)


def test_a_quotient_of_powers_is_one_power_where_the_base_is_not_zero():
    assert normalise(x**2 / x**3) == Mul(Pow(x, -3), Pow(x, 2))
    assert normalise(x**2 / x**3, yes) == Pow(x, -1)
    assert normalise(x**2 / x**3, x_is_not_zero) == Pow(x, -1)


def test_a_condition_that_is_not_a_literal_is_given_to_ask():
    assert normalise(Pow(Pow(x, 2), n)) == Pow(Pow(x, 2), n)
    assert normalise(Pow(Pow(x, 2), n), n_is_an_integer) == Pow(x, Mul(2, n))
    asked = []
    e = Shift(Shift(v, Add(x, 0)), y)
    assert normalise(e, asked.append) == Shift(Shift(v, x), y)
    assert asked == [IsSmall(x)]
    assert normalise(e, lambda condition: condition == IsSmall(x)) == Shift(v, Add(x, y))


def test_the_inner_application_must_have_a_value_whatever_function_is_applied_twice():
    e = Root(Root(x, 2), 3)
    assert normalise(e) == e
    assert normalise(e, x_is_not_zero) == Root(x, 6)
    assert normalise(Root(Root(log(x), 2), 3), lambda condition: condition == Ne(log(x), 0)) == Root(log(x), 6)


def test_a_power_of_a_product_and_a_multiple_of_a_sum_are_left_alone():
    assert normalise(Pow(Mul(x, y), -1)) == Pow(Mul(x, y), -1)
    assert normalise(Mul(2, Add(x, y))) == Mul(2, Add(x, y))
    assert normalise(Pow(x, 1)) == Pow(x, 1)


def test_the_second_argument_can_be_the_one_acted_on():
    assert normalise(Scale(2, Scale(3, x))) == Scale(6, x)
    assert normalise(Scale(y, Scale(3, Scale(x, 2)))) == Scale(Mul(3, x, y), 2)
    assert normalise(Scale(Scale(2, 3), x)) == Scale(Scale(2, 3), x)


def test_the_two_amounts_are_combined_in_the_order_declared():
    assert normalise(Move(Move(Move(v, a), b), c)) == Move(v, Then(a, b, c))
    assert normalise(Move(Move(v, Then(a, b)), Then(c, a))) == Move(v, Then(a, b, c, a))
    assert normalise(Act(c, Act(b, Act(a, v)))) == Act(Before(c, Before(b, a)), v)


def test_applied_twice_is_chosen_like_any_property():
    e = Add(Pow(Pow(x, 3), 2), 0)
    assert normalise(e, without_properties=["applied_twice"]) == Pow(Pow(x, 3), 2)
    assert normalise(e, only_properties=["applied_twice"]) == Add(Pow(x, 6), 0)
    assert normalise(e, without_functions=[(Pow, "applied_twice")]) == Pow(Pow(x, 3), 2)
    assert normalise(e, only_functions=[(Pow, "applied_twice")]) == Add(Pow(x, Mul(3, 2)), 0)
    assert normalise(e, without_functions=[Pow]) == Pow(Pow(x, 3), 2)
    nested = Rotate(Rotate(v, Pow(Pow(x, 3), 2)), 1)
    assert normalise(nested, only_properties=[("applied_twice", Rotate)]) == Rotate(v, Add(Pow(Pow(x, 3), 2), 1))
    assert normalise(nested, without_properties=[("applied_twice", Rotate)]) == Rotate(Rotate(v, Pow(x, 6)), 1)


def test_the_condition_is_kept_when_only_applied_twice_is_chosen():
    e = Pow(Pow(x, 2), Rational(1, 2))
    assert normalise(e, only_properties=["applied_twice"]) == e
    assert normalise(e, only_functions=[(Pow, "applied_twice")]) == e
    assert normalise(Shift(Shift(v, x), y), only_properties=["applied_twice"]) == Shift(Shift(v, x), y)


def test_the_condition_is_not_chosen_apart_from_applied_twice():
    for choice in ("only_properties", "without_properties"):
        with pytest.raises(ValueError, match=r"^'applied_twice_when' is applied with 'applied_twice': name that property$"):
            normalise(x, **{choice: ["applied_twice_when"]})
    with pytest.raises(ValueError, match=r"^'applied_twice_when' is applied with 'applied_twice'"):
        normalise(x, without_functions=[(Pow, "applied_twice_when")])


@pytest.mark.parametrize("ask", [None, yes, x_is_not_zero, n_is_an_integer])
@pytest.mark.parametrize("e", [
    Pow(Pow(x, 3), -1),
    Pow(Pow(x, -1), -1),
    Pow(Pow(Pow(x, y), 2), n),
    Pow(Pow(Pow(x, Rational(1, 2)), n), 2),
    x**2 / x**3,
    Mul(Pow(x, Mul(2, y)), Pow(x, y), Pow(x, y)),
    Mul(Pow(2, Mul(2, y)), Pow(2, y), Pow(2, y), Pow(Pow(2, y), 4)),
    Mul(Pow(Pow(x, y), -1), Pow(x, y), Pow(Pow(x, -1), y)),
    Add(Pow(Pow(x, y), 2), Pow(x, Mul(y, 2))),
    Scale(y, Scale(3, Scale(x, 2))),
    Rotate(Rotate(Rotate(v, x), 2), x),
])
def test_normalising_twice_is_normalising_once(e, ask):
    once = normalise(e, ask)
    assert normalise(once, ask) == once


def test_copies_written_as_one_application_are_combined_with_the_copies_beside_them():
    assert normalise(Mul(Pow(x, Mul(2, y)), Pow(x, y), Pow(x, y)), yes) == Pow(x, Mul(4, y))


def test_a_long_chain_is_joined():
    turned, root = v, x
    for _ in range(300):
        turned = Rotate(turned, 1)
    for _ in range(8):
        root = Pow(root, Rational(1, 2))
    assert normalise(turned) == Rotate(v, 300)
    assert normalise(Pow(root, 2**8)) == Pow(x, 1)


def test_declaring_properties_shows_them():
    base = NumberKind("base")
    assert list(Pow.properties) == [
        ("applied_twice", {Pow(Pow(base, first), second): Pow(base, Mul(first, second))}),
        ("applied_twice_when", IsInteger(second)),
    ]
    assert Rotate.properties.applied_twice_when is None and Mul.properties.applied_twice is None


def test_the_declaration_is_copied():
    F = declare_function("AppliedTwiceCopied", NumberKind, NumberKind, returns=NumberKind, domain=true)
    declared = {F(F(x, first), second): F(x, Add(first, second))}
    declare_properties(F, applied_twice=declared)
    declared.clear()
    assert normalise(F(F(x, 1), 2)) == F(x, 3)


def test_a_function_of_one_argument_applied_twice():
    assert normalise(Flip(Flip(q))) == q
    assert normalise(Flip(Flip(Flip(q)))) == Flip(q)
    assert normalise(Not(Not(q))) == q
    assert normalise(Not(Not(Not(Lt(x, y))))) == Not(Lt(x, y))


def test_what_applying_twice_gives_is_normalised_whatever_it_is():
    assert normalise(Halve(Halve(Add(y, 0)))) == Mul(Rational(1, 4), y)
    assert normalise(Halve(Halve(Halve(Halve(4))))) == Rational(1, 4)
    assert normalise(Halve(Halve(Halve(y)))) == Halve(Mul(Rational(1, 4), y))


def test_a_symbol_of_the_declaration_can_be_left_out_of_what_it_gives():
    assert normalise(Clamp(Clamp(y, 3), 2)) == Clamp(y, 0)
    assert normalise(Clamp(Clamp(y, 3), 0)) == Clamp(Clamp(y, 3), 0)
    assert normalise(Clamp(Clamp(Clamp(y, 3), 2), n), lambda condition: condition == Ne(n, 0)) == Clamp(y, 0)


def test_an_argument_that_is_the_same_application_on_both_sides():
    assert normalise(Pow(Pow(x, 2), Pow(x, 2)), yes) == Pow(x, Mul(2, Pow(x, 2)))


def test_a_long_chain_that_is_joined_from_the_outside():
    Stretch = declare_function("AppliedTwiceStretch", NumberKind, NumberKind, returns=NumberKind, domain=true)
    declare_properties(
        Stretch, applied_twice={Stretch(Stretch(x, first), second): Stretch(x, Mul(first, second))},
        applied_twice_when=IsInteger(second),
    )
    root = y
    for _ in range(300):
        root = Stretch(root, Rational(1, 2))
    assert normalise(root) == root
    assert normalise(Stretch(root, 2**300)) == Stretch(y, 1)


def test_a_declaration_that_is_not_a_function_applied_twice_is_refused():
    F = declare_function("AppliedTwiceF", NumberKind, NumberKind, returns=NumberKind, domain=true)
    once = F(x, Add(first, second))
    for declared, message in [
        (Lambda((x, first, second), once), "must be a dict with one entry, AppliedTwiceF applied twice and what"),
        (Mul, "must be a dict with one entry"),
        ({}, "must be a dict with one entry"),
        ({F(F(x, first), second): once, F(F(x, second), first): once}, "must be a dict with one entry"),
        ({F(F(x, first), second): 3}, "must be a dict with one entry"),
        ({"twice": once}, "must be a dict with one entry"),
        ({F(x, first): once}, "must be declared for AppliedTwiceF applied to AppliedTwiceF once"),
        ({x: once}, "must be declared for AppliedTwiceF applied to AppliedTwiceF once"),
        ({Add(F(x, first), second): once}, "must be declared for AppliedTwiceF applied to AppliedTwiceF once"),
        ({F(F(x, first), F(x, second)): once}, "must be declared for AppliedTwiceF applied to AppliedTwiceF once"),
        ({F(F(F(x, first), second), y): once}, "with a different symbol for every other argument"),
        ({F(F(x, first), 2): F(x, first)}, "with a different symbol for every other argument"),
        ({F(F(x, 2), second): F(x, second)}, "with a different symbol for every other argument"),
        ({F(F(x, first), first): F(x, first)}, "with a different symbol for every other argument"),
        ({F(F(x, first), second): F(x, Add(first, y))}, "but y is not a symbol of AppliedTwiceF"),
        ({F(F(x, first), second): IsInteger(x)}, "gives BoolKind, but AppliedTwiceF returns NumberKind"),
        ({F(F(x, first), second): F(F(x, second), first)}, "must give AppliedTwiceF applied at most once"),
    ]:
        with pytest.raises(TypeError, match=message):
            declare_properties(F, applied_twice=declared)
    assert dict(F.properties) == {}


def test_a_function_of_any_number_of_arguments_is_joined_where_the_number_is_the_declared_one():
    Sum = declare_function("AppliedTwiceSum", Many(NumberKind), returns=NumberKind, domain=true)
    declare_properties(Sum, applied_twice={Sum(Sum(x, first), second): Sum(x, Add(first, second))})
    assert normalise(Sum(Sum(y, 1), 2)) == Sum(y, 3)
    assert normalise(Sum(Sum(y, 1, 1), 2)) == Sum(Sum(y, 1, 1), 2)
    assert normalise(Sum(Sum(y, 1), 2, 3)) == Sum(Sum(y, 1), 2, 3)


def test_a_condition_is_declared_only_with_applied_twice_and_in_its_symbols():
    F = declare_function("AppliedTwiceG", NumberKind, NumberKind, returns=NumberKind, domain=true)
    declared = {F(F(x, first), second): F(x, Add(first, second))}
    for properties, message in [
        ({"applied_twice_when": IsInteger(second)}, "needs applied_twice$"),
        ({"applied_twice": declared, "applied_twice_when": Lambda((x, first, second), IsInteger(second))}, "must be a BoolKind"),
        ({"applied_twice": declared, "applied_twice_when": second}, "must be a BoolKind condition, got second"),
        ({"applied_twice": declared, "applied_twice_when": True}, "must be a BoolKind condition, got True"),
        ({"applied_twice": declared, "applied_twice_when": IsInteger(y)}, "but y is not a symbol of AppliedTwiceG"),
    ]:
        with pytest.raises(TypeError, match=message):
            declare_properties(F, **properties)
    assert dict(F.properties) == {}
    declare_properties(F, applied_twice=declared, applied_twice_when=true)
    assert normalise(F(F(y, 1), 2)) == F(y, 3)


def test_the_declarations_that_were_planned():
    Turn = declare_function("AppliedTwiceTurn", v, NumberKind("angle"), returns=VectorKind, domain=true)
    declare_properties(Turn, applied_twice={Turn(Turn(v, first), second): Turn(v, Add(first, second))})
    assert normalise(Turn(Turn(v, 1), 2)) == Turn(v, 3)
    Power = declare_function("AppliedTwicePower", NumberKind, NumberKind, returns=NumberKind, domain=true)
    declare_properties(
        Power, applied_twice={Power(Power(x, first), second): Power(x, Mul(first, second))},
        applied_twice_when=Ne(second, 0),
    )
    assert normalise(Power(Power(y, 3), 2)) == Power(y, 6)
    assert normalise(Power(Power(y, 3), 0)) == Power(Power(y, 3), 0)
