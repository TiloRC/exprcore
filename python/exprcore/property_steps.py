from __future__ import annotations

from itertools import groupby
from typing import Callable, NamedTuple

from ._core import Expr
from .arranging import flat_and_in_order
from .properties import is_property

__all__ = ["after_the_first_step_that_changes_them", "step", "steps_apply_to"]


class _Step(NamedTuple):
    function: Callable
    commutative_only: bool
    per_argument: bool


_step_of_property: dict[str, _Step] = {}


def step(name: str, commutative_only: bool = False, per_argument: bool = False) -> Callable:
    """Register a function that changes the arguments of a head that has the property name.

    Args:
        name: A property, already declared with declare_property(name).
        commutative_only: If True, the function is used only where
            head.properties.is_commutative.
        per_argument: If True, the function is called as fn(arg, copies) and returns how
            many copies of arg to keep. copies counts the arguments equal to arg that are
            next to each other, which is all of them where head.properties.is_commutative.

    Returns:
        A decorator. Unless per_argument is True, the function it registers is called as
        fn(head, args) and returns the new args. Either way getattr(head.properties, name)
        is passed as one more argument, unless name starts with is_. The function is
        called where steps_apply_to(head, args), with a list of its own that
        flat_and_in_order(head, args) has left, and what it returns is put through
        flat_and_in_order too.

    >>> from exprcore_numbers import Many, NumberKind, declare_function, log
    >>> from exprcore.logic import true
    >>> from exprcore.normalising import normalise
    >>> from exprcore.properties import declare_properties, declare_property
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> declare_property("is_cancelled_by_a_copy")
    >>> @step("is_cancelled_by_a_copy", per_argument=True)
    ... def keep_one_of_an_odd_number(arg, copies):
    ...     return copies % 2
    >>> Toggle = declare_function("Toggle", Many(NumberKind), returns=NumberKind, domain=true)
    >>> declare_properties(
    ...     Toggle, is_associative=True, is_commutative=True, is_cancelled_by_a_copy=True,
    ... )
    >>> normalise(Toggle(x, y, x)), normalise(Toggle(x, y, x, x))
    (y, Toggle(x, y))
    >>> Queue = declare_function("Queue", Many(NumberKind), returns=NumberKind, domain=true)
    >>> declare_properties(Queue, is_associative=True, is_cancelled_by_a_copy=True)
    >>> normalise(Queue(x, x, y)), normalise(Queue(x, y, x))
    (y, Queue(x, y, x))

    A function that needs all the arguments at once, and the value of its property:

    >>> declare_property("inverse_function")
    >>> @step("inverse_function", commutative_only=True)
    ... def cancel(head, args, inverse):
    ...     for arg in args:
    ...         if inverse(arg) in args:
    ...             return [other for other in args if other not in (arg, inverse(arg))]
    ...     return args
    >>> undo = declare_function("undo", NumberKind, returns=NumberKind, domain=true)
    >>> Tally = declare_function("Tally", Many(NumberKind), returns=NumberKind, domain=true)
    >>> declare_properties(Tally, is_associative=True, is_commutative=True, inverse_function=undo)
    >>> normalise(Tally(x, y, undo(x)))
    y

    What a function returns is not used if it leaves out an argument that may have no value.

    >>> normalise(Tally(log(x), y, undo(log(x))))
    Tally(log(x), undo(log(x)), y)
    """
    if not is_property(name):
        raise ValueError(f"{name} is not a property")
    if name in _step_of_property:
        raise ValueError(f"{name} already has a step")

    def register(function: Callable) -> Callable:
        _step_of_property[name] = _Step(function, commutative_only, per_argument)
        return function

    return register


def steps_apply_to(head: Expr, args: list[Expr]) -> bool:
    """Whether args are two arguments, or more than two of a head that is associative.

    >>> from exprcore_numbers import Add, NumberKind, Pow
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> Add.properties.is_associative, [steps_apply_to(Add, args) for args in ([x], [x, y], [x, y, x])]
    (True, [False, True, True])
    >>> Pow.properties.is_associative, [steps_apply_to(Pow, args) for args in ([x], [x, y], [x, y, x])]
    (False, [False, True, False])
    """
    return len(args) == 2 or (head.properties.is_associative and len(args) > 2)


def after_the_first_step_that_changes_them(head: Expr, args: list[Expr], has_a_value: Callable) -> list[Expr]:
    """Call the functions that step registered for the properties of head, in the order declared, until one changes args.

    Args:
        head: A function.
        args: Its arguments, as flat_and_in_order(head, args) leaves them.
        has_a_value: Called as has_a_value(arg). An argument is removed only where this
            returns True.

    Returns:
        What that function returned, as flat_and_in_order leaves it. args where no function
        changes them or steps_apply_to(head, args) is False.

    >>> from exprcore_numbers import BoolKind, Mul, NumberKind, log, sin
    >>> from exprcore.logic import And, true
    >>> from exprcore.rewriting import _has_a_value
    >>> x, y, one, zero = NumberKind("x"), NumberKind("y"), NumberKind(1), NumberKind(0)
    >>> def after(head, args):
    ...     return after_the_first_step_that_changes_them(head, args, lambda e: _has_a_value(e, lambda condition: False))
    >>> after(Mul, [one, one, x, y]), after(Mul, [x, y]), after(Mul, [one])
    ([x, y], [x, y], [1])
    >>> after(Mul, [zero, sin(x)]), after(Mul, [zero, log(x)])
    ([0], [0, log(x)])
    >>> p = BoolKind("p")
    >>> after(And, [p, p, true]), after(And, [p, p])
    ([p, p], [p])
    """
    properties = head.properties
    if not steps_apply_to(head, args):
        return args
    for name, value in properties:
        registered = _step_of_property.get(name)
        if registered is None or (registered.commutative_only and not properties.is_commutative):
            continue
        declared_value = () if name.startswith("is_") else (value,)
        args_after_the_step = _apply_step_keeping_arguments_without_a_value(
            registered, head, args, declared_value, has_a_value,
        )
        if args_after_the_step != args:
            args_after_the_step = flat_and_in_order(head, args_after_the_step)
        if args_after_the_step != args:
            return args_after_the_step
    return args


def _apply_step_keeping_arguments_without_a_value(
    registered: _Step, head: Expr, args: list[Expr], declared_value: tuple, has_a_value: Callable,
) -> list[Expr]:
    if not registered.per_argument:
        new_args = list(registered.function(head, list(args), *declared_value))
        removed = set(args) - set(new_args)
        return new_args if all(map(has_a_value, removed)) else args
    new_args = []
    for arg, equal_args in groupby(args):
        copies = len(list(equal_args))
        copies_to_keep = registered.function(arg, copies, *declared_value)
        if copies_to_keep == 0 and not has_a_value(arg):
            copies_to_keep = copies
        new_args += [arg] * copies_to_keep
    return new_args


@step("identity_element", per_argument=True)
def _no_copies_of_the_identity(arg: Expr, copies: int, identity: Expr) -> int:
    return 0 if arg == identity else copies


@step("is_idempotent", per_argument=True)
def _one_copy_of_each(arg: Expr, copies: int) -> int:
    return min(copies, 1)


@step("absorbing_element")
def _only_the_absorbing_element(head: Expr, args: list[Expr], absorbing: Expr) -> list[Expr]:
    return [absorbing] if absorbing in args else args
