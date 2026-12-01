import pytest

from exprcore.assumptions import true
from exprcore.normalising import declare_properties
from exprcore.normalising.normal_form import normalise
from exprcore_numbers import Lambda, Many, NumberKind, declare_function, declare_kind

x, y, z = (NumberKind(name) for name in "xyz")


def test_without_a_step_a_ratio_of_equal_arguments_stays():
    Ratio = declare_function("Ratio", NumberKind, NumberKind, returns=NumberKind, domain=true)

    assert normalise(Ratio(x, x)) == Ratio(x, x)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="no law relates two different heads without a hand-written match")
def test_lattice_absorption():
    Hierarchy = declare_kind("Hierarchy")
    Lower = declare_function("Lower", Many(Hierarchy), returns=Hierarchy, domain=true)
    Upper = declare_function("Upper", Many(Hierarchy), returns=Hierarchy, domain=true)
    p, q = Hierarchy("p"), Hierarchy("q")
    one_copy = Lambda((NumberKind("count"), p), p)
    for head in (Lower, Upper):
        declare_properties(head, is_associative=True, is_commutative=True, repetition=one_copy)

    assert normalise(Lower(p, Upper(p, q))) == p


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="no law relates two different heads without a hand-written match")
def test_de_morgan():
    Grade = declare_kind("Grade")
    Both = declare_function("Both", Many(Grade), returns=Grade, domain=true)
    Either = declare_function("Either", Many(Grade), returns=Grade, domain=true)
    Compl = declare_function("Compl", Grade, returns=Grade, domain=true)
    for head in (Both, Either):
        declare_properties(head, is_associative=True, is_commutative=True)
    p, q = Grade("p"), Grade("q")

    assert normalise(Compl(Both(p, q))) == normalise(Either(Compl(p), Compl(q)))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="no law relates two different heads without a hand-written match")
def test_distribution():
    assert normalise(x * (y + z)) == normalise(x * y + x * z)
