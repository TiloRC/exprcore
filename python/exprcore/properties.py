"""
    >>> from exprcore_numbers import Add, Mul, NumberKind, Pow
    >>> from exprcore_numbers.calculus import NumberFunction
    >>> from exprcore.functions import Lambda
    >>> Mul.properties
    Properties(is_associative=True, is_commutative=True, identity_element=1, absorbing_element=0)
    >>> Mul.properties.is_commutative, Mul.properties.identity_element
    (True, 1)
    >>> Pow.properties.is_commutative, Pow.properties.identity_element
    (False, None)
    >>> list(Add.properties)
    [('is_associative', True), ('is_commutative', True), ('identity_element', 0)]
    >>> x = NumberKind("x")
    >>> f, square = NumberFunction("f"), Lambda(x, x * x)
    >>> Pow.properties, list(f.properties), square.properties.is_associative
    (Properties(), [], False)
    >>> Mul.properties.is_comutative
    Traceback (most recent call last):
        ...
    AttributeError: is_comutative is not a property
    >>> Mul.is_commutative
    Traceback (most recent call last):
        ...
    AttributeError: 'Expr' object has no attribute 'is_commutative'
    >>> x.properties
    Traceback (most recent call last):
        ...
    AttributeError: 'Expr' object has no attribute 'properties'
"""

from . import _core
from .rules import _check_declared_function, flat, rule, unordered

__all__ = ["declare_properties", "declare_property", "is_property", "property_rules"]

_defaults = {}
_elements = set()


class Properties:
    __slots__ = ("_declared",)

    def __init__(self, declared):
        self._declared = declared

    def __getattr__(self, name):
        if name not in _defaults:
            raise AttributeError(f"{name} is not a property")
        return self._declared.get(name, _defaults[name])

    def __iter__(self):
        return iter(self._declared.items())

    def __repr__(self):
        return f"Properties({', '.join(f'{name}={value!r}' for name, value in self)})"


_properties_of_function = {}
_no_properties = Properties({})


def declare_property(name, element=False):
    """
    >>> declare_property("_declared")
    Traceback (most recent call last):
        ...
    ValueError: _declared is already an attribute of Properties
    >>> declare_property("is_even", element=True)
    Traceback (most recent call last):
        ...
    ValueError: is_even is True or False, so it cannot be an element
    """
    if name in _defaults:
        raise ValueError(f"{name} is already a property")
    if hasattr(Properties, name):
        raise ValueError(f"{name} is already an attribute of Properties")
    if element and name.startswith("is_"):
        raise ValueError(f"{name} is True or False, so it cannot be an element")
    _defaults[name] = False if name.startswith("is_") else None
    if element:
        _elements.add(name)


declare_property("is_associative")
declare_property("is_commutative")
declare_property("identity_element", element=True)
declare_property("absorbing_element", element=True)
declare_property("is_idempotent")


def is_property(name):
    """Whether declare_property has declared name.

    Args:
        name: Any string.

    Returns:
        True or False.

    >>> is_property("identity_element"), is_property("kind")
    (True, False)
    """
    return name in _defaults


def _bind(F, name, value):
    if name not in _defaults:
        raise TypeError(f"{name} is not a property")
    if name.startswith("is_") and type(value) is not bool:
        raise TypeError(f"{name} must be True or False, got {value!r}")
    if name in _elements:
        return F(F.kind.output("a"), value).args[1]
    return value


def declare_properties(F, **given):
    """
    >>> from exprcore_numbers import NumberKind, declare_function
    >>> from exprcore.logic import true
    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind, domain=true)
    >>> declare_properties(G, is_commutative=1)
    Traceback (most recent call last):
        ...
    TypeError: is_commutative must be True or False, got 1
    >>> declare_properties(G, is_commutative=True, absorbing_element=true)
    Traceback (most recent call last):
        ...
    TypeError: G expects NumberKind, got BoolKind: true
    >>> declare_properties(G, is_commutative=True, identity_element=0)
    >>> G.properties, G.properties.absorbing_element, property_rules(G)
    (Properties(is_commutative=True, identity_element=0), None, [Rule(G(a, 0), a, name='g_identity')])
    """
    _check_declared_function("declare_properties", F)
    if F in _properties_of_function:
        raise ValueError(f"the properties of {F!r} are already declared")
    bound = {name: _bind(F, name, value) for name, value in given.items()}
    if bound.get("is_associative"):
        flat(F)
    if bound.get("is_commutative"):
        unordered(F)
    has = {name: v for name, v in bound.items() if v is not None and v is not False}
    _properties_of_function[F] = Properties(has)
    _core._declare_properties_in_core(F, tuple(has.items()))


def _properties_of(F):
    return _properties_of_function.get(F, _no_properties)


_core._set_properties(_properties_of)


def property_rules(F):
    a, prefix = F.kind.output("a"), F.name.lower()
    unit, zero = F.properties.identity_element, F.properties.absorbing_element
    rules = []
    if unit is not None:
        rules.append(rule(F(a, unit), a, name=f"{prefix}_identity"))
    if zero is not None:
        rules.append(rule(F(a, zero), zero, name=f"{prefix}_absorbing"))
    if F.properties.is_idempotent:
        rules.append(rule(F(a, a), a, name=f"{prefix}_idempotent"))
    return rules
