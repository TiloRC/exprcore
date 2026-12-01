import contextvars
import math
import subprocess
import sys
import unittest.mock

import pytest

from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import Lambda, Many, Symbol, declare_kind, set_operator
from exprcore.normalising import (
    bottom_up_every_node,
    combine_arguments,
    declare_properties,
    normalise,
    property_rules,
)
from exprcore.rewriting import Rule, flat, rewrite, rule, unordered
from exprcore_numbers import Add, Mul, Ne, NumberKind, Pow, cos, log, sin

x, y, z, a, b, c, t = (NumberKind(name) for name in "xyzabct")
TIMEOUT = 120
needs_frames_off_the_c_stack = pytest.mark.skipif(
    sys.version_info < (3, 14), reason="before 3.14 a Python call uses the C stack"
)


def run(program):
    return subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, timeout=TIMEOUT, check=False)


def numbers(name, **properties):
    function = declare_function(name, Many(NumberKind), returns=NumberKind, domain=true)
    if properties:
        declare_properties(function, **properties)
    return function


def stops(condition):
    raise StopIteration


@pytest.mark.area("ordering")
def test_literals_that_are_not_ordered_raise_value_error_when_a_commutative_function_sorts_many_arguments():
    K = declare_kind("RegressionIntOrFloat", literals=(int, float))
    k = K("k")
    U = declare_function("RegressionUnordered", Many(K), returns=K, domain=true)
    declare_properties(U, is_commutative=True)
    with pytest.raises(ValueError):
        normalise(U(k, K(1), k, k, K(1.0), k, k, K(0), *[k] * 13))


@pytest.mark.area("ordering")
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="combined copies are put before the copies left alone beside them")
def test_combined_copies_keep_their_place_beside_an_undefined_copy_in_a_function_that_does_not_commute():
    Cat = numbers("RegressionCat", is_associative=True, repetition=Lambda((c, t), Pow(t, c)))
    assert normalise(Cat(Pow(x, -1), x, x)) == Cat(Pow(x, -1), Pow(x, 2))


@pytest.mark.area("ordering")
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="copies on both sides of an undefined copy are combined across it")
def test_copies_separated_by_an_undefined_copy_stay_apart_in_a_function_that_does_not_commute():
    Cat = numbers("RegressionCatApart", is_associative=True, repetition=Lambda((c, t), Pow(t, c)))
    assert normalise(Cat(x, Pow(x, -1), x)) == Cat(x, Pow(x, -1), x)


@pytest.mark.area("copies")
def test_copies_of_a_base_are_combined_when_another_base_has_the_same_hash():
    assert normalise(Mul(Mul(Pow(sin(-1), -1), sin(-2), sin(-1)), sin(-1))) == Mul(
        Pow(sin(-1), -1), Pow(sin(-1), 2), sin(-2)
    )


@pytest.mark.area("copies")
def test_copies_whose_total_count_is_outside_the_domain_of_the_template_stay():
    R = declare_function("RegressionNonzeroCount", c, t, returns=NumberKind, domain=Ne(c, 0))
    G = numbers("RegressionCountedSum", is_associative=True, is_commutative=True, repetition=Lambda((c, t), R(c, t)))
    assert normalise(G(x, R(-1, x))) == G(x, R(-1, x))


@pytest.mark.area("copies")
def test_three_copies_whose_counts_add_to_zero_leave_nothing_in_a_function_that_does_not_commute():
    Thing = declare_kind("RegressionThing", literals=int)
    u, base = Thing("u"), Thing("base")
    Scale = declare_function("RegressionScale", NumberKind, Thing, returns=Thing, domain=true)
    F = declare_function("RegressionThings", Many(Thing), returns=Thing, domain=true)
    declare_properties(F, is_associative=True, repetition=Lambda((c, base), Scale(c, base)))
    assert normalise(F(Scale(0, u), Scale(0, u), Scale(0, u))) == F()


@pytest.mark.area("copies")
def test_a_template_that_writes_copies_with_a_function_of_any_number_of_arguments_wraps_an_argument_with_that_head():
    Q = numbers("RegressionQ")
    M = numbers("RegressionM", is_associative=True, repetition=Lambda((c, t), Q(t, c)))
    assert normalise(M(Q(x), Q(x))) == Q(Q(x), 2)


