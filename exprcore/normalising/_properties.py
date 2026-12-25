"""
    >>> from exprcore.core import symbol
    >>> from exprcore.essentials.functions import Lambda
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
    >>> x = symbol("x", NumberKind)
    >>> f, square = symbol("f", NumberFunction), Lambda(x, x * x)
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
from exprcore.core import Expr, symbol
from exprcore.essentials.functions import Lambda, is_lambda
from exprcore.essentials.registration import declare_function_attribute, register, registration_handler
from exprcore.rewriting import _check_declared_function, _register_order, rule

__all__ = ["Properties", "property_rules", "register_properties"]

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

    def __init__(self, **declared):
        for name in declared:
            if name not in _defaults and name != "is_idempotent" and name not in _not_applied_yet:
                raise TypeError(f"{name} is not a property")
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
_no_properties = Properties()


def _check_true_or_false(name, value):
    if type(value) is not bool:
        raise TypeError(f"{name} must be True or False, got {value!r}")


def _bind(F, name, value):
    if name.startswith("is_"):
        _check_true_or_false(name, value)
    if name in _elements:
        return F(symbol("a", F.kind.output), value).args[1]
    if name == "repetition" and value is not None:
        return _checked_repetition(F, _repetition_template(F, value))
    return value


def _is_at_one_position(F, element):
    """
    >>> from exprcore_numbers import Mul, NumberKind, Pow, accept_plain_values, symbols
    >>> accept_plain_values(NumberKind)
    >>> x, y = symbols("x y", NumberKind)
    >>> [_is_at_one_position(Pow, element) for element in (Pow(x, 1), Pow(1, x), Pow(x, y), Pow(2, 1), Mul(x, 1), x, 1)]
    [True, True, False, False, False, False, False]
    """
    if not isinstance(element, core.Expr) or element.is_atom or element.head != F:
        return False
    symbols = [argument for argument in element.args if argument.is_symbol]
    return len(symbols) == 1 and all(argument.is_ground for argument in element.args if not argument.is_symbol)


def _repetition_template(F, two_copies):
    """
    >>> from exprcore_numbers import BoolKind, Lambda, Mul, NumberKind, Pow, accept_plain_values, declare_function, log, symbol
    >>> accept_plain_values(NumberKind)
    >>> x, y, count, p = symbol("x", NumberKind), symbol("y", NumberKind), symbol("count", NumberKind), symbol("p", BoolKind)
    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind)
    >>> Scale = declare_function("Scale", NumberKind, BoolKind, returns=BoolKind)
    >>> _repetition_template(G, Pow(x, 2)), _repetition_template(G, Mul(2, x))
    (Lambda(count, x, Pow(x, count)), Lambda(count, x, Mul(count, x)))
    >>> _repetition_template(G, Pow(count, 2)), _repetition_template(G, Lambda((y, x), Pow(x, y)))
    (Lambda(copies, count, Pow(count, copies)), Lambda(y, x, Pow(x, y)))
    >>> _repetition_template(G, x)
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must be a function applied to a symbol and 2, got x
    >>> _repetition_template(G, 2)
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must be a function applied to a symbol and 2, got 2
    >>> _repetition_template(G, log(x))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must have 2 arguments, a symbol and 2, got 1: log(x)
    >>> _repetition_template(G, Mul(2, x, y))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must have 2 arguments, a symbol and 2, got 3: Mul(2, x, y)
    >>> _repetition_template(G, Pow(x, y))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must write 2 copies with the literal 2, got Pow(x, y)
    >>> _repetition_template(G, Pow(x, 3))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must write 2 copies with the literal 2, got Pow(x, 3)
    >>> _repetition_template(G, Pow(Mul(x, y), 2))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must write 2 copies of a symbol, got Pow(Mul(x, y), 2)
    >>> _checked_repetition(G, _repetition_template(G, Scale(2, p)))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G writes copies of BoolKind as BoolKind, but G returns NumberKind
    """
    if is_lambda(two_copies):
        return two_copies
    if not isinstance(two_copies, core.Expr) or two_copies.is_atom:
        raise TypeError(f"the repetition of {F!r} must be a function applied to a symbol and 2, got {two_copies!r}")
    if len(two_copies.args) != 2:
        raise TypeError(
            f"the repetition of {F!r} must have 2 arguments, a symbol and 2, "
            f"got {len(two_copies.args)}: {two_copies!r}"
        )
    literals = [argument for argument in two_copies.args if argument.is_literal_constant]
    if len(literals) != 1:
        raise TypeError(f"the repetition of {F!r} must write 2 copies with the literal 2, got {two_copies!r}")
    literal, = literals
    base, = (argument for argument in two_copies.args if argument is not literal)
    if not base.is_symbol:
        raise TypeError(f"the repetition of {F!r} must write 2 copies of a symbol, got {two_copies!r}")
    _check_counts_add(F, literal.kind)
    one = literal.kind(1).value
    if literal.literal != literal.kind(one + one):
        raise TypeError(f"the repetition of {F!r} must write 2 copies with the literal 2, got {two_copies!r}")
    count = symbol("copies" if base.name == "count" else "count", literal.kind)
    written = two_copies.head(*(count if argument is literal else base for argument in two_copies.args))
    return Lambda((count, base), written)


def _one_copy(F):
    """
    >>> from exprcore_numbers import Add
    >>> _one_copy(Add)
    Lambda(count, a, a)
    """
    kind = F.kind.output
    return Lambda((symbol("count", kind), symbol("a", kind)), symbol("a", kind))


def _checked_repetition(F, template):
    """
    >>> from exprcore_numbers import BoolKind, Lambda, Mul, NumberKind, accept_plain_values, declare_function, log, symbol
    >>> accept_plain_values(NumberKind)
    >>> count, term, p = symbol("count", NumberKind), symbol("term", NumberKind), symbol("p", BoolKind)
    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind)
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
    F(symbol("a", kind), symbol("b", kind))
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
    "inverse", "copies_that_make_the_identity", "applied_twice", "applied_twice_when", "applied_to_each",
    "applied_to_each_when",
)


