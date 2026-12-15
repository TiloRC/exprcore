import pytest

from exprcore.assumptions import BoolKind, _has_a_value, declare_function, domain, evaluate, names_awaiting_a_domain, true
from exprcore.core import (
    FunctionKind,
    Lambda,
    Many,
    _compare_expressions,
    accept_plain_values,
    base_kind,
    declare_constant,
    declare_function_macro,
    declare_kind,
    declare_kind_family,
    extend_kind,
    extended,
    extended_from,
    literal_constant,
    set_operator,
    symbol,
    symbols,
)
from exprcore_logic import And, Not


class Unknown:
    def __repr__(self):
        return "Unknown()"

    def __eq__(self, other):
        return type(other) is Unknown

    def __hash__(self):
        return 0


class Missing:
    def __repr__(self):
        return "Missing()"

    def __eq__(self, other):
        return type(other) is Missing

    def __hash__(self):
        return 1


def cannot_tell(condition):
    return None


def count_kind(name):
    Count = declare_kind(
        name, literals=(int, str), convert={str: int}, print_literal=lambda value: f"#{value}",
        literal_sort_key=lambda value: -value,
    )
    a, b = symbols("a b", Count)
    terms = symbol("terms", Many(Count))
    Plus = declare_function(
        "Plus", terms, returns=Count, domain=true,
        evaluate=lambda *terms: Count(sum(term.value for term in terms)),
    )
    IsZero = declare_function("IsZero", a, returns=BoolKind, domain=true, evaluate=lambda a: BoolKind(a.value == 0))
    Half = declare_function("Half", a, returns=Count, domain=Not(IsZero(Plus(a, a, a))))
    Twice = declare_function_macro("Twice", a, body=Plus(a, a))
    Ten = declare_constant("Ten", Count)
    set_operator(Plus, "+")
    set_operator(Twice, "neg")
    return Count, {"Plus": Plus, "IsZero": IsZero, "Half": Half, "Twice": Twice, "Ten": Ten, "a": a, "b": b}


def test_the_new_kind_takes_the_literals_of_the_old_and_the_added_ones():
    Count, _ = count_kind("Count1")
    More = extend_kind("More1", Count, Unknown)
    assert More.literals == (int, str, Unknown)
    assert base_kind(More) is Count and base_kind(Count) is None
    assert More("3") == More(3) and repr(literal_constant(3, More)) == "#3"
    assert repr(literal_constant(Unknown(), More)) == "Unknown()"


def test_print_literal_and_literal_sort_key_apply_to_the_added_values():
    Count, _ = count_kind("Count2")
    More = extend_kind("More2", Count, Unknown, print_literal=lambda value: "?", literal_sort_key=lambda value: 0)
    one, two, unknown = (literal_constant(value, More) for value in (1, 2, Unknown()))
    assert repr(unknown) == "?"
    assert _compare_expressions(two, one) == -1
    assert _compare_expressions(one, unknown) == -1 and _compare_expressions(unknown, two) == 1


def test_a_function_a_constant_and_a_macro_are_each_extended_under_the_same_name():
    Count, d = count_kind("Count3")
    More = extend_kind("More3", Count, Unknown)
    Plus, IsZero, Twice, Ten = (extended(d[name], More) for name in ("Plus", "IsZero", "Twice", "Ten"))
    assert (Plus.name, Twice.name, Ten.name) == ("Plus", "Twice", "Ten")
    assert Plus.kind == FunctionKind((Many(More),), More) and Ten.kind is More
    assert IsZero.kind == FunctionKind((More,), BoolKind)
    assert Plus.names == d["Plus"].names == ("terms",)
    x = symbol("x", More)
    assert Twice(x) == Plus(x, x)


def test_a_function_is_extended_once_and_knows_what_it_was_made_from():
    Count, d = count_kind("Count4")
    More = extend_kind("More4", Count, Unknown)
    for name in ("Plus", "IsZero", "Half", "Twice", "Ten"):
        made = extended(d[name], More)
        assert made is not d[name] and made is extended(d[name], More)
        assert extended_from(made) == (d[name], More)
        assert extended_from(d[name]) is None
    assert extended_from(3) is None and extended_from(symbol("x", More)) is None