@pytest.mark.area("copies")
def test_a_sum_built_from_a_clean_sum_compares_literals_of_different_types_that_are_equal():
    K = declare_kind("RegressionIntOrBool", literals=(int, bool))
    k, count = K("k"), K("count")
    F = declare_function("RegressionMixedSum", Many(K), returns=K, domain=true)
    declare_properties(F, is_associative=True, is_commutative=True, identity_element=K(0), repetition=Lambda((count, k), k))
    with pytest.raises(ValueError):
        normalise(F(F(k, K(False)), K(0)))


@pytest.mark.area("copies")
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="an identity made by combining copies is removed without combining the neighbours it separated")
def test_an_identity_made_by_combining_copies_lets_its_neighbours_combine_in_a_function_that_does_not_commute():
    Cat = numbers("RegressionCatWithIdentity", is_associative=True, identity_element=1, repetition=Lambda((c, t), Pow(t, c)))
    assert normalise(Cat(x, -1, -1, x)) == Pow(x, 2)


@pytest.mark.area("copies")
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="copies combined into a literal equal to another literal are not combined with it")
def test_a_sum_whose_copies_combine_into_a_copy_of_another_term_is_normal_after_one_normalise():
    large = NumberKind(2**13_999)
    once = normalise(Add(large, large, NumberKind(2**14_000)))
    assert normalise(once) == once


@pytest.mark.area("folding")
def test_an_evaluator_that_returns_an_expression_that_is_not_a_literal_leaves_a_run_of_literals_alone():
    T = declare_function("RegressionToSymbol", Many(NumberKind), returns=NumberKind, domain=true, evaluate=lambda *args: a)
    declare_properties(T, is_associative=True)
    assert normalise(T(b, 1, 2)) == T(b, 1, 2)


@pytest.mark.area("folding")
def test_an_associative_function_left_with_one_argument_is_that_argument_and_is_not_evaluated():
    S = declare_function(
        "RegressionOneLeft", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate=lambda *args: cos(args[0]) if len(args) == 1 else None,
    )
    declare_properties(S, is_associative=True, is_commutative=True, repetition=Lambda((c, t), t))
    assert normalise(S(2, 2)) == NumberKind(2)


@pytest.mark.area("folding")
def test_a_literal_beside_copies_written_by_a_template_is_not_combined_with_them_once_literals_fold():
    R = declare_function("RegressionRepeated", a, b, returns=NumberKind, domain=true)
    T = declare_function(
        "RegressionLiteralSum", Many(NumberKind), returns=NumberKind, domain=true,
        evaluate=lambda *args: NumberKind(sum(arg.value for arg in args)),
    )
    declare_properties(T, is_associative=True, repetition=Lambda((c, t), R(t, c)))
    assert normalise(T(2, R(2, 3))) == T(2, R(2, 3))


@pytest.mark.area("folding")
def test_an_evaluator_is_called_for_minus_zero_after_it_was_called_for_zero():
    K = declare_kind("RegressionFloat", literals=float)
    Sign = declare_function("RegressionSign", K, returns=K, domain=true, evaluate=lambda v: K(math.copysign(1.0, v.value)))
    H = declare_function("RegressionPairOfFloats", Many(K), returns=K, domain=true)
    assert normalise(H(Sign(K(0.0)), Sign(K(-0.0)))) == H(K(1.0), K(-1.0))


@pytest.mark.area("guard")
@pytest.mark.xfail(strict=True, raises=RuntimeError, reason="StopIteration from ask becomes RuntimeError inside a generator expression")
def test_stop_iteration_raised_by_ask_in_the_check_that_an_argument_has_a_value_propagates():
    with pytest.raises(StopIteration):
        normalise(Mul(0, log(x)), stops)


@pytest.mark.area("guard")
def test_an_identity_element_that_may_have_no_value_stays():
    F = numbers("RegressionLogIdentity", is_associative=True, is_commutative=True, identity_element=log(x))
    assert normalise(F(y, log(x))) == F(y, log(x))


@pytest.mark.area("guard")
def test_ask_sees_the_context_variables_of_its_caller_in_a_deep_expression():
    allowed = contextvars.ContextVar("regression_allowed", default=False)
    e, expected = Mul(0, log(y)), NumberKind(0)
    for _ in range(400):
        e, expected = sin(e), sin(expected)
    allowed.set(True)
    assert normalise(e, lambda condition: allowed.get()) == normalise(expected)


