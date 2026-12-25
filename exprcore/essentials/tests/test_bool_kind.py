import copy
import pickle

import pytest
from exprcore.core import literal_constant
from exprcore.essentials.booleans import false, true
from exprcore_logic import And, Not, Or
from exprcore_numbers import BoolKind, NumberKind, declare_kind, declare_literal, symbol
from exprcore_numbers.lean import to_lean

x, p = symbol("x", NumberKind), symbol("p", BoolKind)
HOLDS = r"; literal_constant\({}\) is the expression that holds it$"


def test_true_and_false_are_the_literal_constants_of_bool_kind():
    assert true == literal_constant(True, BoolKind) and false == literal_constant(False, BoolKind)
    assert hash(true) == hash(literal_constant(True, BoolKind))
    assert (true.literal, false.literal) == (BoolKind(True), BoolKind(False))
    assert (true.head, true.args, true.kind) == (BoolKind(True), (), BoolKind)


def test_bool_kind_of_a_bool_is_a_literal_and_not_true_or_false():
    assert BoolKind(True) != true and BoolKind(False) != false
    assert (BoolKind(True).value, BoolKind(False).value) == (True, False)


def test_bool_kind_of_a_python_comparison_is_the_literal_of_its_result():
    assert BoolKind(1 < 2) == BoolKind(True) and BoolKind(x == 0) == BoolKind(False)  # noqa: PLR0133


def test_a_literal_of_bool_kind_is_not_accepted_as_an_argument():
    with pytest.raises(TypeError, match=r"^Or expects BoolKind, got Literal: BoolKind\(True\)" + HOLDS.format(r"BoolKind\(True\)")):
        Or(p, BoolKind(True))
    assert Or(p, literal_constant(BoolKind(True))) == Or(p, true)


def test_true_and_false_print_as_before():
    assert (repr(true), repr(false)) == ("true", "false")


def test_true_and_false_are_literal_constants_and_not_declared_constants():
    for constant in (true, false):
        checks = (constant.is_constant, constant.is_literal_constant, constant.is_declared_constant, constant.name)
        assert checks == (True, True, False, None)
    assert BoolKind.literals == (bool,)


def test_true_and_false_are_different_and_are_not_python_bools():
    assert true != false and true != True and false != False


def test_true_and_false_print_in_lean_as_before():
    assert (to_lean(true), to_lean(false)) == ("Exprcore.true", "Exprcore.false")
    assert to_lean(And(p, literal_constant(True, BoolKind))) == "Exprcore.And [some p, Exprcore.true]"


def test_true_is_not_pickled_as_before():
    with pytest.raises(TypeError, match="^cannot pickle 'exprcore.Expr' object$"):
        pickle.dumps(true)


def test_true_is_not_copied_as_before():
    with pytest.raises(TypeError, match="^cannot pickle 'exprcore.Expr' object$"):
        copy.copy(true)


def test_a_symbol_of_bool_kind():
    assert (p.is_symbol, p.name, p.kind, repr(p)) == (True, "p", BoolKind, "p")


def test_and_rejects_a_python_bool_argument():
    with pytest.raises(TypeError, match="^And expects BoolKind, got bool: True" + HOLDS.format("True, BoolKind")):
        And(p, True)


def test_or_rejects_a_structural_equality_argument():
    with pytest.raises(TypeError, match="^Or expects BoolKind, got bool: False" + HOLDS.format("False, BoolKind")):
        Or(x == 0, p)


def test_not_rejects_a_python_bool_argument():
    with pytest.raises(TypeError, match="^Not expects BoolKind, got bool: False" + HOLDS.format("False, BoolKind")):
        Not(False)


def test_number_kind_rejects_a_python_bool():
    with pytest.raises(TypeError, match=r"^NumberKind takes a literal of type int or Fraction, got bool: True$"):
        NumberKind(True)


@pytest.mark.parametrize("value, written", [(1, "int: 1"), (0, "int: 0"), (None, "NoneType: None")])
def test_bool_kind_rejects_what_is_not_a_bool(value, written):
    for make in (BoolKind, lambda value: literal_constant(value, BoolKind)):
        with pytest.raises(TypeError, match=rf"^BoolKind takes a literal of type bool, got {written}$"):
            make(value)


def test_a_declared_kind_rejects_a_python_bool():
    with pytest.raises(TypeError, match=r"^SetKind takes no literals, got bool: True$"):
        declare_kind("SetKind")(True)


def test_a_kind_with_bool_literals_prints_them_as_python_does():
    Bit = declare_kind("BitKind")
    declare_literal(bool, kind=Bit)
    assert (Bit(True).value, repr(Bit(True)), repr(literal_constant(True, Bit))) == (True, "BitKind(True)", "True")
