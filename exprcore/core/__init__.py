"""symbol and symbols make the symbols of a kind.

    >>> from exprcore.core import declare_function, declare_kind, symbol, symbols
    >>> Item = declare_kind("Item")
    >>> item = symbol("item", Item)
    >>> item, item.kind, item.is_symbol, symbols("a b c", Item), symbols("a", Item)
    (item, Item, True, (a, b, c), (a,))
    >>> Item("a")
    Traceback (most recent call last):
        ...
    TypeError: Item takes no literals, got str: 'a'

Symbols give names to the arguments of a declared function.

    >>> f = declare_function("f", item, returns=Item)
    >>> g = declare_function("g", Item, returns=Item)
    >>> f.kind is g.kind, f.names, g.names, f(symbol("a", Item)).item
    (True, ('item',), (), a)

Calling a function macro builds its body with the arguments in place of its parameters.

    >>> from exprcore.core import declare_function_macro
    >>> from exprcore_numbers import Add, Mul, NumberKind, Rational, accept_plain_values
    >>> accept_plain_values(NumberKind)
    >>> x = symbol("x", NumberKind)
    >>> a, b = symbols("a b", NumberKind)
    >>> Mean = declare_function_macro("Mean", a, b, body=Mul(Add(a, b), Rational(1, 2)))
    >>> Mean, Mean(x, 3), Mean(x, 3).head is Mul
    (Mean, Mul(Add(x, 3), Rational(1, 2)), True)
    >>> Mean(x, x < 3)
    Traceback (most recent call last):
        ...
    TypeError: Mean expects NumberKind, got BoolKind: Lt(x, 3)

A kind called with a value makes a literal, and literal_constant makes the leaf of an expression that holds one.

    >>> from exprcore.core import Many, declare_literal, literal_constant
    >>> Count = declare_kind("Count")
    >>> declare_literal(int, kind=Count)
    >>> Total = declare_function("Total", Many(Count), returns=Count)
    >>> three, node, n = Count(3), literal_constant(3, Count), symbol("n", Count)
    >>> three, three.value, three.kind, node, node.head, node.literal, node.args
    (Count(3), 3, Count, 3, Count(3), Count(3), ())
    >>> three == Count(3), node == literal_constant(three), node == three, Total(n, node)
    (True, True, False, Total(n, 3))
    >>> Total(n, three)
    Traceback (most recent call last):
        ...
    TypeError: Total expects Count, got Literal: Count(3); literal_constant(Count(3)) is the expression that holds it
    >>> n.literal
    Traceback (most recent call last):
        ...
    AttributeError: 'Expr' object has no attribute 'literal'

An atom is a symbol or a constant, and a constant is a declared constant or a literal constant.

    >>> [(e.is_atom, e.is_symbol, e.is_constant, e.is_declared_constant, e.is_literal_constant) for e in (n, Total, node)]
    [(True, True, False, False, False), (True, False, True, True, False), (True, False, True, False, True)]
    >>> Total().is_atom, Total(node).is_constant
    (False, False)

A plain value is refused where an expression is expected.

    >>> Total(n, 3)
    Traceback (most recent call last):
        ...
    TypeError: Total expects Count, got int: 3; literal_constant(3, Count) is the expression that holds it

declare_literal adds an exact Python type to an existing kind, once per pair.

    >>> declare_literal(str, kind=Count, input_only=True, convert=int)
    >>> Count("3"), Count.literals
    (Count(3), (<class 'int'>,))
    >>> declare_literal(int, kind=Count)
    Traceback (most recent call last):
        ...
    ValueError: Count: a literal declaration for int already exists

The expected kind selects the conversion, and the stored type selects the printer and sort key.

    >>> Hour = declare_kind("Hour")
    >>> declare_literal(int, kind=Hour, convert=lambda n: n % 24,
    ...                 print_literal=lambda h: f"{h}h", literal_sort_key=lambda h: (h - 6) % 24)
    >>> literal_constant(25)
    Traceback (most recent call last):
        ...
    TypeError: literal_constant: ambiguous kind for 25. Use literal_constant(value, kind)
    >>> literal_constant(25, Count), literal_constant(25, Hour)
    (25, 1h)

literal_declarations returns a tuple of read-only declarations, including the input-only ones.

    >>> from exprcore.core import literal_declarations
    >>> [(d.kind, d.value_type, d.input_only) for d in literal_declarations(Count)]
    [(Count, <class 'int'>, False), (Count, <class 'str'>, True)]
    >>> hour, = literal_declarations(Hour)
    >>> hour.convert(25), hour.print_literal(1), hour.literal_sort_key(6) < hour.literal_sort_key(1)
    (1, '1h', True)

The declarations of one kind can be repeated for another.

    >>> Other = declare_kind("Other")
    >>> for d in literal_declarations(Count):
    ...     declare_literal(d.value_type, kind=Other, convert=d.convert, input_only=d.input_only,
    ...                     print_literal=d.print_literal, literal_sort_key=d.literal_sort_key)
    >>> Other("3"), Other("3") == Count("3")
    (Other(3), False)
"""

from ._compiled import (
    Expr,
    FunctionKind,
    FunctionMacro,
    Kind,
    KindFamily,
    Literal,
    LiteralDeclaration,
    Many,
    Symbol,
    _accept_plain_values,
    _accepts_plain_values,
    _compare_expressions,
    _is_function_declaration,
    _register_argument_type,
    _set_function_attribute,
    _set_operator,
    declare_constant,
    declare_function,
    declare_function_macro,
    declare_kind,
    declare_kind_family,
    declare_literal,
    literal_constant,
    literal_declarations,
    symbol,
    symbols,
)
from ._lambdas import Lambda, is_lambda

__all__ = [
    "Expr",
    "FunctionKind",
    "FunctionMacro",
    "Kind",
    "KindFamily",
    "Lambda",
    "Literal",
    "LiteralDeclaration",
    "Many",
    "Symbol",
    "declare_constant",
    "declare_function",
    "declare_function_macro",
    "declare_kind",
    "declare_kind_family",
    "declare_literal",
    "is_lambda",
    "literal_constant",
    "literal_declarations",
    "symbol",
    "symbols",
]