@pytest.mark.area("literals")
def test_an_object_that_equals_everything_equals_an_expression():
    assert x == unittest.mock.ANY


@pytest.mark.area("literals")
def test_a_symbol_name_may_be_a_subclass_of_str():
    class Name(str):
        pass

    assert normalise(Add(NumberKind(Name("a")), b)) == Add(a, b)


@pytest.mark.area("literals")
def test_a_literal_whose_hash_raises_makes_the_hash_of_its_expression_raise_type_error():
    class Unhashable(int):
        def __hash__(self):
            raise ValueError("no hash")

    K = declare_kind("RegressionUnhashable", literals=Unhashable)
    with pytest.raises(TypeError):
        hash(K(Unhashable(1)))


@pytest.mark.area("literals")
def test_a_str_subclass_cannot_be_a_literal_type():
    class Name(str):
        pass

    with pytest.raises(ValueError):
        declare_kind("RegressionNamed", literals=Name)


@pytest.mark.area("literals")
def test_a_reflected_operator_may_return_a_python_value_that_the_kind_takes_as_a_literal():
    Point = declare_kind("RegressionPoint", literals=int)
    set_operator(Point, "+", lambda left, right: left)
    assert 3 + Point("P") == Point(3)


@pytest.mark.area("literals")
def test_an_associative_function_of_lists_normalises_without_hashing_them():
    K = declare_kind("RegressionListedArguments", literals=list)
    Join = declare_function("RegressionJoinLists", Many(K), returns=K, domain=true)
    declare_properties(Join, is_associative=True)
    assert normalise(Join(K([1]), K("k"))) == Join(K([1]), K("k"))


@pytest.mark.area("raising")
def test_a_literal_whose_comparison_with_the_identity_raises_makes_the_flattened_sum_raise():
    class Touchy(int):
        def __eq__(self, other):
            if int(self) == 13 or int(other) == 13:
                raise ValueError("compared 13")
            return int(self) == int(other)

        __hash__ = int.__hash__

    K = declare_kind("RegressionTouchy", literals=Touchy, convert={int: Touchy})
    k = K("k")
    G = declare_function("RegressionTouchySum", Many(K), returns=K, domain=true)
    declare_properties(G, is_associative=True, is_commutative=True, identity_element=K(0))
    with pytest.raises(ValueError):
        normalise(G(G(K(13), k), K(0)))


