from contextlib import ExitStack
from keyword import iskeyword

from exprcore.core import Expr, _is_function_declaration, _set_function_attribute

__all__ = ["declare_function_attribute", "register", "registration_handler"]

_registration_handlers = {}


def declare_function_attribute(name, getter, *, declared_only):
    """Add a read-only attribute to functions.

    Parameters
    ==========

    name : str
        The name of the attribute. ValueError is raised for a name that is
        not an identifier, is a keyword or starts with an underscore, that
        was already declared, or that every expression has, such as kind.
    getter : callable
        Called as getter(f) each time the attribute of a function f is read,
        whether f was declared before or after the attribute. Its result is
        the value of the attribute.
    declared_only : bool
        True to add the attribute only to declared functions, such as f below.
        False to add it to every expression whose kind is a function kind,
        such as g below or a Lambda.

    >>> from exprcore.core import declare_function, declare_kind, symbol
    >>> Item = declare_kind("Item")
    >>> f = declare_function("f", Item, Item, returns=Item)
    >>> g = symbol("g", f.kind)
    >>> notes = {}
    >>> declare_function_attribute("note", notes.get, declared_only=True)
    >>> declare_function_attribute("arity", lambda e: len(e.kind.inputs), declared_only=False)
    >>> f.note, f.arity, g.arity, hasattr(g, "note")
    (None, 2, 2, False)
    >>> notes[f] = "swaps its arguments"
    >>> f.note
    'swaps its arguments'

    In an application, the name of a parameter hides an attribute of the same name.

    >>> x = symbol("x", Item)
    >>> h = declare_function("h", symbol("arity", Item), returns=f.kind)
    >>> h.arity, h(x).arity
    (1, x)
    """
    if not isinstance(name, str) or not name.isidentifier() or iskeyword(name) or name.startswith("_"):
        raise ValueError(f"an attribute needs a public name such as 'domain', got {name!r}")
    _set_function_attribute(name, getter, declared_only=declared_only)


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

    >>> import exprcore.definedness
    >>> from exprcore.core import declare_function
    >>> from exprcore.essentials.booleans import BoolKind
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


def _is_declared_function(e):
    return isinstance(e, Expr) and _is_function_declaration(e)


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

    >>> from exprcore.core import Many, declare_function
    >>> from exprcore.essentials.booleans import BoolKind, true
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
    if not _is_declared_function(head):
        raise TypeError(f"register expects a declared function, got {head!r}")
    for name in values:
        if name not in _registration_handlers:
            raise TypeError(f"no registration handler for {name!r}")
    with ExitStack() as changes:
        for name, value in values.items():
            _registration_handlers[name](head, value, changes.callback)
        changes.pop_all()
    return head