def register_properties(
    F: Expr,
    *,
    is_associative: bool = False,
    is_commutative: bool = False,
    is_idempotent: bool = False,
    identity_element: object | None = None,
    absorbing_element: object | None = None,
    repetition: Expr | None = None,
    inverse: Expr | None = None,
    copies_that_make_the_identity: int | None = None,
    applied_twice: dict | None = None,
    applied_twice_when: Expr | None = None,
    applied_to_each: dict | None = None,
    applied_to_each_when: Expr | None = None,
) -> None:
    """Register the algebraic properties of F.

    Parameters
    ==========

    F : function
        A declared function. A second registration for the same F raises ValueError.
    is_associative : bool, optional
        True where F(a, F(b, c)) is F(a, b, c). F takes any number of
        arguments of the kind it returns.
    is_commutative : bool, optional
        True where the arguments may be written in any order. They all
        have one kind.
    is_idempotent : bool, optional
        True where F(x, x) is x. Refused together with repetition.
    identity_element : value or pattern, optional
        A value e, for F(x, e) and F(e, x) both being x, as 0 is in a
        sum. Or F applied to a symbol and e, for e being an identity only where it
        stands: Pow(x, 1) says Pow(x, 1) is x and says nothing of Pow(1, x). Not
        applied yet in that form, so refused.
    absorbing_element : value or pattern, optional
        A value z, for F(x, z) and F(z, x) both being z where x is known
        to have a value, as 0 is in a product. Or F applied to a symbol and z, for z absorbing
        only where it stands: Pow(1, x) says Pow(1, x) is 1 and says nothing of
        Pow(x, 1). Not applied yet in that form, so refused.
    repetition : pattern, optional
        What F(x, x) is written as: another function applied to the literal 2
        and a symbol x of the kind F returns, in either order, such as Pow(x, 2).
        Other counts are written in the place of the 2 and have the kind of that 2.
        One copy is x and zero copies are identity_element. Not applied yet to
        written copies outside F, such as Pow(x, 1) on its own.
    inverse : pattern, optional
        Not applied yet, so refused. The inverse of a symbol x, such as Inverse(x)
        or Pow(x, -1), for F(x, Inverse(x)) being identity_element.
    copies_that_make_the_identity : int, optional
        Not applied yet, so refused. The n where n copies of any argument are
        identity_element.
    applied_twice : dict of pattern to expression, optional
        Not applied yet, so refused. {twice: once} for F applied to F, written as
        F applied once, such as {Pow(Pow(x, a), b): Pow(x, Mul(a, b))}.
    applied_twice_when : condition, optional
        Not applied yet, so refused. The condition that applied_twice needs, in
        the symbols of applied_twice, such as IsInteger(b).
    applied_to_each : dict of pattern to expression, optional
        Not applied yet, so refused. {combined: each} for F applied to a
        combination, written as the combination of F applied to each part, such
        as {Pow(Mul(x, y), n): Mul(Pow(x, n), Pow(y, n))}.
    applied_to_each_when : condition, optional
        Not applied yet, so refused. The condition that applied_to_each needs, in
        the symbols of applied_to_each, such as IsInteger(n).

    >>> from exprcore.core import Many, declare_constant, declare_function, declare_kind, symbol
    >>> from exprcore.essentials.booleans import true
    >>> from exprcore.essentials.syntax import accept_plain_values
    >>> from exprcore_numbers import Add, Mul, NumberKind, Pow
    >>> accept_plain_values(NumberKind)
    >>> Word = declare_kind("Word")
    >>> word = symbol("word", Word)
    >>> empty, void = declare_constant("empty", Word), declare_constant("void", Word)
    >>> Join = declare_function("Join", Many(Word), returns=Word)
    >>> register_properties(Join, is_associative=True, identity_element=empty)
    >>> Join.properties
    Properties(is_associative=True, identity_element=empty)
    >>> Either = declare_function("Either", Many(Word), returns=Word)
    >>> register_properties(Either, is_associative=True, is_commutative=True, absorbing_element=void)
    >>> Either.properties.is_commutative, Either.properties.absorbing_element, property_rules(Either)
    (True, void, [Rule(Either(a, void), void, name='either_absorbing')])

    Two copies of an argument of an idempotent function are one.

    >>> Both = declare_function("Both", Many(Word), returns=Word)
    >>> register_properties(Both, is_associative=True, is_commutative=True, is_idempotent=True)
    >>> Both.properties.repetition, property_rules(Both)
    (Lambda(count, a, a), [Rule(Both(a, a), a, name='both_idempotent')])

    repetition is kept as a function of the count and the argument.

    >>> Tally = declare_function("Tally", Many(Word), returns=Word)
    >>> Times = declare_function("Times", symbol("times", NumberKind), word, returns=Word)
    >>> register_properties(Tally, is_associative=True, is_commutative=True, repetition=Times(2, word))
    >>> Tally.properties.repetition
    Lambda(count, word, Times(count, word))

    Mul and Add have repetition=Pow(factor, 2) and repetition=Mul(2, term), respectively.

    >>> x = symbol("x", NumberKind)
    >>> Mul.properties.repetition, Add.properties.repetition
    (Lambda(count, factor, Pow(factor, count)), Lambda(count, term, Mul(count, term)))

    A value of the wrong form is refused, and so is a property that is not applied yet.

    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind)
    >>> register_properties(G, is_commutative=1)
    Traceback (most recent call last):
        ...
    TypeError: is_commutative must be True or False, got 1
    >>> register_properties(G, is_commutative=True, absorbing_element=true)
    Traceback (most recent call last):
        ...
    TypeError: G expects NumberKind, got BoolKind: true
    >>> register_properties(G, repetition=Pow(x, 3))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must write 2 copies with the literal 2, got Pow(x, 3)
    >>> register_properties(G, is_idempotent=True, repetition=Pow(x, 2))
    Traceback (most recent call last):
        ...
    TypeError: G is idempotent, so it has no repetition, got Pow(x, 2)
    >>> register_properties(G, inverse=Pow(x, -1))
    Traceback (most recent call last):
        ...
    NotImplementedError: inverse is not applied yet
    >>> register_properties(G, identity_element=G(x, 1))
    Traceback (most recent call last):
        ...
    NotImplementedError: identity_element at one position is not applied yet
    >>> register_properties(G, is_commutative=True, identity_element=0)
    >>> G.properties, G.properties.absorbing_element, property_rules(G)
    (Properties(is_commutative=True, identity_element=0), None, [Rule(G(a, 0), a, name='g_identity')])

    Not applied yet: a value that is removed, or that is the result, at one position.

    >>> register_properties(Rotate, identity_element=Rotate(v, 0))  # doctest: +SKIP
    >>> register_properties(Pow, identity_element=Pow(x, 1), absorbing_element=Pow(1, x))  # doctest: +SKIP

    Not applied yet: a function applied twice is the function applied once.

    >>> register_properties(Rotate, applied_twice={Rotate(Rotate(v, a), b): Rotate(v, Add(a, b))})  # doctest: +SKIP
    >>> register_properties(Not, applied_twice={Not(Not(p)): p})  # doctest: +SKIP
    >>> register_properties(  # doctest: +SKIP
    ...     Pow, applied_twice={Pow(Pow(x, a), b): Pow(x, Mul(a, b))}, applied_twice_when=IsInteger(b),
    ... )

    Not applied yet: a function applied to a combination is the combination of it applied to each part.

    >>> register_properties(  # doctest: +SKIP
    ...     Pow, applied_to_each={Pow(Mul(x, y), n): Mul(Pow(x, n), Pow(y, n))}, applied_to_each_when=IsInteger(n),
    ... )
    >>> register_properties(  # doctest: +SKIP
    ...     Transpose, applied_to_each={Transpose(MatAdd(A, B)): MatAdd(Transpose(A), Transpose(B))},
    ... )

    Not applied yet: an argument beside its inverse, and the copies that make the identity.

    >>> register_properties(  # doctest: +SKIP
    ...     Compose, is_associative=True, identity_element=identity, inverse=Inverse(g),
    ...     copies_that_make_the_identity=4,
    ... )
    """
    _check_declared_function("register_properties", F)
    given = dict(locals())
    del given["F"]
    register(F, properties=Properties(**given))