@pytest.mark.area("deep")
@needs_frames_off_the_c_stack
def test_a_deep_expression_normalises_when_the_recursion_limit_allows_it():
    program = (
        "import sys\n"
        "sys.setrecursionlimit(10**6)\n"
        "from exprcore.normalising import normalise\n"
        "from exprcore_numbers import Add, NumberKind, sin\n"
        "e = NumberKind('x')\n"
        "for _ in range(20_000):\n"
        "    e = Add(sin(e), 1)\n"
        "print(normalise(e) == e)\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "False\n"), result.stderr


@pytest.mark.area("deep")
def test_a_deep_expression_has_a_value_when_the_recursion_limit_allows_it():
    program = (
        "import sys\n"
        "from exprcore.normalising import normalise\n"
        "from exprcore_numbers import Mul, NumberKind, log\n"
        "e = NumberKind('x')\n"
        "for _ in range(20_000):\n"
        "    e = log(e)\n"
        "sys.setrecursionlimit(100_000)\n"
        "print(normalise(Mul(0, e)) == Mul(0, e))\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "True\n"), result.stderr


@pytest.mark.area("deep")
def test_a_deep_expression_in_a_thread_with_a_small_stack_gives_a_result_or_recursion_error():
    program = (
        "import threading\n"
        "from exprcore_numbers import Mul, NumberKind, log\n"
        "from exprcore.normalising import normalise\n"
        "e = NumberKind('x')\n"
        "for _ in range(10_000):\n"
        "    e = log(e)\n"
        "def attempt():\n"
        "    try:\n"
        "        print(normalise(Mul(0, e)) == Mul(0, e))\n"
        "    except RecursionError:\n"
        "        print('RecursionError')\n"
        "threading.stack_size(2048 * 1024)\n"
        "thread = threading.Thread(target=attempt)\n"
        "thread.start()\n"
        "thread.join()\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) in [(0, "True\n"), (0, "RecursionError\n")], result.stderr


@pytest.mark.area("deep")
def test_deeply_nested_domain_conditions_give_a_result_or_recursion_error():
    program = (
        "from exprcore_numbers import Eq, Mul, Ne, NumberKind, declare_function\n"
        "from exprcore.normalising import normalise\n"
        "a, x = NumberKind('a'), NumberKind('x')\n"
        "F = declare_function('F3000', a, returns=NumberKind, domain=Ne(a, 0))\n"
        "for i in range(2999, 0, -1):\n"
        "    F = declare_function(f'F{i}', a, returns=NumberKind, domain=Eq(Mul(0, F(a)), 0))\n"
        "try:\n"
        "    print(repr(normalise(Mul(0, F(x)))))\n"
        "except RecursionError:\n"
        "    print('RecursionError')\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) in [(0, "Mul(0, F1(x))\n"), (0, "RecursionError\n")], result.stderr


@pytest.mark.area("deep")
@needs_frames_off_the_c_stack
def test_a_sum_of_two_deep_expressions_is_sorted_when_the_recursion_limit_allows_it():
    program = (
        "import sys\n"
        "sys.setrecursionlimit(10**6)\n"
        "from exprcore.normalising import normalise\n"
        "from exprcore_numbers import Add, NumberKind, sin\n"
        "x, y = NumberKind('x'), NumberKind('y')\n"
        "for _ in range(20_000):\n"
        "    x, y = sin(x), sin(y)\n"
        "print(normalise(Add(y, x)) == Add(x, y))\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "True\n"), result.stderr


@pytest.mark.area("options")
def test_without_properties_given_a_one_element_tuple_leaves_that_property_out():
    assert normalise(Add(x, x, 1, 2), without_properties=[("repetition",)]) == Add(3, x, x)


@pytest.mark.area("options")
def test_an_only_properties_entry_may_be_a_list_naming_a_property_and_a_function():
    assert normalise(Add(x, x, 0), only_properties=[["repetition", Add]]) == Add(x, x, 0)


@pytest.mark.area("options")
def test_an_only_properties_entry_that_is_not_a_name_or_a_sequence_raises_type_error():
    with pytest.raises(TypeError):
        normalise(Add(x, x), only_properties=[3])


@pytest.mark.area("options")
def test_a_product_that_is_not_associative_under_without_properties_is_one_base_when_copies_are_counted():
    assert normalise(Add(Mul(2, x, y), Mul(3, x, y)), without_properties=[("is_associative", Mul)]) == Add(
        Mul(2, x, y), Mul(3, x, y)
    )


@pytest.mark.area("declarations")
def test_the_core_declare_function_takes_no_domain():
    from exprcore.core import declare_function as declare_in_the_core

    with pytest.raises(TypeError):
        declare_in_the_core("RegressionCoreDomain", NumberKind, returns=NumberKind, domain=true)


@pytest.mark.area("declarations")
def test_a_repetition_template_that_writes_with_three_arguments_is_refused():
    F3 = declare_function("RegressionThreeParameters", a, b, c, returns=NumberKind, domain=true)
    M = numbers("RegressionThreeCopies")
    with pytest.raises(TypeError):
        declare_properties(M, is_associative=True, repetition=Lambda((c, t), F3(c, t, NumberKind(0))))


@pytest.mark.area("declarations")
def test_a_repetition_that_is_not_a_lambda_is_refused_with_type_error():
    B = declare_function("RegressionBinaryRepeated", a, b, returns=NumberKind, domain=true)
    with pytest.raises(TypeError):
        declare_properties(B, is_associative=True, repetition=3)


@pytest.mark.area("declarations")
def test_an_identity_element_of_none_is_refused():
    B = declare_function("RegressionNoneIdentity", a, b, returns=NumberKind, domain=true)
    with pytest.raises(TypeError):
        declare_properties(B, identity_element=None)


@pytest.mark.area("declarations")
def test_a_second_declaration_of_properties_with_an_unknown_name_raises_value_error():
    G = numbers("RegressionTwiceUnknown", is_commutative=True)
    with pytest.raises(ValueError):
        declare_properties(G, bogus=1)


@pytest.mark.area("declarations")
def test_a_function_marked_flat_cannot_then_be_declared_associative():
    G = numbers("RegressionFlatFirst")
    flat(G)
    with pytest.raises(ValueError):
        declare_properties(G, is_associative=True)


@pytest.mark.area("declarations")
def test_a_function_of_no_arguments_cannot_be_unordered():
    with pytest.raises(ValueError):
        unordered(declare_function("RegressionNullary", returns=NumberKind, domain=true))


@pytest.mark.area("declarations")
def test_properties_declared_empty_cannot_be_declared_again():
    G = numbers("RegressionDeclaredEmpty")
    declare_properties(G)
    with pytest.raises(ValueError):
        declare_properties(G, is_commutative=True)


@pytest.mark.area("declarations")
def test_the_head_of_a_lambda_cannot_be_declared_commutative():
    with pytest.raises(ValueError):
        declare_properties(Lambda(x, x).head, is_commutative=True)


@pytest.mark.area("declarations")
def test_declare_properties_takes_the_function_as_a_keyword_argument():
    G = numbers("RegressionKeywordFunction")
    declare_properties(F=G, is_commutative=True)
    assert dict(G.properties) == {"is_commutative": True}


@pytest.mark.area("declarations")
def test_declare_kind_takes_its_literal_sort_key_as_the_third_positional_argument():
    K = declare_kind("RegressionPositionalKey", int, lambda value: -value)
    F = declare_function("RegressionReversed", Many(K), returns=K, domain=true)
    declare_properties(F, is_commutative=True)
    assert normalise(F(K(1), K(2))) == F(K(2), K(1))


@pytest.mark.area("declarations")
def test_evaluate_takes_its_arguments_as_keywords():
    from exprcore.assumptions import evaluate

    assert evaluate(head=Add, args=[NumberKind(1), NumberKind(2)]) == NumberKind(3)


@pytest.mark.area("declarations")
def test_a_parameter_named_properties_is_reached_as_an_attribute_of_an_application():
    f = declare_function("RegressionPropertiesParameter", NumberKind("properties"), returns=NumberKind, domain=true)
    assert f(y).properties == y


@pytest.mark.area("declarations")
def test_two_symbols_made_by_symbol_of_a_kind_are_different_markers():
    assert Symbol(NumberKind) != Symbol(NumberKind)


@pytest.mark.area("declarations")
def test_properties_equal_themselves():
    assert Mul.properties == Mul.properties


@pytest.mark.area("declarations")
def test_a_parameter_name_that_starts_with_the_replacement_character_is_reached_as_an_attribute():
    name = "�x"
    f = declare_function("RegressionReplacementCharacter", NumberKind(name), returns=NumberKind, domain=true)
    assert getattr(f(y), name) == y


@pytest.mark.area("declarations")
def test_the_properties_of_a_function_can_be_put_in_a_set():
    assert len({Mul.properties, Mul.properties}) == 1


@pytest.mark.area("rules")
def test_property_rules_lists_the_identity_before_the_absorbing_element():
    F = numbers("RegressionRuled", absorbing_element=1, identity_element=0)
    assert [r.name for r in property_rules(F)] == ["regressionruled_identity", "regressionruled_absorbing"]


@pytest.mark.area("rules")
def test_combine_arguments_writes_combined_copies_with_the_normal_function_it_is_given():
    assert combine_arguments(Add, [x, x], lambda condition: False, lambda head, args: z) == z


@pytest.mark.area("rules")
def test_combine_arguments_takes_properties_of_as_a_keyword_argument():
    nothing = lambda condition: False
    assert combine_arguments(Mul, [x, x], nothing, None, properties_of=lambda f: f.properties) == Mul(x, x)


@pytest.mark.area("rules")
def test_combine_arguments_with_a_symbol_as_the_head_raises_type_error():
    with pytest.raises(TypeError):
        combine_arguments(x, [x], lambda condition: False, None)


@pytest.mark.area("rules")
def test_bottom_up_every_node_takes_flat_as_a_keyword_argument():
    walk = bottom_up_every_node(lambda head, args: head(*args), flat=lambda head: head == Add)
    assert walk(Add(Add(x, y), x)) == Add(x, y, x)


@pytest.mark.area("rules")
def test_bottom_up_every_node_returns_what_at_node_returns_even_if_it_is_not_an_expression():
    assert bottom_up_every_node(lambda head, args: 5)(sin(sin(x))) == 5


@pytest.mark.area("rules")
def test_a_rule_whose_name_is_not_a_str_is_refused():
    with pytest.raises(TypeError):
        rule(sin(a), a, name=3)


@pytest.mark.area("rules")
def test_rewriting_something_that_is_not_an_expression_raises_type_error():
    with pytest.raises(TypeError):
        rewrite(3, [rule(sin(a), a)])


@pytest.mark.area("rules")
def test_a_rule_whose_pattern_is_a_bare_symbol_is_refused_with_value_error():
    with pytest.raises(ValueError):
        Rule(x, 1)


@pytest.mark.area("rules")
def test_a_rule_cannot_replace_with_a_python_bool():
    p = BoolKind("p")
    from exprcore_logic import Not

    with pytest.raises(TypeError):
        rule(Not(p), True)


@pytest.mark.area("rules")
def test_a_rule_whose_condition_is_true_applies():
    assert rewrite(sin(x), [rule(sin(a), a, when=true)]) == x


@pytest.mark.area("rules")
def test_a_rule_that_gives_back_its_match_leaves_nested_products_alone():
    assert rewrite(Mul(Mul(x, y), z), [rule(Mul(a), a)]) == Mul(Mul(x, y), z)


@pytest.mark.area("rules")
def test_a_rule_whose_replacement_holds_a_lambda_is_refused():
    with pytest.raises(ValueError):
        rule(sin(a), Lambda(a, cos(a))(a))


@pytest.mark.area("rules")
def test_a_rule_cannot_put_an_application_where_a_symbol_is_expected():
    of_symbol = declare_function("RegressionOfSymbol", Symbol(NumberKind), returns=NumberKind, domain=true)
    with pytest.raises(TypeError):
        rewrite(sin(log(x)), [rule(sin(a), of_symbol(a))])


@pytest.mark.area("rules")
def test_an_application_whose_domain_holds_once_its_argument_is_put_in_can_be_erased():
    p = BoolKind("p")
    f = declare_function("RegressionWhenP", p, returns=NumberKind, domain=p)
    g = declare_function("RegressionSecond", NumberKind, NumberKind, returns=NumberKind, domain=true)
    assert rewrite(g(f(true), y), [rule(g(a, b), b)], ask=lambda condition: False) == y


@pytest.mark.area("rules")
def test_a_partial_match_that_changes_nothing_leaves_nested_arguments_alone():
    e = Mul(Mul(x), y)
    assert rewrite(e, [rule(Mul(a), a, when=Ne(a, 0))], ask=lambda condition: condition == Ne(y, 0) or None) == e


@pytest.mark.area("rules")
def test_a_partial_match_whose_result_flattens_to_the_same_node_changes_nothing():
    e = Mul(log(2), Mul(x))
    assert rewrite(e, [rule(Mul(a), Mul(3))], ask=lambda condition: False) == Mul(log(2), Mul(3))


@pytest.mark.area("rules")
def test_a_rule_whose_replacement_repeats_the_first_binding_changes_nothing_when_the_match_is_the_identity():
    assert rewrite(Add(x, x, y), [rule(Add(a, b), Add(a, a))]) == Add(x, x, y)


@pytest.mark.area("rules")
@pytest.mark.skipif(sys.platform == "win32", reason="no SIGALRM")
def test_a_signal_handler_can_stop_a_rewrite_that_never_ends():
    program = (
        "import signal\n"
        "from exprcore.assumptions import true\n"
        "from exprcore.normalising import declare_properties\n"
        "from exprcore.rewriting import rewrite, rule\n"
        "from exprcore_numbers import Add, Many, Mul, NumberKind, declare_function, sin\n"
        "a = NumberKind('a')\n"
        "F = declare_function('F', Many(NumberKind), returns=NumberKind, domain=true)\n"
        "declare_properties(F, is_associative=True, is_commutative=True)\n"
        "rules = [rule(Add(a), 0), rule(Mul(a), Add(sin(a), F(a, a)))]\n"
        "def stop(*args):\n"
        "    raise KeyboardInterrupt\n"
        "signal.signal(signal.SIGALRM, stop)\n"
        "signal.setitimer(signal.ITIMER_REAL, 0.5)\n"
        "try:\n"
        "    rewrite(Mul(NumberKind('z'), 1), rules, ask=lambda condition: True)\n"
        "except KeyboardInterrupt:\n"
        "    print('stopped')\n"
    )
    result = run(program)
    assert (result.returncode, result.stdout) == (0, "stopped\n"), result.stderr


@pytest.mark.area("rules")
def test_property_rules_of_a_symbol_raises_type_error():
    with pytest.raises(TypeError):
        property_rules(x)
