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
from exprcore.core import is_lambda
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
_no_properties = Properties({})


def _bind(F, name, value):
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


_not_applied_yet = (
    "identity_at", "absorbing_at", "applied_twice", "applied_twice_when", "applied_to_each",
    "applied_to_each_when", "inverse_function", "copies_that_make_the_identity",
)


def declare_properties(
    F, *, is_associative=False, is_commutative=False, identity_element=None, absorbing_element=None,
    repetition=None, identity_at=None, absorbing_at=None, applied_twice=None, applied_twice_when=None,
    applied_to_each=None, applied_to_each_when=None, inverse_function=None,
    copies_that_make_the_identity=None,
):
    """Declare the properties of F that normalise applies to its arguments.

    Args:
        F: A declared function. Its properties are declared once.
        is_associative: True where F(a, F(b, c)) is F(a, b, c). F takes any number of
            arguments of the kind it returns.
        is_commutative: True where the arguments may be written in any order. They all
            have one kind.
        identity_element: The argument that is removed, as 0 is from a sum.
        absorbing_element: The argument that is the result whatever the others are, as 0
            is in a product. It replaces them only where they have a value.
        repetition: Lambda((count, base), written) for how count copies of base among the
            arguments are written, or Lambda((count, base), base) where two copies are
            one. One copy is base and no copies are identity_element. Not applied yet to
            written copies that stand alone, such as Pow(x, 1).
        identity_at: Not applied yet. {F(x, e): x} for an e that is removed at that
            position only.
        absorbing_at: Not applied yet. {F(x, z): c} for a z at that position that makes
            the result c whatever x is, only where F(x, z) has a value.
        applied_twice: Not applied yet. Lambda((base, first, second), once) for F applied
            to base with first, then to the result with second, written as F applied
            once. For a function of one argument, Lambda(base, once).
        applied_twice_when: Not applied yet. A Lambda of the parameters of applied_twice
            for the condition that it needs.
        applied_to_each: Not applied yet. Lambda((first, second, amount), each) for F
            applied to a combination of first and second, written as the combination of
            F applied to each. For a function of one argument, Lambda((first, second), each).
        applied_to_each_when: Not applied yet. A Lambda of the parameters of
            applied_to_each for the condition that it needs.
        inverse_function: Not applied yet. The function G where F(a, G(a)) is
            identity_element.
        copies_that_make_the_identity: Not applied yet. The n where n copies of any
            argument are identity_element.

    >>> from exprcore.assumptions import declare_function, true
    >>> from exprcore.core import Lambda, Many, declare_constant, declare_kind
    >>> from exprcore.normalising import normalise
    >>> from exprcore_numbers import NumberKind
    >>> Word = declare_kind("Word")
    >>> a, b, word, same = Word("a"), Word("b"), Word("word"), Word("same")
    >>> empty, void = declare_constant("empty", Word), declare_constant("void", Word)
    >>> Join = declare_function("Join", Many(Word), returns=Word, domain=true)
    >>> declare_properties(Join, is_associative=True, identity_element=empty)
    >>> normalise(Join(b, Join(a, b))), normalise(Join(b, empty, a))
    (Join(b, a, b), Join(b, a))

    The arguments of a commutative function are sorted, and an absorbing element replaces them.

    >>> Either = declare_function("Either", Many(Word), returns=Word, domain=true)
    >>> declare_properties(
    ...     Either, is_associative=True, is_commutative=True, absorbing_element=void,
    ...     repetition=Lambda((same, word), word),
    ... )
    >>> normalise(Either(b, a, b)), normalise(Either(b, void, a))
    (Either(a, b), void)

    Copies of one argument are counted and written with the function that repetition names.

    >>> times = NumberKind("times")
    >>> Tally = declare_function("Tally", Many(Word), returns=Word, domain=true)
    >>> Times = declare_function("Times", times, word, returns=Word, domain=true)
    >>> declare_properties(
    ...     Tally, is_associative=True, is_commutative=True, repetition=Lambda((times, word), Times(times, word)),
    ... )
    >>> normalise(Tally(a, b, a)), normalise(Tally(Times(2, a), Times(3, a)))
    (Tally(b, Times(2, a)), Times(5, a))

    A value of the wrong form is refused, and so is a property that is not applied yet.

    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind, domain=true)
    >>> declare_properties(G, is_commutative=1)
    Traceback (most recent call last):
        ...
    TypeError: is_commutative must be True or False, got 1
    >>> declare_properties(G, is_commutative=True, absorbing_element=true)
    Traceback (most recent call last):
        ...
    TypeError: G expects NumberKind, got BoolKind: true
    >>> declare_properties(G, inverse_function=G)
    Traceback (most recent call last):
        ...
    NotImplementedError: inverse_function is not applied yet
    >>> declare_properties(G, is_commutative=True, identity_element=0)
    >>> G.properties, G.properties.absorbing_element, property_rules(G)
    (Properties(is_commutative=True, identity_element=0), None, [Rule(G(a, 0), a, name='g_identity')])

    Not applied yet: a value that is removed, or that decides the result, at one position.

    >>> declare_properties(Rotate, identity_at={Rotate(v, 0): v})  # doctest: +SKIP
    >>> declare_properties(Pow, absorbing_at={Pow(1, x): 1, Pow(x, 0): 1})  # doctest: +SKIP
    >>> normalise(Rotate(v, 0)), normalise(Pow(1, x))  # doctest: +SKIP
    (v, 1)
    >>> normalise(Pow(x, 0)), normalise(Pow(x, 0), lambda condition: condition == Ne(x, 0))  # doctest: +SKIP
    (Pow(x, 0), 1)

    Not applied yet: a function applied twice is the function applied once.

    >>> declare_properties(Rotate, applied_twice=Lambda((v, first, second), Rotate(v, Add(first, second))))  # doctest: +SKIP
    >>> declare_properties(Not, applied_twice=Lambda(p, p))  # doctest: +SKIP
    >>> declare_properties(  # doctest: +SKIP
    ...     Pow,
    ...     applied_twice=Lambda((base, first, second), Pow(base, Mul(first, second))),
    ...     applied_twice_when=Lambda((base, first, second), IsInteger(second)),
    ... )
    >>> normalise(Rotate(Rotate(v, 1), 2)), normalise(Not(Not(p)))  # doctest: +SKIP
    (Rotate(v, 3), p)
    >>> normalise(Pow(Pow(x, 3), -1)), normalise(Pow(Pow(x, 2), Rational(1, 2)))  # doctest: +SKIP
    (Pow(x, -3), Pow(Pow(x, 2), Rational(1, 2)))

    Not applied yet: a function applied to a combination is the combination of it applied to each part.

    >>> declare_properties(  # doctest: +SKIP
    ...     Pow,
    ...     applied_to_each=Lambda((first, second, amount), Mul(Pow(first, amount), Pow(second, amount))),
    ...     applied_to_each_when=Lambda((first, second, amount), IsInteger(amount)),
    ... )
    >>> declare_properties(  # doctest: +SKIP
    ...     Transpose, applied_to_each=Lambda((first, second), MatAdd(Transpose(first), Transpose(second))),
    ... )
    >>> normalise(Pow(Mul(x, y), -1)), normalise(Transpose(MatAdd(A, B)))  # doctest: +SKIP
    (Mul(Pow(x, -1), Pow(y, -1)), MatAdd(Transpose(A), Transpose(B)))

    Not applied yet: an argument beside its inverse, and the copies that make the identity.

    >>> declare_properties(  # doctest: +SKIP
    ...     Compose, is_associative=True, identity_element=identity, inverse_function=Inverse,
    ...     copies_that_make_the_identity=4,
    ... )
    >>> normalise(Compose(g, Inverse(g))), normalise(Compose(g, g, g, g, h)), normalise(Compose(g, g, g))  # doctest: +SKIP
    (identity, h, Inverse(g))
    """
    _check_declared_function("declare_properties", F)
    if F in _properties_of_function:
        raise ValueError(f"the properties of {F!r} are already declared")
    given = locals()
    for name in _not_applied_yet:
        if given[name] is not None:
            raise NotImplementedError(f"{name} is not applied yet")
    bound = {name: _bind(F, name, given[name]) for name in _defaults if given[name] is not _defaults[name]}
    if bound.get("is_associative"):
        flat(F)
    if bound.get("is_commutative"):
        unordered(F)
    has = {name: v for name, v in bound.items() if v is not None and v is not False}
    _properties_of_function[F] = Properties(has)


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
