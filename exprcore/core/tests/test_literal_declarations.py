import threading

import pytest

from exprcore.core import (
    LiteralDeclaration, _compare_expressions, declare_function, declare_kind,
    declare_kind_family, declare_literal, literal_constant, literal_declarations, symbol,
)
from exprcore.essentials.functions import declare_function_macro
from exprcore.essentials.syntax import accept_plain_values, set_operator
from exprcore.rewriting import rule


def test_a_new_representation_is_seen_by_an_existing_function_macro_operator_and_rule():
    Count = declare_kind("Count")
    declare_literal(int, kind=Count)
    accept_plain_values(Count)
    n = symbol("n", Count)
    Plus = declare_function("Plus", Count, Count, returns=Count)
    Twice = declare_function_macro("Twice", n, body=Plus(n, n))
    set_operator(Plus, "+")
    two = literal_constant(2, Count)
    old = n + two
    key = hash(old)
    with pytest.raises(TypeError, match="Plus expects Count, got str"):
        Plus(n, "2")

    declare_literal(str, kind=Count, input_only=True, convert=int)
    assert Count("2") == Count(2)
    assert Plus(n, "2") == n + "2" == old and hash(n + "2") == key
    assert "2" + n == Plus(two, n) and Twice("2") == Plus(two, two)
    assert rule(Plus(n, n), "2").replacement == two
    assert Count.literals == (int,)


def test_the_same_python_value_in_different_positions_is_read_as_the_expected_kind():
    Day, Hour = declare_kind("Unit"), declare_kind("Unit")
    declare_literal(int, kind=Day, print_literal=lambda n: f"day({n})")
    declare_literal(int, kind=Hour, convert=lambda n: n % 24, print_literal=lambda n: f"hour({n})")
    accept_plain_values(Day)
    accept_plain_values(Hour)
    At = declare_function("At", Day, Hour, returns=Day)
    e = At(25, 25)
    assert repr(e) == "At(day(25), hour(1))"
    assert e.args == (literal_constant(25, Day), literal_constant(1, Hour))
    assert Day(1) != Hour(1)
    declare_literal(str, kind=Day, convert=int, input_only=True)
    assert At("25", 25) == e
    with pytest.raises(TypeError, match="At expects Unit, got str"):
        At(25, "25")


def test_an_untyped_value_still_needs_a_kind_and_reports_ambiguity():
    class Step(int):
        pass

    A, B = declare_kind("A"), declare_kind("B")
    declare_literal(Step, kind=A)
    with pytest.raises(TypeError, match="expects a literal, or a value and a kind"):
        literal_constant(Step(1))
    declare_literal(Step, kind=B)
    with pytest.raises(TypeError, match="ambiguous kind for 1"):
        literal_constant(Step(1))
    assert literal_constant(Step(1), A) != literal_constant(Step(1), B)
    with pytest.raises(TypeError, match="A takes a literal of type Step"):
        A(1)


def test_order_and_printing_use_each_stored_type():
    Score = declare_kind("Score")
    declare_literal(int, kind=Score, literal_sort_key=lambda n: -n, print_literal=lambda n: f"points({n})")
    three = literal_constant(3, Score)
    declare_literal(str, kind=Score, literal_sort_key=lambda s: -len(s), print_literal=str.upper)
    declare_literal(float, kind=Score, convert=round, input_only=True)
    four = literal_constant("abcd", Score)
    two = literal_constant(1.7, Score)
    assert (repr(four), repr(three), repr(two)) == ("ABCD", "points(3)", "points(2)")
    assert _compare_expressions(four, three) == _compare_expressions(three, two) == -1
    assert _compare_expressions(three, four) == 1


def test_declarations_are_a_read_only_snapshot_per_kind_even_for_family_instances():
    Box = declare_kind_family("Box")
    A, B = declare_kind("A"), declare_kind("B")
    declare_literal(int, kind=Box(A), print_literal=str, literal_sort_key=abs)
    first = literal_declarations(Box(A))
    declare_literal(float, kind=Box(A), convert=round, input_only=True)
    integer, floating = literal_declarations(Box(A))
    assert first == (integer,) and literal_declarations(Box(B)) == ()
    assert isinstance(integer, LiteralDeclaration)
    assert (integer.kind, integer.value_type, integer.input_only) == (Box(A), int, False)
    assert (integer.convert, integer.print_literal, integer.literal_sort_key) == (None, str, abs)
    assert (floating.value_type, floating.input_only, floating.convert) == (float, True, round)
    with pytest.raises(AttributeError):
        integer.print_literal = repr


def test_the_same_pair_cannot_be_redeclared_even_with_the_same_hooks():
    K = declare_kind("K")
    declare_literal(int, kind=K, convert=abs)
    for kwargs in ({}, {"convert": abs}, {"convert": str, "input_only": True}):
        with pytest.raises(ValueError, match="^K: a literal declaration for int already exists$"):
            declare_literal(int, kind=K, **kwargs)
    assert K(-3).value == 3 and K.literals == (int,)


