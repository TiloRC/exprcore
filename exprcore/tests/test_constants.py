import pytest
from exprcore.assumptions import true
from exprcore_logic import And
from exprcore_numbers import BoolKind, Lambda, NumberKind, declare_constant, declare_function, pi, sin, symbol
from exprcore.core import literal_constant

x = symbol("x", NumberKind)


def test_a_constant_is_a_leaf_with_a_name_and_a_kind():
    assert pi.kind is NumberKind and pi.name == "pi" and repr(pi) == "pi"
    assert pi.head is None and pi.args == () and pi.params is None
    assert true.kind is BoolKind and true.head == BoolKind(True) and true.name is None


def test_a_constant_is_equal_only_to_itself():
    assert pi == pi and hash(pi) == hash(pi)
    assert pi != declare_constant("pi", NumberKind)
    assert pi != symbol("pi", NumberKind)


def test_a_constant_is_accepted_where_its_kind_is_expected():
    assert repr(sin(pi)) == "sin(pi)"
    assert repr(2 * pi) == "Mul(2, pi)"
    assert repr(And(x < pi, true)) == "And(Lt(x, pi), true)"
    with pytest.raises(TypeError, match=r"^pi is of kind NumberKind, which is not a function kind"):
        pi(x)


def test_a_constant_cannot_be_bound_by_lambda():
    with pytest.raises(TypeError, match=r"^Lambda expects a NumberKind symbol, got NumberKind: pi$"):
        Lambda(pi, x)


def test_the_leaf_checks_tell_the_leaf_forms_apart():
    three = literal_constant(3, NumberKind)
    leaves = (pi, sin, x, three, true)
    assert [e.is_symbol for e in leaves] == [False, False, True, False, False]
    assert [e.is_constant for e in leaves] == [True, True, False, True, True]
    assert [e.is_declared_constant for e in leaves] == [True, True, False, False, False]
    assert [e.is_literal_constant for e in leaves] == [False, False, False, True, True]


def test_a_product_of_constants_is_not_a_constant():
    product = 3 * pi
    checks = (product.is_leaf, product.is_constant, product.is_declared_constant, product.is_literal_constant)
    assert checks == (False, False, False, False)


def test_is_leaf_is_true_for_every_leaf_and_false_for_an_application():
    leaves = (pi, sin, x, literal_constant(3, NumberKind))
    assert all(e.is_leaf and e.args == () for e in leaves)
    assert not any(e.is_leaf for e in (sin(x), x + 1, sin(pi)))


def test_a_call_with_no_arguments_is_not_a_leaf():
    Nothing = declare_function("Nothing", returns=NumberKind, domain=true)
    call = Nothing()
    assert (Nothing.is_leaf, call.is_leaf, call.is_constant, call.args, call.head) == (True, False, False, (), Nothing)


def test_the_head_of_a_symbol_and_of_a_declared_constant_is_none():
    assert x.head is None and pi.head is None and sin.head is None


@pytest.mark.parametrize("name", ["value", "is_literal", "is_atom"])
def test_the_attributes_that_went_are_gone(name):
    for e in (literal_constant(3, NumberKind), x, pi, sin(x)):
        with pytest.raises(AttributeError):
            getattr(e, name)
