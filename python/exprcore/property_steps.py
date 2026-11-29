from __future__ import annotations

from itertools import groupby
from typing import Callable, NamedTuple

from ._core import Expr
from .properties import is_property

__all__ = ["apply_each_step_once", "step", "steps_apply_to"]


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
        is passed as one more argument, unless name starts with is_.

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
    """Whether args are two arguments, or any number of arguments of a head that is associative.

    >>> from exprcore_numbers import Add, NumberKind, Pow, sin
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> Add.properties.is_associative, steps_apply_to(Add, [x, y, x]), steps_apply_to(Add, [x])
    (True, True, True)
    >>> Pow.properties.is_associative, steps_apply_to(Pow, [x, y]), steps_apply_to(sin, [x])
    (False, True, False)
    """
    return head.properties.is_associative or len(args) == 2


def apply_each_step_once(head: Expr, args: list[Expr], has_a_value: Callable) -> list[Expr]:
    """Call each function that step registered for a property of head, on what the one before it returned.

    Args:
        head: A function.
        args: Its arguments.
        has_a_value: Called as has_a_value(arg). An argument is removed only where this
            returns True.

    Returns:
        The arguments that are left. No function is called once steps_apply_to(head, the
        arguments that are left) is False.

    >>> from exprcore_numbers import Many, Mul, NumberKind, declare_function, log, sin
    >>> from exprcore.logic import true
    >>> from exprcore.properties import declare_properties
    >>> from exprcore.rewriting import _has_a_value
    >>> x, y, one, zero = NumberKind("x"), NumberKind("y"), NumberKind(1), NumberKind(0)
    >>> has_a_value = lambda e: _has_a_value(e, lambda condition: False)
    >>> apply_each_step_once(Mul, [one, x, y, one], has_a_value), apply_each_step_once(Mul, [one], has_a_value)
    ([x, y], [])
    >>> apply_each_step_once(Mul, [zero, sin(x)], has_a_value), apply_each_step_once(Mul, [zero, log(x)], has_a_value)
    ([0], [0, log(x)])
    >>> Either = declare_function("Either", Many(NumberKind), returns=NumberKind, domain=true)
    >>> declare_properties(Either, identity_element=0, is_idempotent=True)
    >>> apply_each_step_once(Either, [x, zero], has_a_value), apply_each_step_once(Either, [x, zero, x], has_a_value)
    ([x], [x, 0, x])
    """
    properties = head.properties
    for name, value in properties:
        if not steps_apply_to(head, args):
            break
        registered = _step_of_property.get(name)
        if registered is None or (registered.commutative_only and not properties.is_commutative):
            continue
        declared_value = () if name.startswith("is_") else (value,)
        args = _apply_step_keeping_arguments_without_a_value(
            registered, head, args, declared_value, has_a_value,
        )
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
