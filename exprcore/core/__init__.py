"""symbol and symbols make the symbols of a kind.

    >>> from exprcore.core import accept_plain_values, declare_function, declare_kind, set_operator, symbol, symbols
    >>> from exprcore_numbers import Add, Mul, NumberKind, Rational
    >>> accept_plain_values(NumberKind)
    >>> x = symbol("x", NumberKind)
    >>> x, x.kind, x.is_symbol, symbols("x y z", NumberKind), symbols("x", NumberKind)
    (x, NumberKind, True, (x, y, z), (x,))
    >>> NumberKind("x")
    Traceback (most recent call last):
        ...
    TypeError: NumberKind takes a literal of type int or Fraction, got str: 'x'

Symbols give names to the arguments of a declared function.

    >>> f = declare_function("f", x, returns=NumberKind)
    >>> g = declare_function("g", NumberKind, returns=NumberKind)
    >>> f.kind is g.kind, f.names, g.names, f(3).x
    (True, ('x',), (), 3)

Calling a function macro builds its body with the arguments in place of its parameters.

    >>> from exprcore.core import declare_function_macro
    >>> a, b = symbols("a b", NumberKind)
    >>> Mean = declare_function_macro("Mean", a, b, body=Mul(Add(a, b), Rational(1, 2)))
    >>> Mean, Mean(x, 3), Mean(x, 3).head is Mul
    (Mean, Mul(Add(x, 3), Rational(1, 2)), True)
    >>> Mean(x, x < 3)
    Traceback (most recent call last):
        ...
    TypeError: Mean expects NumberKind, got BoolKind: Lt(x, 3)

A kind called with a value makes a literal, and literal_constant makes the leaf of an expression that holds one.

    >>> from exprcore.core import Many, accepts_plain_values, declare_literal, literal_constant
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

A plain value is refused where an expression is expected until accept_plain_values is called with the kind.

    >>> Total(n, 3)
    Traceback (most recent call last):
        ...
    TypeError: Total expects Count, got int: 3; literal_constant(3, Count) is the expression that holds it
    >>> accept_plain_values(Count)
    >>> Total(n, 3), Total(n, 3) == Total(n, node), accepts_plain_values(Count)
    (Total(n, 3), True, True)

declare_literal adds an exact Python type to an existing kind, once per pair.

    >>> declare_literal(str, kind=Count, input_only=True, convert=int)
    >>> Total(n, "3"), Count("3"), Count.literals
    (Total(n, 3), Count(3), (<class 'int'>,))
    >>> declare_literal(int, kind=Count)
    Traceback (most recent call last):
        ...
    ValueError: Count: a literal declaration for int already exists

The expected kind selects the conversion, and the stored type selects the printer and sort key.

    >>> Hour = declare_kind("Hour")
    >>> declare_literal(int, kind=Hour, convert=lambda n: n % 24,
    ...                 print_literal=lambda h: f"{h}h", literal_sort_key=lambda h: (h - 6) % 24)
    >>> accept_plain_values(Hour)
    >>> At = declare_function("At", Count, Hour, returns=Count)
    >>> At(25, 25), At(25, 25).args[1].literal
    (At(25, 1h), Hour(1))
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

Copying a representation to another kind supplies no evaluator or algebraic law.

    >>> from exprcore.assumptions import evaluate_literals
    >>> Other = declare_kind("Other")
    >>> for d in literal_declarations(Count):
    ...     declare_literal(d.value_type, kind=Other, convert=d.convert, input_only=d.input_only,
    ...                     print_literal=d.print_literal, literal_sort_key=d.literal_sort_key)
    >>> Sum = declare_function("Sum", Many(Other), returns=Other)
    >>> Other("3"), evaluate_literals(Sum, [Other("3"), Other(4)]) is None
    (Other(3), True)

set_operator reads the kinds of the two operands from the function or the function macro.

    >>> Vector = declare_kind("Vector")
    >>> v, c = symbol("v", Vector), symbol("c", NumberKind)
    >>> Scale = declare_function("Scale", NumberKind, Vector, returns=Vector)
    >>> set_operator(Scale, "*")
    >>> x * v
    Scale(x, v)
    >>> set_operator(declare_function_macro("ScaleOnTheRight", v, c, body=Scale(c, v)), "*")
    >>> v * x, x * x
    (Scale(x, v), Mul(x, x))
"""