def test_the_operators_are_carried_over_without_naming_a_function():
    Count, d = count_kind("Count5")
    More = extend_kind("More5", Count, Unknown)
    x, y = symbols("x y", More)
    Plus = extended(d["Plus"], More)
    assert x + y == Plus(x, y) and -x == Plus(x, x)
    with pytest.raises(TypeError):
        x * y


def test_an_operator_between_the_old_kind_and_another_is_left_alone_and_is_not_carried_over():
    Count, _ = count_kind("Count6")
    Vector = declare_kind("Vector6")
    Scale = declare_function("Scale", Count, Vector, returns=Vector, domain=true)
    set_operator(Scale, "*")
    accept_plain_values(Count)
    More = extend_kind("More6", Count, Unknown)
    accept_plain_values(More)
    c, v = symbol("c", More), symbol("v", Vector)
    assert 3 * v == Scale(literal_constant(3, Count), v) and symbol("c", Count) * v == Scale(symbol("c", Count), v)
    assert extended(Scale, More).kind == FunctionKind((More, Vector), Vector)
    with pytest.raises(TypeError):
        c * v


def test_an_operator_set_after_the_kind_was_extended_is_not_carried_over():
    Count, d = count_kind("Count7")
    More = extend_kind("More7", Count, Unknown)
    Times = declare_function("Times", Many(Count), returns=Count, domain=true)
    set_operator(Times, "*")
    x = symbol("x", More)
    with pytest.raises(TypeError):
        x * x
    set_operator(extended(Times, More), "*")
    assert x * x == extended(Times, More)(x, x)


def test_the_domain_is_that_of_the_original_written_over_the_new_kind():
    Count, d = count_kind("Count8")
    More = extend_kind("More8", Count, Unknown)
    a = symbol("a", More)
    Plus, IsZero, Half = (extended(d[name], More) for name in ("Plus", "IsZero", "Half"))
    assert domain(Half) == Not(IsZero(Plus(a, a, a)))
    assert domain(Plus) == true


def test_a_domain_awaited_stays_awaited():
    Count, _ = count_kind("Count9")
    names_awaiting_a_domain.add("Pending9")
    Pending = declare_function("Pending9", Count, returns=Count, domain=None)
    More = extend_kind("More9", Count, Unknown)
    assert domain(extended(Pending, More)) is None
    assert not _has_a_value(extended(Pending, More)(literal_constant(1, More)), cannot_tell)


def test_an_extended_function_evaluates_the_literals_of_the_old_kind_only():
    Count, d = count_kind("Count10")
    More = extend_kind("More10", Count, Unknown)
    Plus, IsZero, Half = (extended(d[name], More) for name in ("Plus", "IsZero", "Half"))
    assert evaluate(Plus, [More(2), More(3)]) == More(5)
    assert evaluate(IsZero, [More(0)]) == BoolKind(True)
    assert evaluate(Plus, [More(2), More(Unknown())]) is None
    assert evaluate(Half, [More(2)]) is None


def test_an_extended_function_has_a_value_only_at_the_values_of_the_old_kind():
    Count, d = count_kind("Count11")
    More = extend_kind("More11", Count, Unknown)
    Plus, Half, Ten = (extended(d[name], More) for name in ("Plus", "Half", "Ten"))
    one, unknown, x = literal_constant(1, More), literal_constant(Unknown(), More), symbol("x", More)
    assert _has_a_value(Plus(one, one), cannot_tell)
    assert _has_a_value(Plus(one, Plus(one, Ten)), cannot_tell)
    assert not _has_a_value(Plus(one, unknown), cannot_tell)
    assert not _has_a_value(Plus(one, Plus(unknown)), cannot_tell)
    assert not _has_a_value(Plus(one, x), cannot_tell)
    assert _has_a_value(Half(one), lambda condition: True)
    assert not _has_a_value(Half(one), cannot_tell)
    assert not _has_a_value(Half(unknown), lambda condition: True)
    assert _has_a_value(unknown, cannot_tell) and _has_a_value(x, cannot_tell)


