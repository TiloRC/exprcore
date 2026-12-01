"""
    >>> from exprcore.core import Lambda
    >>> from exprcore_numbers import Add, Mul, NumberKind, Pow
    >>> from exprcore_numbers.calculus import NumberFunction
    >>> Mul.properties
    Properties(is_associative=True, is_commutative=True, identity_element=1, absorbing_element=0, repetition=Lambda(count, factor, Pow(factor, count)))
    >>> Mul.properties.is_commutative, Mul.properties.identity_element
    (True, 1)
    >>> Pow.properties.is_commutative, Pow.properties.identity_element
    (False, None)
    >>> list(Add.properties)
    [('is_associative', True), ('is_commutative', True), ('identity_element', 0), ('repetition', Lambda(count, term, Mul(count, term)))]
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

from exprcore import core
from exprcore.core import _register_properties, _reset_native_table, is_lambda
from exprcore.rewriting import _check_declared_function, flat, rule, unordered

__all__ = ["declare_properties", "property_rules"]

_defaults = {
    "is_associative": False,
    "is_commutative": False,
    "identity_element": None,
    "absorbing_element": None,
    "repetition": None,
}
_elements = {"identity_element", "absorbing_element"}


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
_reset_native_table("properties")
_no_properties = Properties({})


def _bind(F, name, value):
    if name not in _defaults:
        raise TypeError(f"{name} is not a property")
    if name.startswith("is_") and type(value) is not bool:
        raise TypeError(f"{name} must be True or False, got {value!r}")
    if name in _elements:
        return F(F.kind.output("a"), value).args[1]
    if name == "repetition" and value is not None:
        return _checked_repetition(F, value)
    return value


def _checked_repetition(F, template):
    """
    >>> from exprcore.assumptions import true
    >>> from exprcore_numbers import BoolKind, Lambda, Mul, NumberKind, declare_function, log
    >>> count, term, p = NumberKind("count"), NumberKind("term"), BoolKind("p")
    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind, domain=true)
    >>> _checked_repetition(G, Lambda((count, p), p))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G writes copies of BoolKind as BoolKind, but G returns NumberKind
    >>> _checked_repetition(G, Lambda((p, term), Mul(p, term)))
    Traceback (most recent call last):
        ...
    TypeError: Mul expects NumberKind, got BoolKind: p
    >>> _checked_repetition(G, Lambda((p, term), Mul(2, term)))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must write copies as the base or as a function of the count and the base, got Mul(2, term)
    >>> _checked_repetition(G, Lambda((term, count), log(term)))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must write copies as the base or as a function of the count and the base, got log(term)
    """
    if not is_lambda(template) or len(template.args) != 3:
        raise TypeError(f"the repetition of {F!r} must be a Lambda of a count and a base, got {template!r}")
    count, base, written = template.args
    kind = F.kind.output
    if base.kind != kind or written.kind != kind:
        raise TypeError(
            f"the repetition of {F!r} writes copies of {base.kind!r} as {written.kind!r}, "
            f"but {F!r} returns {kind!r}"
        )
    F(kind("a"), kind("b"))
    if written != base and (written.is_atom or written.args not in ((count, base), (base, count))):
        raise TypeError(
            f"the repetition of {F!r} must write copies as the base or as a function of "
            f"the count and the base, got {written!r}"
        )
    if written != base:
        _check_counts_add(F, count.kind)
    return template


def _check_counts_add(F, kind):
    try:
        zero, one = kind(0).value, kind(1).value
        kind(zero + one), kind(one + one)
    except Exception as error:
        raise TypeError(
            f"the count of the repetition of {F!r} has {kind!r}, which cannot write 0, 1 and 1 + 1 "
            f"as literals: {error}"
        ) from error


def declare_properties(F, **given):
    """
    >>> from exprcore.assumptions import true
    >>> from exprcore_numbers import NumberKind, declare_function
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
    _register_properties(
        F, bool(has.get("is_associative")), bool(has.get("is_commutative")),
        has.get("identity_element"), has.get("absorbing_element"), has.get("repetition"),
    )


def _properties_of(F):
    return _properties_of_function.get(F, _no_properties)


core._set_properties(_properties_of)


def property_rules(F):
    a, prefix = F.kind.output("a"), F.name.lower()
    unit, zero = F.properties.identity_element, F.properties.absorbing_element
    repetition = F.properties.repetition
    rules = []
    if unit is not None:
        rules.append(rule(F(a, unit), a, name=f"{prefix}_identity"))
    if zero is not None:
        rules.append(rule(F(a, zero), zero, name=f"{prefix}_absorbing"))
    if repetition is not None and repetition.args[2] == repetition.args[1]:
        rules.append(rule(F(a, a), a, name=f"{prefix}_idempotent"))
    return rules
