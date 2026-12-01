"""combine_arguments applies the properties of a function to arguments that are already normal.

    >>> from exprcore.assumptions import true
    >>> from exprcore.normalising import declare_properties, normalise
    >>> from exprcore_numbers import BoolKind, Lambda, Many, NumberKind, Pow, declare_function, log
    >>> x, y, count, term = NumberKind("x"), NumberKind("y"), NumberKind("count"), NumberKind("term")
    >>> Total = declare_function("Total", Many(NumberKind), returns=NumberKind, domain=true)
    >>> Scale = declare_function("Scale", count, term, returns=NumberKind, domain=true)
    >>> declare_properties(
    ...     Total, is_associative=True, is_commutative=True, identity_element=0,
    ...     repetition=Lambda((count, term), Scale(count, term)),
    ... )
    >>> normalise(Total(x, y, x)), normalise(Total(Scale(2, x), x, Scale(-3, x)))
    (Total(y, Scale(2, x)), 0)
    >>> normalise(Total(log(x), Scale(-1, log(x))))
    Scale(0, log(x))

Copies are combined where the domain of the function that writes them holds.

    >>> Product = declare_function("Product", Many(NumberKind), returns=NumberKind, domain=true)
    >>> declare_properties(
    ...     Product, is_associative=True, is_commutative=True, identity_element=1,
    ...     repetition=Lambda((count, term), Pow(term, count)),
    ... )
    >>> normalise(Product(x, x, Pow(x, -1)))
    Product(Pow(x, -1), Pow(x, 2))
    >>> normalise(Product(x, x, Pow(x, -1)), lambda condition: True)
    x
"""

from __future__ import annotations

from functools import cmp_to_key, reduce
from itertools import groupby
from operator import add
from typing import Callable, NamedTuple

from exprcore.assumptions import _has_a_value, _has_evaluator, _holds, domain_of, evaluate
from exprcore.core import Expr, _compare_expressions

__all__ = ["combine_arguments"]

_sort_key = cmp_to_key(_compare_expressions)


class _Copies(NamedTuple):
    count: object
    base: Expr
    arg: Expr


def combine_arguments(
    head: Expr, args: list[Expr], holds: Callable, normal: Callable,
) -> Expr:
    """Build head(*args), with the arguments combined as head.properties says.

    Args:
        head: A function.
        args: Its arguments, each already normal. Where head.properties.is_associative,
            none of them has head as its own head.
        holds: Called as holds(condition). An argument is removed, and copies are combined,
            only where the conditions that this needs hold.
        normal: Called as normal(function, arguments) to write combined copies.

    Returns:
        head applied to the arguments that are left. If one is left, that argument.
        If none is left, head.properties.identity_element unless that is None.

    >>> from exprcore.assumptions import BoolKind
    >>> from exprcore_logic import And
    >>> from exprcore_numbers import Add, Mul, NumberKind, log, sin
    >>> x, y, p = NumberKind("x"), NumberKind("y"), BoolKind("p")
    >>> nothing = lambda condition: False
    >>> combine_arguments(Mul, [y, x, NumberKind(2), NumberKind(1)], nothing, None)
    Mul(2, x, y)
    >>> combine_arguments(Add, [x, NumberKind(1), NumberKind(2)], nothing, None)
    Add(3, x)
    >>> combine_arguments(Add, [x, NumberKind(2), NumberKind(-2)], nothing, None)
    x
    >>> combine_arguments(Mul, [sin(x), NumberKind(0)], nothing, None)
    0
    >>> combine_arguments(Mul, [log(x), NumberKind(0)], nothing, None)
    Mul(0, log(x))
    >>> combine_arguments(Add, [], nothing, None), combine_arguments(sin, [x], nothing, None)
    (0, sin(x))
    >>> combine_arguments(And, [p, p], nothing, None)
    p
    """
    properties = head.properties
    if not properties.is_associative and len(args) != 2:
        return head(*_in_order(head, args))
    args, literals_folded = _literals_folded(head, _in_order(head, args))
    if _absorbed(head, args, holds):
        return properties.absorbing_element
    args = _without_identity(head, args, holds)
    if properties.repetition is not None:
        before_copies = args
        args = _copies_combined_beside_literals(head, args, holds, normal, literals_folded)
        args, copies_folded = _literals_folded(head, _in_order(head, args))
        if literals_folded and not copies_folded:
            args = _in_order(head, _copies_combined(head, args, holds, normal))
        if args != before_copies and _absorbed(head, args, holds):
            return properties.absorbing_element
        args = _without_identity(head, args, holds)
    if not args and properties.identity_element is not None:
        return properties.identity_element
    return args[0] if len(args) == 1 else head(*args)


def _absorbed(head: Expr, args: list[Expr], holds: Callable) -> bool:
    absorbing = head.properties.absorbing_element
    if absorbing is None or absorbing not in args:
        return False
    return all(_has_a_value(arg, holds) for arg in dict.fromkeys(args) if arg != absorbing)


def _without_identity(head: Expr, args: list[Expr], holds: Callable) -> list[Expr]:
    identity = head.properties.identity_element
    if identity is not None and identity in args and _has_a_value(identity, holds):
        return [arg for arg in args if arg != identity]
    return args


