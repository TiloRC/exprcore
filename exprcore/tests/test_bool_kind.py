import copy
import pickle

import pytest
from exprcore.assumptions import declare_function, false, true
from exprcore_logic import And, Not, Or
from exprcore_numbers import BoolKind, NumberKind, declare_kind, set_operator, symbol
from exprcore_numbers.lean import to_lean

x, p = symbol("x", NumberKind), symbol("p", BoolKind)


def test_bool_kind_of_true_is_the_literal_true():
    assert BoolKind(True) == true and BoolKind(True).value is True


def test_bool_kind_of_false_is_the_literal_false():
    assert BoolKind(False) == false and BoolKind(False).value is False


def test_bool_kind_of_true_equals_true_and_has_its_hash():
    assert BoolKind(True) == true and hash(BoolKind(True)) == hash(true)


def test_bool_kind_of_a_python_comparison_is_true():
    assert BoolKind(1 < 2) == true  # noqa: PLR0133


def test_bool_kind_of_a_structural_equality_is_false():
    assert BoolKind(x == 0) == false


def test_bool_kind_of_a_bool_is_accepted_as_an_argument():
    assert Or(p, BoolKind(True)) == Or(p, true)


def test_true_and_false_print_as_before():
    assert (repr(true), repr(false)) == ("true", "false")


def test_true_and_false_are_literals_and_not_constants():
    assert (true.is_constant, true.is_literal, true.value, true.name) == (False, True, True, None)
    assert (false.is_constant, false.is_literal, false.value, false.name) == (False, True, False, None)
    assert BoolKind.literals == (bool,)


def test_a_kind_chooses_whether_a_plain_value_is_taken_as_an_argument():
    Flag = declare_kind("FlagKind", literals=bool, literals_as_arguments=False)
    Bit = declare_kind("BitOfBoolKindTests", literals=bool)
    takes_flag = declare_function("TakesFlag", Flag, returns=Flag, domain=true)
    takes_bit = declare_function("TakesBit", Bit, returns=Bit, domain=true)
    assert takes_bit(True) == takes_bit(Bit(True)) and repr(takes_flag(Flag(True))) == "TakesFlag(True)"
    with pytest.raises(TypeError, match="^TakesFlag expects FlagKind, got bool: True$"):
        takes_flag(True)
    both = declare_function("BothFlags", Flag, Flag, returns=Flag, domain=true)
    set_operator(both, "*")
    f = symbol("f", Flag)
    assert f * Flag(True) == both(f, Flag(True))
    with pytest.raises(TypeError, match="^BothFlags expects FlagKind, got bool: True$"):
        f * True
    with pytest.raises(TypeError, match="unsupported operand"):
        True * f


def test_true_and_false_are_different_and_are_not_python_bools():
    assert true != false and true != True and false != False


def test_true_and_false_print_in_lean_as_before():
    assert (to_lean(true), to_lean(false)) == ("Exprcore.true", "Exprcore.false")


def test_true_is_not_pickled_as_before():
    with pytest.raises(TypeError, match="^cannot pickle 'exprcore.Expr' object$"):
        pickle.dumps(true)


def test_true_is_not_copied_as_before():
    with pytest.raises(TypeError, match="^cannot pickle 'exprcore.Expr' object$"):
        copy.copy(true)


def test_a_symbol_of_bool_kind():
    assert (p.is_symbol, p.name, p.kind, repr(p)) == (True, "p", BoolKind, "p")


def test_and_rejects_a_python_bool_argument():
    with pytest.raises(TypeError, match="^And expects BoolKind, got bool: True$"):
        And(p, True)


def test_or_rejects_a_structural_equality_argument():
    with pytest.raises(TypeError, match="^Or expects BoolKind, got bool: False$"):
        Or(x == 0, p)


def test_not_rejects_a_python_bool_argument():
    with pytest.raises(TypeError, match="^Not expects BoolKind, got bool: False$"):
        Not(False)


def test_number_kind_rejects_a_python_bool():
    with pytest.raises(TypeError, match=r"^NumberKind takes a literal of type int or Fraction, got bool: True$"):
        NumberKind(True)


def test_bool_kind_rejects_the_int_1():
    with pytest.raises(TypeError, match=r"^BoolKind takes a literal of type bool, got int: 1$"):
        BoolKind(1)


def test_bool_kind_rejects_the_int_0():
    with pytest.raises(TypeError, match=r"^BoolKind takes a literal of type bool, got int: 0$"):
        BoolKind(0)


def test_bool_kind_rejects_none():
    with pytest.raises(TypeError, match=r"^BoolKind takes a literal of type bool, got NoneType: None$"):
        BoolKind(None)


def test_a_declared_kind_rejects_a_python_bool():
    with pytest.raises(TypeError, match=r"^SetKind takes no literals, got bool: True$"):
        declare_kind("SetKind")(True)


def test_a_kind_with_bool_literals_still_makes_a_literal():
    bit = declare_kind("BitKind", literals=bool)(True)
    assert (bit.is_literal, bit.value, repr(bit)) == (True, True, "True")