def test_a_function_declared_over_the_new_kind_is_not_limited_to_the_old_values():
    Count, d = count_kind("Count12")
    More = extend_kind("More12", Count, Unknown)
    Known = declare_function("Known", More, returns=BoolKind, domain=true)
    Other = declare_function("Other", More, returns=More, domain=true)
    Plus = extended(d["Plus"], More)
    unknown, one = literal_constant(Unknown(), More), literal_constant(1, More)
    assert extended_from(Known) is None
    assert _has_a_value(Known(unknown), cannot_tell) and _has_a_value(Other(unknown), cannot_tell)
    assert not _has_a_value(Plus(one, Other(one)), cannot_tell)


def test_function_kinds_and_kind_families_in_a_signature_are_carried_over():
    Count, _ = count_kind("Count13")
    Box = declare_kind_family("Box13", params=1)
    Function = FunctionKind((Count,), Count)
    f, point = symbol("f", Function), symbol("point", Count)
    At = declare_function("At", f, point, returns=Box(Count), domain=true)
    Derivative = declare_function("Derivative", f, returns=Function, domain=true)
    More = extend_kind("More13", Count, Unknown)
    assert extended(At, More).kind == FunctionKind((FunctionKind((More,), More), More), Box(More))
    assert extended(Derivative, More).kind == FunctionKind((FunctionKind((More,), More),), FunctionKind((More,), More))
    x = symbol("x", More)
    assert extended(At, More)(Lambda(x, x), x).kind is Box(More)
    assert extended(f, More) == symbol("f", FunctionKind((More,), More))


def test_an_expression_is_written_over_the_new_kind():
    Count, d = count_kind("Count14")
    a, Plus, Ten = d["a"], d["Plus"], d["Ten"]
    More = extend_kind("More14", Count, Unknown)
    x = symbol("a", More)
    written = extended(Plus(a, literal_constant(3, Count), Ten), More)
    assert written == extended(Plus, More)(x, literal_constant(3, More), extended(Ten, More))
    assert written.kind is More
    assert extended(Lambda(a, Plus(a, a)), More) == Lambda(x, extended(Plus, More)(x, x))
    assert extended(written, More) == written


def test_a_lambda_in_the_body_of_a_macro_is_carried_over():
    Count, d = count_kind("Count15")
    a, Plus = d["a"], d["Plus"]
    ApplySquare = declare_function_macro("ApplySquare", a, body=Lambda(a, Plus(a, a))(a))
    More = extend_kind("More15", Count, Unknown)
    b = symbol("a", More)
    assert extended(ApplySquare, More).body == Lambda(b, extended(Plus, More)(b, b))(b)
    assert extended(ApplySquare, More).body.kind is More


def test_what_does_not_mention_the_old_kind_is_returned_as_it_is():
    Count, d = count_kind("Count16")
    Other = declare_kind("Other16")
    Flag = declare_function("Flag16", Other, returns=BoolKind, domain=true)
    Both = declare_function_macro("Both16", *symbols("p q", BoolKind), body=And(*symbols("p q", BoolKind)))
    More = extend_kind("More16", Count, Unknown)
    for unchanged in (Flag, And, Both, true, symbol("o", Other)):
        assert extended(unchanged, More) is unchanged or extended(unchanged, More) == unchanged
        assert extended_from(extended(unchanged, More)) is None
    assert extended(Flag, More) is Flag and extended(Both, More) is Both


def test_the_old_kind_and_what_is_declared_over_it_stay_as_they_were():
    Count, d = count_kind("Count17")
    before = (d["Plus"].kind, domain(d["Half"]), Count.literals, repr(d["Plus"].properties))
    More = extend_kind("More17", Count, Unknown)
    for name in ("Plus", "IsZero", "Half", "Twice", "Ten"):
        extended(d[name], More)
    a, b = d["a"], d["b"]
    assert (d["Plus"].kind, domain(d["Half"]), Count.literals, repr(d["Plus"].properties)) == before
    assert a + b == d["Plus"](a, b) and (a + b).head is d["Plus"] and -a == d["Plus"](a, a)
    assert evaluate(d["Plus"], [Count(2), Count(3)]) == Count(5)
    with pytest.raises(TypeError, match="Count17 takes"):
        Count(Unknown())