def _literals_folded(head: Expr, args: list[Expr]) -> tuple[list[Expr], bool]:
    """The arguments with each run of literals replaced by what evaluate returns for it, and whether none was refused.

    >>> from exprcore_numbers import Mul, NumberKind
    >>> x, large = NumberKind("x"), NumberKind(2**13_000)
    >>> _literals_folded(Mul, [NumberKind(2), NumberKind(3), x])
    ([6, x], True)
    >>> _literals_folded(Mul, [large, large, x]) == ([large, large, x], False)
    True
    """
    if not head.properties.is_associative or not _has_evaluator(head):
        return args, False
    folded, all_folded = [], True
    runs = [args] if head.properties.is_commutative else [list(run) for _, run in groupby(args, key=_is_literal)]
    for run in runs:
        literals = [arg for arg in run if arg.is_literal]
        literal = evaluate(head, literals) if len(literals) > 1 else None
        if literal is not None and literal.is_literal:
            folded += [literal, *(arg for arg in run if not arg.is_literal)]
        else:
            folded += run
            all_folded = all_folded and len(literals) < 2
    return _in_order(head, folded), all_folded


def _is_literal(e: Expr) -> bool:
    return e.is_literal


def _copies_combined_beside_literals(
    head: Expr, args: list[Expr], holds: Callable, normal: Callable, literals_folded: bool,
) -> list[Expr]:
    if not literals_folded:
        return _copies_combined(head, args, holds, normal)
    if head.properties.is_commutative:
        others = [arg for arg in args if not arg.is_literal]
        return [arg for arg in args if arg.is_literal] + _copies_combined(head, others, holds, normal)
    combined = []
    for is_literal, run in groupby(args, key=_is_literal):
        combined += list(run) if is_literal else _copies_combined(head, list(run), holds, normal)
    return combined


def _args_if_headed_by(head: Expr, e: Expr) -> list[Expr]:
    return [e] if e.is_atom or e.head != head else list(e.args)


def _in_order(head: Expr, args: list[Expr]) -> list[Expr]:
    return sorted(args, key=_sort_key) if head.properties.is_commutative else list(args)


def _copies_combined(head: Expr, args: list[Expr], holds: Callable, normal: Callable) -> list[Expr]:
    template = head.properties.repetition
    while True:
        counted = [_Copies(*_count_and_base(arg, template), arg) for arg in args]
        if head.properties.is_commutative:
            counted.sort(key=lambda copies: _sort_key(copies.base))
        combined = []
        for base, same_base in groupby(counted, key=lambda copies: copies.base):
            combined += _combined(template, base, list(same_base), holds, normal)
        if head.properties.is_commutative or len(combined) == len(args):
            return combined
        args = combined


def _count_and_base(arg: Expr, template: Expr) -> tuple[object, Expr]:
    """The count and base of an argument that the template writes with a literal count.

    >>> from exprcore_numbers import Lambda, Mul, NumberKind, Pow
    >>> x, y, count, term = NumberKind("x"), NumberKind("y"), NumberKind("count"), NumberKind("term")
    >>> scaled, power = Lambda((count, term), Mul(count, term)), Lambda((count, term), Pow(term, count))
    >>> _count_and_base(Mul(2, x, y), scaled), _count_and_base(Mul(x, y), scaled)
    ((2, Mul(x, y)), (1, Mul(x, y)))
    >>> _count_and_base(Pow(x, -1), power), _count_and_base(Pow(x, y), power)
    ((-1, x), (1, Pow(x, y)))
    """
    count, base, written = template.args
    if written == base:
        return 1, arg
    one = count.kind(1).value
    if arg.is_atom or arg.head != written.head:
        return one, arg
    function, args = written.head, list(arg.args)
    if function.properties.is_commutative:
        places = [i for i, a in enumerate(args) if a.is_literal and a.kind == count.kind][:1]
    else:
        places = [0 if written.args[0] == count else len(args) - 1]
    for place in places:
        literal, rest = args[place], args[:place] + args[place + 1:]
        if not (literal.is_literal and literal.kind == count.kind):
            continue
        if len(rest) == 1:
            return literal.value, rest[0]
        if len(rest) > 1 and function.properties.is_associative:
            return literal.value, function(*rest)
    return one, arg


def _combined(
    template: Expr, base: Expr, same_base: list[_Copies], holds: Callable, normal: Callable,
) -> list[Expr]:
    if len(same_base) == 1:
        return [same_base[0].arg]
    count_symbol, base_symbol, written = template.args
    if written == base_symbol:
        return [base]
    defined, left_alone = [], []
    for copies in same_base:
        if _defined_at(template, copies.count, base, holds):
            defined.append(copies.count)
        else:
            left_alone.append(copies.arg)
    if len(defined) < 2:
        return [copies.arg for copies in same_base]
    count = reduce(add, defined)
    if not _defined_at(template, count, base, holds):
        return [copies.arg for copies in same_base]
    no_copies = count == count_symbol.kind(0).value
    if no_copies and _has_a_value(_written_as_is(template, count, base), holds):
        return left_alone
    return [_written(template, count, base, normal), *left_alone]


def _defined_at(template: Expr, count: object, base: Expr, holds: Callable) -> bool:
    condition = domain_of(_written_as_is(template, count, base))
    return condition is not None and _holds(condition, holds)


def _written_as_is(template: Expr, count: object, base: Expr) -> Expr:
    count_symbol, base_symbol, written = template.args
    replacements = {count_symbol: count_symbol.kind(count), base_symbol: base}
    return written.head(*(replacements[arg] for arg in written.args))


def _written(template: Expr, count: object, base: Expr, normal: Callable) -> Expr:
    if count == template.args[0].kind(1).value:
        return base
    copy = _written_as_is(template, count, base)
    args = list(copy.args)
    if copy.head.properties.is_associative:
        args = [inner for arg in args for inner in _args_if_headed_by(copy.head, arg)]
    return normal(copy.head, args)
