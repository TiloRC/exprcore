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

from exprcore.assumptions import _has_a_value, _has_evaluator, _holds, domain, domain_of, evaluate, true
from exprcore.core import Expr, Many, _compare_expressions

from ._properties import _properties_of

__all__ = ["combine_arguments"]

_sort_key = cmp_to_key(_compare_expressions)


class _Copies(NamedTuple):
    count: object
    base: Expr
    arg: Expr


def combine_arguments(
    head: Expr, args: list[Expr], holds: Callable, normal: Callable, properties_of: Callable = _properties_of,
) -> Expr:
    """Build head(*args), with the arguments combined as properties_of(head) says.

    Args:
        head: A function.
        args: Its arguments, each already normal. Where properties_of(head).is_associative,
            none of them has head as its own head.
        holds: Called as holds(condition). An argument is removed, and copies are combined,
            only where the conditions that this needs hold.
        normal: Called as normal(function, arguments) to write combined copies.
        properties_of: Called as properties_of(function) for the properties to apply.

    Returns:
        head applied to the arguments that are left. If one is left, that argument.
        If none is left, properties_of(head).identity_element unless that is None.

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
    properties = properties_of(head)
    if not properties.is_associative and len(args) != 2:
        return head(*_in_order(properties, args))
    left = _arguments_left(properties, _Combining(properties, properties_of, holds, normal), head, args)
    if left is not None and len(left) > 1:
        return head(*left)
    if not (_defined_at(head, args, holds) and (left != [] or _can_be_left_with_nothing(head, properties))):
        return head(*_in_order(properties, args))
    if left is None:
        return properties.absorbing_element
    return left[0] if left else _nothing_left(head, properties)


def _arguments_left(properties, copies: _Combining, head: Expr, args: list[Expr]) -> list[Expr] | None:
    """The arguments left after applying the properties, or None if the absorbing element takes them.

    >>> from exprcore_numbers import Mul, NumberKind, sin
    >>> x, nothing = NumberKind("x"), lambda condition: False
    >>> copies = _Combining(Mul.properties, _properties_of, nothing, None)
    >>> _arguments_left(Mul.properties, copies, Mul, [x, NumberKind(1)])
    [x]
    >>> _arguments_left(Mul.properties, copies, Mul, [sin(x), NumberKind(0)]) is None
    True
    """
    holds = copies.holds
    args, literals_folded = _literals_folded(head, properties, _in_order(properties, args))
    if _absorbed(properties, args, holds):
        return None
    args = _without_identity(properties, args, holds)
    if properties.repetition is not None:
        before_copies = args
        args = _copies_combined_beside_literals(copies, args, literals_folded)
        args, copies_folded = _literals_folded(head, properties, _in_order(properties, args))
        if literals_folded and not copies_folded:
            args = _in_order(properties, _copies_combined(copies, args))
        if args != before_copies and _absorbed(properties, args, holds):
            return None
        args = _without_identity(properties, args, holds)
    return args


def _can_be_left_with_nothing(head: Expr, properties) -> bool:
    """
    >>> from exprcore_numbers import Add, Pow
    >>> _can_be_left_with_nothing(Add, _properties_of(Pow)), _can_be_left_with_nothing(Pow, _properties_of(Pow))
    (True, False)
    """
    inputs = head.kind.inputs
    return properties.identity_element is not None or (len(inputs) == 1 and inputs[0].family is Many)


def _nothing_left(head: Expr, properties) -> Expr:
    """
    >>> from exprcore.normalising._properties import Properties
    >>> from exprcore_numbers import Add
    >>> _nothing_left(Add, Add.properties), _nothing_left(Add, Properties({}))
    (0, 0)
    """
    if properties.identity_element is not None:
        return properties.identity_element
    literal = evaluate(head, [])
    return head() if literal is None else literal


def _defined_at(head: Expr, args: list[Expr], holds: Callable) -> bool:
    """Whether the domain of head holds at args.

    >>> from exprcore_numbers import Add, Mul, NumberKind, log
    >>> x = NumberKind("x")
    >>> _defined_at(Add, [x, x], None), _defined_at(log, [x], lambda condition: False)
    (True, False)
    """
    condition = domain(head)
    if condition == true:
        return True
    return condition is not None and _holds(domain_of(head(*args)), holds)


def _evaluated_where_defined(head: Expr, args: list[Expr], holds: Callable) -> Expr | None:
    if not (_has_evaluator(head) and all(arg.is_literal for arg in args) and _defined_at(head, args, holds)):
        return None
    return evaluate(head, args)


class _Combining(NamedTuple):
    properties: object
    properties_of: Callable
    holds: Callable
    normal: Callable


def _absorbed(properties, args: list[Expr], holds: Callable) -> bool:
    absorbing = properties.absorbing_element
    if absorbing is None or absorbing not in args:
        return False
    return all(_has_a_value(arg, holds) for arg in dict.fromkeys(args) if arg != absorbing)


def _without_identity(properties, args: list[Expr], holds: Callable) -> list[Expr]:
    identity = properties.identity_element
    if identity is not None and identity in args and _has_a_value(identity, holds):
        return [arg for arg in args if arg != identity]
    return args


def _literals_folded(head: Expr, properties, args: list[Expr]) -> tuple[list[Expr], bool]:
    """The arguments with each run of literals replaced by what evaluate returns for it, and whether none was refused.

    >>> from exprcore_numbers import Mul, NumberKind
    >>> x, large = NumberKind("x"), NumberKind(2**13_000)
    >>> _literals_folded(Mul, Mul.properties, [NumberKind(2), NumberKind(3), x])
    ([6, x], True)
    >>> _literals_folded(Mul, Mul.properties, [large, large, x]) == ([large, large, x], False)
    True
    """
    if not properties.is_associative or not _has_evaluator(head):
        return args, False
    folded, all_folded = [], True
    runs = [args] if properties.is_commutative else [list(run) for _, run in groupby(args, key=_is_literal)]
    for run in runs:
        literals = [arg for arg in run if arg.is_literal]
        literal = evaluate(head, literals) if len(literals) > 1 else None
        if literal is not None and literal.is_literal:
            folded += [literal, *(arg for arg in run if not arg.is_literal)]
        else:
            folded += run
            all_folded = all_folded and len(literals) < 2
    return _in_order(properties, folded), all_folded


def _is_literal(e: Expr) -> bool:
    return e.is_literal


def _copies_combined_beside_literals(copies: _Combining, args: list[Expr], literals_folded: bool) -> list[Expr]:
    if not literals_folded:
        return _copies_combined(copies, args)
    if copies.properties.is_commutative:
        others = [arg for arg in args if not arg.is_literal]
        return [arg for arg in args if arg.is_literal] + _copies_combined(copies, others)
    combined = []
    for is_literal, run in groupby(args, key=_is_literal):
        combined += list(run) if is_literal else _copies_combined(copies, list(run))
    return combined


def _args_if_headed_by(head: Expr, e: Expr) -> list[Expr]:
    return [e] if e.is_atom or e.head != head else list(e.args)


def _in_order(properties, args: list[Expr]) -> list[Expr]:
    return sorted(args, key=_sort_key) if properties.is_commutative else list(args)


def _copies_combined(copies: _Combining, args: list[Expr]) -> list[Expr]:
    template, commutative = copies.properties.repetition, copies.properties.is_commutative
    while True:
        counted = [_Copies(*_count_and_base(arg, template, copies.properties_of), arg) for arg in args]
        if commutative:
            counted.sort(key=lambda copies: _sort_key(copies.base))
        combined = []
        for base, same_base in groupby(counted, key=lambda copies: copies.base):
            combined += _combined(copies, base, list(same_base))
        if commutative or len(combined) == len(args):
            return combined
        args = combined


def _count_and_base(arg: Expr, template: Expr, properties_of: Callable) -> tuple[object, Expr]:
    """The count and base of an argument that the template writes with a literal count.

    >>> from exprcore_numbers import Lambda, Mul, NumberKind, Pow
    >>> x, y, count, term = NumberKind("x"), NumberKind("y"), NumberKind("count"), NumberKind("term")
    >>> scaled, power = Lambda((count, term), Mul(count, term)), Lambda((count, term), Pow(term, count))
    >>> _count_and_base(Mul(2, x, y), scaled, _properties_of), _count_and_base(Mul(x, y), scaled, _properties_of)
    ((2, Mul(x, y)), (1, Mul(x, y)))
    >>> _count_and_base(Pow(x, -1), power, _properties_of), _count_and_base(Pow(x, y), power, _properties_of)
    ((-1, x), (1, Pow(x, y)))
    """
    count, base, written = template.args
    if written == base:
        return 1, arg
    one = count.kind(1).value
    if arg.is_atom or arg.head != written.head:
        return one, arg
    function, args = written.head, list(arg.args)
    properties = properties_of(function)
    if properties.is_commutative:
        places = [i for i, a in enumerate(args) if a.is_literal and a.kind == count.kind][:1]
    else:
        places = [0 if written.args[0] == count else len(args) - 1]
    for place in places:
        literal, rest = args[place], args[:place] + args[place + 1:]
        if not (literal.is_literal and literal.kind == count.kind):
            continue
        if len(rest) == 1:
            return literal.value, rest[0]
        if len(rest) > 1 and properties.is_associative:
            return literal.value, function(*rest)
    return one, arg


def _combined(copies: _Combining, base: Expr, same_base: list[_Copies]) -> list[Expr]:
    template, holds = copies.properties.repetition, copies.holds
    if len(same_base) == 1:
        return [same_base[0].arg]
    count_symbol, base_symbol, written = template.args
    if written == base_symbol:
        return [base]
    defined, left_alone = [], []
    for copy in same_base:
        if _template_defined_at(template, copy.count, base, holds):
            defined.append(copy.count)
        else:
            left_alone.append(copy.arg)
    if len(defined) < 2:
        return [copy.arg for copy in same_base]
    count = reduce(add, defined)
    if not _template_defined_at(template, count, base, holds):
        return [copy.arg for copy in same_base]
    no_copies = count == count_symbol.kind(0).value
    if no_copies and _has_a_value(_written_as_is(template, count, base), holds):
        return left_alone
    return [_written(copies, count, base), *left_alone]


def _template_defined_at(template: Expr, count: object, base: Expr, holds: Callable) -> bool:
    condition = domain_of(_written_as_is(template, count, base))
    return condition is not None and _holds(condition, holds)


def _written_as_is(template: Expr, count: object, base: Expr) -> Expr:
    count_symbol, base_symbol, written = template.args
    replacements = {count_symbol: count_symbol.kind(count), base_symbol: base}
    return written.head(*(replacements[arg] for arg in written.args))


def _written(copies: _Combining, count: object, base: Expr) -> Expr:
    template = copies.properties.repetition
    if count == template.args[0].kind(1).value:
        return base
    copy = _written_as_is(template, count, base)
    args = list(copy.args)
    if copies.properties_of(copy.head).is_associative:
        args = [inner for arg in args for inner in _args_if_headed_by(copy.head, arg)]
    return copies.normal(copy.head, args)
