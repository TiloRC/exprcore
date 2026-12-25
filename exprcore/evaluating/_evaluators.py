"""evaluate_literals takes literals and gives a literal or None.

    >>> from fractions import Fraction
    >>> from exprcore.evaluating import evaluate_literals
    >>> from exprcore_numbers import Add, Lt, NumberKind
    >>> half = NumberKind(Fraction(1, 2))
    >>> evaluate_literals(Add, [half, half]), evaluate_literals(Lt, [half, NumberKind(0)])
    (NumberKind(1), BoolKind(False))
"""

from exprcore.core import Literal, Many
from exprcore.essentials.registration import _is_declared_function, declare_function_attribute, registration_handler

__all__ = ["evaluate_literals", "register_literal_evaluator"]

_literal_evaluators = {}


def register_literal_evaluator(head, evaluator):
    """Register the callable that evaluate_literals uses for head.

    Parameters
    ==========

    head : function
        A declared function. A second registration for the same head raises ValueError.
    evaluator : callable
        Called as evaluator(*args) with the literals passed to evaluate_literals.
        Return a literal of head.kind.output or None.

    >>> from exprcore.core import declare_function
    >>> from exprcore.essentials.booleans import BoolKind, true
    >>> from exprcore.evaluating import evaluate_literals, register_literal_evaluator
    >>> Flip = declare_function("Flip", BoolKind, returns=BoolKind)
    >>> evaluate_literals(Flip, [BoolKind(True)]) is None
    True
    >>> register_literal_evaluator(Flip, lambda p: BoolKind(not p.value))
    >>> Flip(true), evaluate_literals(Flip, [BoolKind(True)])
    (Flip(true), BoolKind(False))
    """
    if not _is_declared_function(head):
        raise TypeError(f"register_literal_evaluator expects a declared function, got {head!r}")
    if head in _literal_evaluators:
        raise ValueError(f"an evaluator for {head!r} is already registered")
    if not callable(evaluator):
        raise TypeError(f"the evaluator for {head!r} must be callable, got {evaluator!r}")
    _literal_evaluators[head] = evaluator


declare_function_attribute("literal_evaluator", _literal_evaluators.get, declared_only=True)


def evaluate_literals(head, args):
    """Evaluate head on literal arguments.

    Parameters
    ==========

    head : function
        A declared function.
    args : sequence of literals
        Literals of the kinds that head takes.

    Returns
    =======

    literal or None
        The result of evaluator(*args) for evaluator = head.literal_evaluator,
        or None if no evaluator was registered.

    >>> from exprcore.core import Many, declare_function, declare_kind, declare_literal, literal_constant
    >>> from exprcore.evaluating import evaluate_literals, register_literal_evaluator
    >>> Count = declare_kind("Count")
    >>> declare_literal(int, kind=Count)
    >>> Size = declare_function("Size", Many(Count), returns=Count)
    >>> register_literal_evaluator(Size, lambda *terms: Count(len(terms)))
    >>> evaluate_literals(Size, [Count(5), Count(7)])
    Count(2)
    >>> evaluate_literals(Size, [Count(5), literal_constant(7, Count)])
    Traceback (most recent call last):
        ...
    TypeError: evaluate_literals of Size expects a literal of Count, got 7
    >>> Length = declare_function("Length", Many(Count), returns=Count)
    >>> register_literal_evaluator(Length, lambda *terms: len(terms))
    >>> evaluate_literals(Length, [Count(5), Count(7)])
    Traceback (most recent call last):
        ...
    TypeError: evaluate_literals of Length returned 2, which is not a literal of Count
    """
    if not _is_declared_function(head):
        raise TypeError(f"evaluate_literals expects a declared function, got {head!r}")
    inputs = head.kind.inputs
    has_run = bool(inputs) and inputs[-1].family is Many
    fixed = len(inputs) - has_run
    if len(args) < fixed or len(args) > fixed and not has_run:
        takes = f"at least {fixed}" if has_run else fixed
        raise TypeError(f"evaluate_literals of {head!r} takes {takes} arguments, got {len(args)}")
    for position, arg in enumerate(args):
        kind = inputs[position] if position < fixed else inputs[-1].params[0]
        if not (isinstance(arg, Literal) and arg.kind is kind):
            raise TypeError(f"evaluate_literals of {head!r} expects a literal of {kind!r}, got {arg!r}")
    evaluator = _literal_evaluators.get(head)
    if evaluator is None:
        return None
    result = evaluator(*args)
    if result is not None and not (isinstance(result, Literal) and result.kind is head.kind.output):
        raise TypeError(
            f"evaluate_literals of {head!r} returned {result!r}, which is not a literal of {head.kind.output!r}"
        )
    return result


@registration_handler("literal_evaluator")
def _register_literal_evaluator(head, value, undo):
    register_literal_evaluator(head, value)
    undo(_literal_evaluators.pop, head)