def test_the_old_and_the_new_kind_stay_separate():
    Count, d = count_kind("Count18")
    More = extend_kind("More18", Count, Unknown)
    old, new = symbol("x", Count), symbol("x", More)
    assert old != new
    with pytest.raises(TypeError, match="Plus expects More18, got Count18: x"):
        extended(d["Plus"], More)(old)
    with pytest.raises(TypeError, match="Plus expects Count18, got More18: x"):
        d["Plus"](new)
    with pytest.raises(TypeError):
        old + new


def test_an_extended_kind_is_extended_again():
    Count, d = count_kind("Count19")
    More = extend_kind("More19", Count, Unknown, print_literal=lambda value: "?")
    Most = extend_kind("Most19", More, Missing, print_literal=lambda value: "!")
    assert Most.literals == (int, str, Unknown, Missing)
    assert base_kind(Most) is More and base_kind(More) is Count
    assert repr([literal_constant(value, Most) for value in (3, Unknown(), Missing())]) == "[#3, ?, !]"
    with pytest.raises(TypeError, match="More19 takes"):
        More(Missing())
    Plus = extended(d["Plus"], Most)
    assert Plus is extended(extended(d["Plus"], More), Most)
    assert extended_from(Plus) == (extended(d["Plus"], More), Most)
    assert Plus.kind == FunctionKind((Many(Most),), Most)
    x, y = symbols("x y", Most)
    assert x + y == Plus(x, y) and -x == Plus(x, x)
    assert extended(d["a"], Most) == symbol("a", Most)
    assert domain(extended(d["Half"], Most)) == Not(extended(d["IsZero"], Most)(Plus(*[symbol("a", Most)] * 3)))


def test_a_function_extended_twice_evaluates_and_has_a_value_only_at_the_first_values():
    Count, d = count_kind("Count20")
    More = extend_kind("More20", Count, Unknown)
    Most = extend_kind("Most20", More, Missing)
    Other = declare_function("Other", More, returns=More, domain=true)
    Plus, OtherOverMost = extended(d["Plus"], Most), extended(Other, Most)
    one, unknown, missing = (literal_constant(value, Most) for value in (1, Unknown(), Missing()))
    assert evaluate(Plus, [Most(2), Most(3)]) == Most(5)
    assert evaluate(Plus, [Most(2), Most(Unknown())]) is None and evaluate(Plus, [Most(2), Most(Missing())]) is None
    assert _has_a_value(Plus(one, Plus(one)), cannot_tell)
    assert not _has_a_value(Plus(one, unknown), cannot_tell) and not _has_a_value(Plus(one, missing), cannot_tell)
    assert _has_a_value(OtherOverMost(unknown), cannot_tell) and not _has_a_value(OtherOverMost(missing), cannot_tell)
    assert _has_a_value(OtherOverMost(Plus(one)), cannot_tell)
    assert not _has_a_value(Plus(one, OtherOverMost(one)), cannot_tell)


def test_an_added_literal_type_must_be_new_and_the_kind_must_be_a_kind():
    Count, _ = count_kind("Count21")
    with pytest.raises(ValueError, match="^More21: int is already a literal type of Count21$"):
        extend_kind("More21", Count, (Unknown, int))
    with pytest.raises(TypeError, match="^extend_kind expects a kind to extend, got 'Count21'$"):
        extend_kind("More21", "Count21", Unknown)


def test_extended_expects_a_kind_made_by_extend_kind_and_an_expression():
    Count, d = count_kind("Count22")
    More = extend_kind("More22", Count, Unknown)
    with pytest.raises(TypeError, match="^extended expects a kind made by extend_kind, got Count22$"):
        extended(d["Plus"], Count)
    with pytest.raises(TypeError, match="^extended expects a kind made by extend_kind, got 'More22'$"):
        extended(d["Plus"], "More22")
    with pytest.raises(TypeError, match="^extended expects an expression or a function macro, got 3$"):
        extended(3, More)
