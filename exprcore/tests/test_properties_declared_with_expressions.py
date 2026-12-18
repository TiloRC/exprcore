import pytest

from exprcore.assumptions import BoolKind, declare_function, false, true
from exprcore.core import Lambda, Many, declare_kind, declare_literal, symbol, symbols
from exprcore.normalising import declare_properties, property_rules
from exprcore_logic import And
from exprcore_numbers import Add, Mul, NumberKind, Pow, log
from exprcore.core import literal_constant

x, y, count, p = symbol("x", NumberKind), symbol("y", NumberKind), symbol("count", NumberKind), symbol("p", BoolKind)
term, factor = symbols("term factor", NumberKind)

Word = declare_kind("WordDeclaredWithExpressions")
a, word = symbols("a word", Word)
Steps = declare_kind("StepsDeclaredWithExpressions")
declare_literal(int, kind=Steps)
steps = symbol("steps", Steps)
Colours = declare_kind("ColoursDeclaredWithExpressions")
declare_literal(bytes, kind=Colours)


def many(name, kind=Word):
    return declare_function(name, Many(kind), returns=kind, domain=true)


def two(name):
    return declare_function(name, NumberKind, NumberKind, returns=NumberKind, domain=true)


def tallies(name, repetition, **properties):
    Tally = many(f"Tally{name}")
    Times = declare_function(f"Times{name}", count, word, returns=Word, domain=true)
    Repeat = declare_function(f"Repeat{name}", word, count, returns=Word, domain=true)
    declare_properties(Tally, is_associative=True, repetition=repetition(Times, Repeat), **properties)
    return Tally, Times, Repeat


@pytest.mark.parametrize("commutative", [False, True])
@pytest.mark.parametrize("expression, template", [
    (lambda Times, Repeat: Times(2, word), lambda Times, Repeat: Lambda((count, word), Times(count, word))),
    (lambda Times, Repeat: Repeat(word, 2), lambda Times, Repeat: Lambda((count, word), Repeat(word, count))),
])
def test_a_repetition_written_with_2_is_declared_as_its_lambda(expression, template, commutative):
    index = len(_declared)
    _declared.append(index)
    written = tallies(f"Written{index}", expression, is_commutative=commutative)
    assert written[0].properties.repetition == template(*written[1:])


_declared = []


def test_the_repetitions_of_add_and_mul_are_the_lambdas_they_were():
    assert Add.properties.repetition == Lambda((count, term), Mul(count, term))
    assert Mul.properties.repetition == Lambda((count, factor), Pow(factor, count))


def test_the_count_has_the_kind_of_the_literal_2():
    Walk = many("WalkWithSteps")
    Stride = declare_function("StrideWithSteps", steps, word, returns=Word, domain=true)
    declare_properties(Walk, is_associative=True, is_commutative=True, repetition=Stride(literal_constant(2, Steps), word))
    assert Walk.properties.repetition == Lambda((symbol("count", Steps), word), Stride(symbol("count", Steps), word))


def test_a_base_named_count_gets_a_count_of_another_name():
    Sum = many("SumOfCounts", NumberKind)
    declare_properties(Sum, is_associative=True, is_commutative=True, repetition=Mul(2, count))
    assert Sum.properties.repetition == Lambda((symbol("copies", NumberKind), count), Mul(symbol("copies", NumberKind), count))


@pytest.mark.parametrize("commutative", [False, True])
def test_an_idempotent_function_declares_the_lambda_that_writes_the_base(commutative):
    Idempotent = many(f"Idempotent{commutative}")
    declare_properties(Idempotent, is_associative=True, is_commutative=commutative, is_idempotent=True)
    assert dict(Idempotent.properties)["repetition"] == Lambda((symbol("count", Word), a), a)
    assert [r.name for r in property_rules(Idempotent)] == [f"idempotent{commutative}_idempotent".lower()]


def test_and_is_idempotent():
    assert [r.name for r in property_rules(And)] == ["and_identity", "and_absorbing", "and_idempotent"]
    assert dict(And.properties) == {
        "is_associative": True, "is_commutative": True, "identity_element": true, "absorbing_element": false,
        "repetition": Lambda((symbol("count", BoolKind), symbol("a", BoolKind)), symbol("a", BoolKind)),
    }


