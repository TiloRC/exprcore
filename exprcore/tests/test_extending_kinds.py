import pytest

from exprcore.assumptions import BoolKind, declare_function, domain, evaluate, extend_kind, names_awaiting_a_domain, true
from exprcore.core import (
    FunctionKind,
    Lambda,
    Many,
    _compare_expressions,
    declare_constant,
    declare_function_macro,
    declare_kind,
    declare_kind_family,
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


def count_kind(name):
    Count = declare_kind(
        name, literals=(int, str), convert={str: int}, print_literal=lambda value: f"#{value}",
        literal_sort_key=lambda value: -value,
    )
    a, b = symbols("a b", Count)
    terms = symbol("terms", Many(Count))
    zero = literal_constant(0, Count)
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
    return Count, {"Plus": Plus, "IsZero": IsZero, "Half": Half, "Twice": Twice, "Ten": Ten, "a": a, "b": b,
                   "zero": zero}


def test_the_new_kind_takes_the_literals_of_the_old_and_the_added_ones():
    Count, _ = count_kind("Count1")
    More, counterparts = extend_kind("More1", Count, Unknown, [])
    assert More.literals == (int, str, Unknown)
    assert counterparts == {}
    assert More("3") == More(3) and repr(literal_constant(3, More)) == "#3"
    assert repr(literal_constant(Unknown(), More)) == "Unknown()"


def test_print_literal_and_literal_sort_key_apply_to_the_added_values():
    Count, _ = count_kind("Count2")
    More, _ = extend_kind("More2", Count, Unknown, [], print_literal=lambda value: "?", literal_sort_key=lambda value: 0)
    one, two, unknown = (literal_constant(value, More) for value in (1, 2, Unknown()))
    assert repr(unknown) == "?"
    assert _compare_expressions(two, one) == -1
    assert _compare_expressions(one, unknown) == -1 and _compare_expressions(unknown, two) == 1


def test_a_function_a_constant_and_a_macro_each_get_a_counterpart_of_the_same_name():
    Count, d = count_kind("Count3")
    More, counterparts = extend_kind("More3", Count, Unknown, d.values())
    assert set(counterparts) == {d["Plus"], d["IsZero"], d["Half"], d["Twice"], d["Ten"]}
    Plus, Twice, Ten = counterparts[d["Plus"]], counterparts[d["Twice"]], counterparts[d["Ten"]]
    assert (Plus.name, Twice.name, Ten.name) == ("Plus", "Twice", "Ten")
    assert Plus.kind == FunctionKind((Many(More),), More) and Ten.kind is More
    assert counterparts[d["IsZero"]].kind == FunctionKind((More,), BoolKind)
    x = symbol("x", More)
    assert Twice(x) == Plus(x, x)
    assert Plus.names == d["Plus"].names == ("terms",)


def test_the_operators_are_carried_over():
    Count, d = count_kind("Count4")
    More, counterparts = extend_kind("More4", Count, Unknown, d.values())
    x, y = symbols("x y", More)
    Plus = counterparts[d["Plus"]]
    assert x + y == Plus(x, y) and -x == Plus(x, x)


def test_an_operator_is_carried_over_only_for_a_declaration_given():
    Count, d = count_kind("Count5")
    More, counterparts = extend_kind("More5", Count, Unknown, [d["Plus"]])
    x = symbol("x", More)
    assert x + x == counterparts[d["Plus"]](x, x)
    with pytest.raises(TypeError):
        -x


def test_an_operator_between_two_kinds_is_carried_over():
    Count, _ = count_kind("Count6")
    Vector = declare_kind("Vector6")
    Scale = declare_function("Scale", Count, Vector, returns=Vector, domain=true)
    set_operator(Scale, "*")
    More, counterparts = extend_kind("More6", Count, Unknown, [Scale])
    c, v = symbol("c", More), symbol("v", Vector)
    assert c * v == counterparts[Scale](c, v)
    assert counterparts[Scale].kind == FunctionKind((More, Vector), Vector)


def test_the_domain_is_carried_over_in_the_language_of_the_new_kind():
    Count, d = count_kind("Count7")
    More, counterparts = extend_kind("More7", Count, Unknown, d.values())
    a = symbol("a", More)
    Plus, IsZero, Half = (counterparts[d[name]] for name in ("Plus", "IsZero", "Half"))
    assert domain(Half) == Not(IsZero(Plus(a, a, a)))
    assert domain(d["Half"]) == Not(d["IsZero"](d["Plus"](d["a"], d["a"], d["a"])))


def test_a_domain_that_is_given_replaces_the_one_carried_over():
    Count, d = count_kind("Count8")
    More, counterparts = extend_kind(
        "More8", Count, Unknown, d.values(), domains={d["Half"]: And(Not(d["IsZero"](d["a"])), true)},
    )
    assert domain(counterparts[d["Half"]]) == And(Not(counterparts[d["IsZero"]](symbol("a", More))), true)


def test_a_domain_awaited_stays_awaited():
    Count, _ = count_kind("Count9")
    names_awaiting_a_domain.add("Pending9")
    Pending = declare_function("Pending9", Count, returns=Count, domain=None)
    _, counterparts = extend_kind("More9", Count, Unknown, [Pending])
    assert domain(counterparts[Pending]) is None


def test_a_counterpart_evaluates_the_literals_of_the_old_kind_only():
    Count, d = count_kind("Count10")
    More, counterparts = extend_kind("More10", Count, Unknown, d.values())
    Plus, IsZero = counterparts[d["Plus"]], counterparts[d["IsZero"]]
    assert evaluate(Plus, [More(2), More(3)]) == More(5)
    assert evaluate(IsZero, [More(0)]) == BoolKind(True)
    assert evaluate(Plus, [More(2), More(Unknown())]) is None
    assert evaluate(counterparts[d["Half"]], [More(2)]) is None


def test_function_kinds_and_kind_families_in_a_signature_are_carried_over():
    Count, _ = count_kind("Count11")
    Box = declare_kind_family("Box11", params=1)
    Function = FunctionKind((Count,), Count)
    f, point = symbol("f", Function), symbol("point", Count)
    At = declare_function("At", f, point, returns=Box(Count), domain=true)
    Derivative = declare_function("Derivative", f, returns=Function, domain=true)
    More, counterparts = extend_kind("More11", Count, Unknown, [At, Derivative])
    assert counterparts[At].kind == FunctionKind((FunctionKind((More,), More), More), Box(More))
    assert counterparts[Derivative].kind == FunctionKind((FunctionKind((More,), More),), FunctionKind((More,), More))
    x = symbol("x", More)
    assert counterparts[At](Lambda(x, x), x).kind is Box(More)


def test_a_lambda_in_the_body_of_a_macro_is_carried_over():
    Count, d = count_kind("Count12")
    a, Plus = d["a"], d["Plus"]
    ApplySquare = declare_function_macro("ApplySquare", a, body=Lambda(a, Plus(a, a))(a))
    More, counterparts = extend_kind("More12", Count, Unknown, [Plus, ApplySquare])
    b = symbol("a", More)
    assert counterparts[ApplySquare].body == Lambda(b, counterparts[Plus](b, b))(b)
    assert counterparts[ApplySquare].body.kind is More


def test_what_does_not_mention_the_kind_is_left_out():
    Count, d = count_kind("Count13")
    Other = declare_kind("Other13")
    Flag = declare_function("Flag13", Other, returns=BoolKind, domain=true)
    _, counterparts = extend_kind("More13", Count, Unknown, [Flag, And, BoolKind, len, 3, d["zero"], d["a"], d["Ten"]])
    assert list(counterparts) == [d["Ten"]]


def test_the_old_and_the_new_kind_stay_separate():
    Count, d = count_kind("Count14")
    More, counterparts = extend_kind("More14", Count, Unknown, d.values())
    old, new = symbol("x", Count), symbol("x", More)
    assert old != new
    with pytest.raises(TypeError, match="Plus expects More14, got Count14: x"):
        counterparts[d["Plus"]](old)
    with pytest.raises(TypeError, match="Plus expects Count14, got More14: x"):
        d["Plus"](new)
    with pytest.raises(TypeError):
        old + new


def test_a_declaration_whose_domain_needs_one_left_out_is_refused():
    Count, d = count_kind("Count15")
    with pytest.raises(ValueError, match="^More15: the domain of Half mentions IsZero, which has no counterpart; add IsZero"):
        extend_kind("More15", Count, Unknown, [d["Half"], d["Plus"]])


def test_a_macro_whose_body_needs_one_left_out_is_refused():
    Count, d = count_kind("Count16")
    with pytest.raises(ValueError, match="^More16: the body of Twice mentions Plus, which has no counterpart"):
        extend_kind("More16", Count, Unknown, [d["Twice"]])


def test_a_domain_for_a_function_not_among_the_declarations_is_refused():
    Count, d = count_kind("Count17")
    with pytest.raises(ValueError, match="^More17: domains has Half, which is not a function among the declarations"):
        extend_kind("More17", Count, Unknown, [d["Plus"]], domains={d["Half"]: true})


def test_a_domain_given_must_be_a_condition_on_the_parameters():
    Count, d = count_kind("Count18")
    with pytest.raises(ValueError, match="the domain of Half mentions b, which is not one of its parameters"):
        extend_kind("More18", Count, Unknown, d.values(), domains={d["Half"]: d["IsZero"](d["b"])})
    with pytest.raises(TypeError, match="the domain of Half must be a BoolKind expression"):
        extend_kind("More19", Count, Unknown, d.values(), domains={d["Half"]: d["a"]})


def test_an_added_literal_type_must_be_new_and_the_kind_must_be_a_kind():
    Count, _ = count_kind("Count20")
    with pytest.raises(ValueError, match="^More20: int is already a literal type of Count20$"):
        extend_kind("More20", Count, (Unknown, int), [])
    with pytest.raises(TypeError, match="^extend_kind expects a kind to extend, got 'Count20'$"):
        extend_kind("More20", "Count20", Unknown, [])


def test_a_domain_given_that_is_not_an_expression_is_refused_before_anything_is_declared():
    Count, d = count_kind("Count21")
    with pytest.raises(TypeError, match="^the domain of Half must be a BoolKind expression, got True$"):
        extend_kind("More21", Count, Unknown, d.values(), domains={d["Half"]: True})
