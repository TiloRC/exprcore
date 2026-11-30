import copy
import pickle

import pytest
from exprcore_numbers import BoolKind, NumberKind, declare_kind
from exprcore_numbers.lean import to_lean
from exprcore_logic import And, Not, Or, false, true

x, p = NumberKind("x"), BoolKind("p")


def test_bool_kind_of_true_is_true():
    assert BoolKind(True) == true


def test_bool_kind_of_false_is_false():
    assert BoolKind(False) == false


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


def test_true_and_false_are_the_literals_of_the_python_bools():
    assert (true.is_constant, true.is_literal, true.value) == (False, True, True)
    assert (false.is_constant, false.is_literal, false.value) == (False, True, False)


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


def test_bool_kind_of_a_str_is_a_symbol():
    assert (p.is_symbol, p.name, p.kind, repr(p)) == (True, "p", BoolKind, "p")


def test_and_takes_a_python_bool_argument_as_its_literal():
    assert And(p, True) == And(p, true)


def test_or_takes_a_structural_equality_argument_as_the_literal_of_its_result():
    assert Or(x == 0, p) == Or(false, p)


def test_not_takes_a_python_bool_argument_as_its_literal():
    assert Not(False) == Not(false)


def test_number_kind_rejects_a_python_bool():
    with pytest.raises(TypeError, match=r"^NumberKind takes a name \(a str\) or a literal of type int or Fraction, got bool: True$"):
        NumberKind(True)


def test_bool_kind_rejects_the_int_1():
    with pytest.raises(TypeError, match=r"^BoolKind takes a name \(a str\) or a literal of type bool, got int: 1$"):
        BoolKind(1)


def test_bool_kind_rejects_the_int_0():
    with pytest.raises(TypeError, match=r"^BoolKind takes a name \(a str\) or a literal of type bool, got int: 0$"):
        BoolKind(0)


def test_bool_kind_rejects_none():
    with pytest.raises(TypeError, match=r"^BoolKind takes a name \(a str\) or a literal of type bool, got NoneType: None$"):
        BoolKind(None)


def test_a_declared_kind_rejects_a_python_bool():
    with pytest.raises(TypeError, match=r"^SetKind takes a name \(a str\), got bool: True; it accepts no literals$"):
        declare_kind("SetKind")(True)


def test_a_kind_with_bool_literals_still_makes_a_literal():
    bit = declare_kind("BitKind", literals=bool)(True)
    assert (bit.is_literal, bit.value, repr(bit)) == (True, True, "True")