from contextlib import ExitStack as _ExitStack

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
    _compare_expressions,
    _is_function_declaration,
    accept_plain_values,
    accepts_plain_values,
    declare_constant,
    declare_function,
    declare_function_macro,
    declare_kind,
    declare_kind_family,
    declare_literal,
    literal_constant,
    literal_declarations,
    set_operator,
    symbol,
    symbols,
)
from ._lambdas import Lambda, is_lambda

__all__ = [
    "Expr", "FunctionKind", "FunctionMacro", "Kind", "KindFamily", "Lambda", "Literal", "LiteralDeclaration",
    "Many", "Symbol", "accept_plain_values", "accepts_plain_values", "declare_constant", "declare_function",
    "declare_function_macro", "declare_kind", "declare_kind_family", "declare_literal", "is_lambda",
    "literal_constant", "literal_declarations", "register", "registration_handler", "set_operator", "symbol", "symbols",
]


_function_attributes = {}


def _set_function_attribute(name, getter, *, declared_only):
    def read(e):
        if declared_only:
            if not _is_function_declaration(e):
                raise AttributeError(name)
        elif e.kind.output is None or (not e.is_atom and name in e.head.names):
            raise AttributeError(name)
        return getter(e)

    _function_attributes[name] = declared_only
    setattr(Expr, name, property(read))


def _expr_dir(e):
    names = object.__dir__(e)
    if not _is_function_declaration(e):
        parameters = () if e.is_atom else e.head.names
        for name, declared_only in _function_attributes.items():
            if name not in parameters and (declared_only or e.kind.output is None):
                names.remove(name)
    return names


Expr.__dir__ = _expr_dir


_registration_handlers = {}


def registration_handler(name):
    """Add a keyword to register.

    Parameters
    ==========

    name : str
        A keyword with no handler yet. A second handler raises ValueError.

    Returns
    =======

    callable
        A decorator for handler(head, value, undo). After each change, call
        undo(action, *args) to have register call action(*args) on failure.
        The decorator returns the handler unchanged. register ignores the
        result of calling the handler.

    >>> from exprcore.assumptions import BoolKind
    >>> labels = {}
    >>> @registration_handler("label")
    ... def label(head, value, undo):
    ...     if head in labels:
    ...         raise ValueError("already labelled")
    ...     labels[head] = value
    ...     undo(labels.pop, head)
    >>> Flip = declare_function("Flip", BoolKind, returns=BoolKind)
    >>> register(Flip, label="flip", domain=1)
    Traceback (most recent call last):
        ...
    TypeError: the domain of Flip must be a BoolKind expression, got 1
    >>> labels
    {}
    """
    if not isinstance(name, str) or not name.isidentifier():
        raise ValueError(f"expected a registration name, got {name!r}")

    def decorate(handler):
        if name in _registration_handlers:
            raise ValueError(f"a handler for {name!r} is already registered")
        if not callable(handler):
            raise TypeError(f"the handler for {name!r} must be callable")
        _registration_handlers[name] = handler
        return handler

    return decorate


def register(head, /, **values):
    """Register details of a function with the handlers imported so far.

    Parameters
    ==========

    head : function
        A declared function.
    values : keyword arguments
        Each name selects a handler. An unknown name raises TypeError.
        Handlers run in keyword order. If one raises, register runs the
        undo actions recorded in this call in reverse order.

    Returns
    =======

    function
        The same head.

    >>> from exprcore.assumptions import BoolKind, true
    >>> from exprcore.normalising import Properties
    >>> Both = declare_function("Both", Many(BoolKind), returns=BoolKind)
    >>> register(Both, domain=true) is Both
    True
    >>> register(Both, properties=Properties(is_associative=True), domain=true)
    Traceback (most recent call last):
        ...
    ValueError: a domain for Both is already registered
    >>> Both.domain, Both.properties
    (true, Properties())
    >>> register(Both, properties=Properties(is_associative=True))
    Both
    >>> Both.properties
    Properties(is_associative=True)
    """
    if not isinstance(head, Expr) or not _is_function_declaration(head):
        raise TypeError(f"register expects a declared function, got {head!r}")
    for name in values:
        if name not in _registration_handlers:
            raise TypeError(f"no registration handler for {name!r}")
    with _ExitStack() as changes:
        for name, value in values.items():
            _registration_handlers[name](head, value, changes.callback)
        changes.pop_all()
    return head