@registration_handler("properties")
def _register_properties(F, properties, undo):
    if not isinstance(properties, Properties):
        raise TypeError(f"expected Properties, got {properties!r}")
    if F in _properties_of_function:
        raise ValueError(f"the properties of {F!r} are already registered")
    given = _defaults | dict(properties)
    is_idempotent = given.get("is_idempotent", False)
    repetition = given["repetition"]
    for name in _not_applied_yet:
        if given.get(name) is not None:
            raise NotImplementedError(f"{name} is not applied yet")
    for name in _elements:
        if _is_at_one_position(F, given.get(name)):
            raise NotImplementedError(f"{name} at one position is not applied yet")
    _check_true_or_false("is_idempotent", is_idempotent)
    if is_idempotent:
        if repetition is not None:
            raise TypeError(f"{F!r} is idempotent, so it has no repetition, got {repetition!r}")
        given["repetition"] = _one_copy(F)
    bound = {name: _bind(F, name, given[name]) for name in _defaults if given[name] is not _defaults[name]}
    result = Properties(**{name: v for name, v in bound.items() if v is not None and v is not False})
    _register_order(F, result, undo)
    _properties_of_function[F] = result
    undo(_properties_of_function.pop, F)


def _properties_of(F):
    return _properties_of_function.get(F, _no_properties)


declare_function_attribute("properties", _properties_of, declared_only=False)


def property_rules(F):
    a, prefix = symbol("a", F.kind.output), F.name.lower()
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