def test_is_idempotent_false_declares_nothing():
    Plain = many("PlainNotIdempotent")
    declare_properties(Plain, is_associative=True, is_idempotent=False)
    assert dict(Plain.properties) == {"is_associative": True}


def refused(name, message, **properties):
    Refused = two(name)
    with pytest.raises(TypeError) as error:
        declare_properties(Refused, **properties)
    assert str(error.value) == message
    assert dict(Refused.properties) == {}
    declare_properties(Refused, is_commutative=True)


def test_is_idempotent_and_repetition_together_are_refused():
    refused(
        "RefusedBoth", "RefusedBoth is idempotent, so it has no repetition, got Pow(x, 2)",
        is_idempotent=True, repetition=Pow(x, 2),
    )
    refused(
        "RefusedBothLambda", "RefusedBothLambda is idempotent, so it has no repetition, got Lambda(count, x, x)",
        is_idempotent=True, repetition=Lambda((count, x), x),
    )


def test_is_idempotent_must_be_true_or_false():
    refused("RefusedOne", "is_idempotent must be True or False, got 1", is_idempotent=1)
    refused("RefusedNone", "is_idempotent must be True or False, got None", is_idempotent=None)


def test_is_idempotent_is_refused_on_a_function_that_does_not_take_what_it_returns():
    Apart = declare_function("ApartNotIdempotent", NumberKind, NumberKind, returns=BoolKind, domain=true)
    with pytest.raises(TypeError, match=r"^ApartNotIdempotent expects NumberKind, got BoolKind: a$"):
        declare_properties(Apart, is_idempotent=True)
    assert dict(Apart.properties) == {}


@pytest.mark.parametrize("name, repetition, message", [
    ("Atom", x, "must be a function applied to a symbol and 2, got x"),
    ("Literal", literal_constant(2, NumberKind), "must be a function applied to a symbol and 2, got 2"),
    ("Int", 2, "must be a function applied to a symbol and 2, got 2"),
    ("Function", Pow, "must be a function applied to a symbol and 2, got Pow"),
    ("OneArgument", log(x), "must have 2 arguments, a symbol and 2, got 1: log(x)"),
    ("ThreeArguments", Mul(2, x, y), "must have 2 arguments, a symbol and 2, got 3: Mul(2, x, y)"),
    ("TwoSymbols", Pow(x, y), "must write 2 copies with the literal 2, got Pow(x, y)"),
    ("TwoLiterals", Pow(2, 2), "must write 2 copies with the literal 2, got Pow(2, 2)"),
    ("Three", Pow(x, 3), "must write 2 copies with the literal 2, got Pow(x, 3)"),
    ("One", Mul(1, x), "must write 2 copies with the literal 2, got Mul(1, x)"),
    ("NotASymbol", Pow(Mul(x, y), 2), "must write 2 copies of a symbol, got Pow(Mul(x, y), 2)"),
])
def test_a_repetition_of_the_wrong_form_is_refused(name, repetition, message):
    refused(f"Refused{name}", f"the repetition of Refused{name} {message}", repetition=repetition)


def test_a_repetition_of_a_symbol_of_another_kind_is_refused():
    Scale = declare_function("ScaleOfAnotherKind", NumberKind, BoolKind, returns=BoolKind, domain=true)
    refused(
        "RefusedKind",
        "the repetition of RefusedKind writes copies of BoolKind as BoolKind, but RefusedKind returns NumberKind",
        repetition=Scale(2, p),
    )


def test_a_repetition_that_does_not_return_the_kind_of_the_function_is_refused():
    Compare = declare_function("CompareOfAnotherKind", NumberKind, NumberKind, returns=BoolKind, domain=true)
    refused(
        "RefusedWritten",
        "the repetition of RefusedWritten writes copies of NumberKind as BoolKind, but RefusedWritten returns NumberKind",
        repetition=Compare(x, 2),
    )


def test_a_repetition_whose_literal_has_a_kind_that_cannot_count_is_refused():
    Tint = declare_function("TintOfColours", Colours, NumberKind, returns=NumberKind, domain=true)
    Refused = two("RefusedColours")
    with pytest.raises(TypeError, match=(
        r"^the count of the repetition of RefusedColours has ColoursDeclaredWithExpressions, which cannot "
        r"write 0, 1 and 1 \+ 1 as literals: "
    )):
        declare_properties(Refused, repetition=Tint(literal_constant(b"2", Colours), x))
    assert dict(Refused.properties) == {}