def test_threads_that_declare_the_same_types_declare_each_once_and_lose_none():
    types = [type(f"T{position}", (int,), {}) for position in range(20)]
    K = declare_kind("K")
    accept_plain_values(K)
    F = declare_function("F", K, returns=K)
    declared, read, start = [], [], threading.Barrier(6)

    def declare(order):
        start.wait(10)
        for value_type in order:
            try:
                declare_literal(value_type, kind=K)
            except ValueError:
                pass
            else:
                declared.append(value_type)
            read.append(type(F(value_type(3)).args[0].literal.value))

    threads = [threading.Thread(target=declare, args=(types[::step],)) for step in (1, -1) * 3]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert set(K.literals) == set(types) and len(K.literals) == len(declared) == 20
    assert all(read.count(value_type) == len(threads) for value_type in types)


def test_invalid_declarations_leave_the_kind_unchanged():
    K = declare_kind("K")
    with pytest.raises(TypeError, match="expected a kind"):
        declare_literal(int, kind="K")
    with pytest.raises(TypeError, match="expected a kind"):
        literal_declarations("K")
    with pytest.raises(TypeError, match="convert must be a function"):
        declare_literal(float, kind=K, convert=3)
    for kwargs in ({}, {"convert": round, "print_literal": repr}, {"convert": round, "literal_sort_key": abs}):
        with pytest.raises(ValueError, match="input_only requires convert"):
            declare_literal(float, kind=K, input_only=True, **kwargs)
    assert literal_declarations(K) == ()


def test_a_converter_must_return_a_storable_value_of_this_kind():
    K = declare_kind("K")
    declare_literal(int, kind=K)
    declare_literal(float, kind=K, input_only=True, convert=round)
    declare_literal(str, kind=K, input_only=True, convert=float)
    with pytest.raises(TypeError, match="convert turned '2.5' into 2.5"):
        K("2.5")
    declare_literal(bytes, kind=K, convert=bool)
    with pytest.raises(TypeError, match="convert turned b'1' into True"):
        K(b"1")


def test_a_value_converted_on_input_is_stored_as_if_the_result_had_been_given():
    Hour = declare_kind("Hour")
    declare_literal(int, kind=Hour, convert=lambda n: n % 24)
    declare_literal(str, kind=Hour, convert=int, input_only=True)
    accept_plain_values(Hour)
    Later = declare_function("Later", Hour, Hour, returns=Hour)
    set_operator(Later, "+")
    h = symbol("h", Hour)
    assert Hour("25") == Hour(25) == Hour(1)
    assert literal_constant("25", Hour) == literal_constant(25, Hour)
    assert h + "25" == h + 25 == h + 1 and "25" + h == 1 + h and Later(h, "25") == Later(h, 1)


def test_the_result_of_a_conversion_on_input_is_refused_if_its_own_conversion_is():
    K = declare_kind("K")
    declare_literal(int, kind=K, convert=float)
    declare_literal(str, kind=K, convert=int, input_only=True)
    with pytest.raises(TypeError, match="^K: convert turned 3 into 3.0, which is not a declared literal of K$"):
        K("3")


def test_a_conversion_to_the_same_type_runs_once():
    calls = []
    K = declare_kind("K")
    declare_literal(int, kind=K, convert=lambda n: calls.append(n) or n + 1)
    declare_literal(str, kind=K, convert=int, input_only=True)
    assert (K(1).value, K("5").value, calls) == (2, 6, [1, 5])


def test_ambiguous_operators_report_the_matching_kinds_without_running_conversions():
    calls = []

    def converted(n):
        calls.append(n)
        return n

    A, B = declare_kind("A"), declare_kind("B")
    accept_plain_values(A)
    accept_plain_values(B)
    declare_literal(int, kind=A, convert=converted)
    Add = declare_function("Add", A, A, returns=A)
    Left = declare_function("Left", B, A, returns=A)
    Right = declare_function("Right", A, B, returns=A)
    for function in (Add, Left, Right):
        set_operator(function, "+")
    a = symbol("a", A)
    assert (a + 1).head is Add and (1 + a).head is Add
    assert calls == [1, 1]

    declare_literal(int, kind=B, convert=converted)
    for operation in (lambda: a + 2, lambda: 2 + a):
        with pytest.raises(TypeError, match=r"ambiguous \+ operand 2: expected one of A, B"):
            operation()
    assert calls == [1, 1]
    assert a + literal_constant(2, B) == Right(a, 2)
    assert literal_constant(2, B) + a == Left(2, a)
    assert a + literal_constant(2, A) == Add(a, 2)
