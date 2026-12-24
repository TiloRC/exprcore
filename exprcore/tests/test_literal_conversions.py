from enum import StrEnum
from fractions import Fraction
from pathlib import Path

import pytest

from exprcore.core import Many, declare_function, declare_kind, declare_literal, literal_constant, symbol


def write_as_degrees(value):
    return f"Degrees({value!r})"


Angle = declare_kind("Angle")
declare_literal(int, kind=Angle, print_literal=write_as_degrees)
declare_literal(float, kind=Angle, convert=round, input_only=True)
Turn = declare_function("Turn", Many(Angle), returns=Angle)


def test_a_kind_prints_its_literal_constants_with_print_literal():
    assert repr(Turn(symbol("a", Angle), literal_constant(90, Angle))) == "Turn(a, Degrees(90))"


def test_a_literal_prints_as_the_call_that_makes_it():
    assert repr(Angle(90)) == "Angle(90)"


def test_a_kind_converts_a_value_whose_type_is_in_convert():
    assert Angle(89.6) == Angle(90) and type(Angle(89.6).value) is int


def test_a_value_whose_type_is_neither_a_literal_type_nor_in_convert_is_refused():
    message = r"^Angle takes a literal of type int or a value of type float to convert, got complex: 1j$"
    with pytest.raises(TypeError, match=message):
        Angle(1j)


def test_a_kind_with_int_and_fraction_literals_keeps_a_whole_fraction_unless_it_converts_it():
    Ratio = declare_kind("RatioThatKeepsFractions")
    declare_literal(int, kind=Ratio)
    declare_literal(Fraction, kind=Ratio)
    assert repr(Ratio(Fraction(4, 2))) == "RatioThatKeepsFractions(Fraction(2, 1))"


def test_print_literal_must_return_a_str():
    Unprintable = declare_kind("Unprintable")
    declare_literal(int, kind=Unprintable, print_literal=lambda value: value)
    with pytest.raises(TypeError, match=r"^Unprintable: print_literal turned 3 into 3, which is not a str$"):
        repr(literal_constant(3, Unprintable))


def test_print_literal_may_return_a_subclass_of_str():
    class Color(StrEnum):
        RED = "red"

    Shade = declare_kind("Shade")
    declare_literal(int, kind=Shade, print_literal=lambda value: Color.RED)
    text = repr(literal_constant(0, Shade))
    assert text == "red" and type(text) is str


def test_print_literal_must_be_a_function():
    message = r"^Broken: print_literal must be a function from the value of a literal to a str, got 'Degrees'$"
    with pytest.raises(TypeError, match=message):
        declare_literal(int, kind=declare_kind("Broken"), print_literal="Degrees")


def test_the_compiled_core_does_not_mention_fractions():
    sources = sorted((Path(__file__).resolve().parent.parent / "core" / "src").rglob("*.rs"))
    assert sources
    assert [path.name for path in sources if "fraction" in path.read_text(encoding="utf-8").lower()] == []
