from fractions import Fraction
from pathlib import Path

import pytest

from exprcore import Many, declare_function, declare_kind
from exprcore.logic import true


def write_as_degrees(value):
    return f"Degrees({value!r})"


Angle = declare_kind("Angle", literals=int, literal_repr=write_as_degrees, convert={float: round})
Turn = declare_function("Turn", Many(Angle), returns=Angle, domain=true)


def test_a_kind_prints_its_literals_as_its_literal_repr_writes_them():
    assert repr(Turn(Angle("a"), 90)) == "Turn(a, Degrees(90))"


def test_a_kind_converts_a_value_whose_type_is_in_convert():
    assert Angle(89.6) == Angle(90) and type(Angle(89.6).value) is int


def test_a_value_whose_type_is_neither_a_literal_type_nor_in_convert_is_refused():
    message = r"^Angle takes a name \(a str\) or a literal of type int or a value of type float to convert, got complex: 1j$"
    with pytest.raises(TypeError, match=message):
        Angle(1j)


def test_a_kind_with_int_and_fraction_literals_keeps_a_whole_fraction_unless_it_converts_it():
    Ratio = declare_kind("RatioThatKeepsFractions", literals=(int, Fraction))
    assert repr(Ratio(Fraction(4, 2))) == "Fraction(2, 1)"


def test_literal_repr_must_return_a_str():
    Unprintable = declare_kind("Unprintable", literals=int, literal_repr=lambda value: value)
    with pytest.raises(TypeError, match=r"^Unprintable: literal_repr turned 3 into 3, which is not a str$"):
        repr(Unprintable(3))


def test_literal_repr_must_be_a_function():
    message = r"^Broken: literal_repr must be a function from the value of a literal to a str, got 'Degrees'$"
    with pytest.raises(TypeError, match=message):
        declare_kind("Broken", literals=int, literal_repr="Degrees")


def test_the_compiled_core_does_not_mention_fractions():
    assert "Fraction" not in (Path(__file__).resolve().parent.parent / "src" / "lib.rs").read_text(encoding="utf-8")
