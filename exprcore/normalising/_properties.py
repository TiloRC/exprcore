"""
    >>> from exprcore.core import Lambda
    >>> from exprcore_numbers import Add, Mul, NumberKind, Pow, log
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
    >>> log.properties, list(f.properties), square.properties.is_associative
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
from exprcore.assumptions import BoolKind, domain_of, evaluate, false, true
from exprcore.core import Expr, is_lambda
from exprcore.rewriting import _check_declared_function, flat, rule, unordered

from ._applying_twice import _checked_applied_twice, _checked_applied_twice_when

__all__ = ["declare_properties", "property_rules"]

_defaults = {
    "is_associative": False,
    "is_commutative": False,
    "identity_element": None,
    "absorbing_element": None,
    "repetition": None,
    "applied_twice": None,
    "applied_twice_when": None,
}
_applied_with = {"applied_twice_when": "applied_twice"}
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


def _check_true_or_false(name, value):
    if type(value) is not bool:
        raise TypeError(f"{name} must be True or False, got {value!r}")


def _bind(F, name, value):
    if name.startswith("is_"):
        _check_true_or_false(name, value)
    if name in _elements:
        return F(F.kind.output("a"), value).args[1]
    if name == "repetition" and value is not None:
        return _checked_repetition(F, _repetition_template(F, value))
    if name == "applied_twice" and value is not None:
        return _checked_applied_twice(F, value)
    return value


def _is_at_one_position(F, element):
    """
    >>> from exprcore_numbers import Mul, NumberKind, Pow
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> [_is_at_one_position(Pow, element) for element in (Pow(x, 1), Pow(1, x), Pow(x, y), Pow(2, 1), Mul(x, 1), x, 1)]
    [True, True, False, False, False, False, False]
    """
    if not isinstance(element, core.Expr) or element.is_atom or element.head != F:
        return False
    symbols = [argument for argument in element.args if argument.is_symbol]
    return len(symbols) == 1 and all(argument.is_ground for argument in element.args if not argument.is_symbol)


def _repetition_template(F, two_copies):
    """
    >>> from exprcore.assumptions import true
    >>> from exprcore_numbers import BoolKind, Lambda, Mul, NumberKind, Pow, declare_function, log
    >>> x, y, count, p = NumberKind("x"), NumberKind("y"), NumberKind("count"), BoolKind("p")
    >>> G = declare_function("G", NumberKind, NumberKind, returns=NumberKind, domain=true)
    >>> Scale = declare_function("Scale", NumberKind, BoolKind, returns=BoolKind, domain=true)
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
    literals = [argument for argument in two_copies.args if argument.is_literal]
    if len(literals) != 1:
        raise TypeError(f"the repetition of {F!r} must write 2 copies with the literal 2, got {two_copies!r}")
    literal, = literals
    base, = (argument for argument in two_copies.args if argument is not literal)
    if not base.is_symbol:
        raise TypeError(f"the repetition of {F!r} must write 2 copies of a symbol, got {two_copies!r}")
    _check_counts_add(F, literal.kind)
    one = literal.kind(1).value
    if literal != literal.kind(one + one):
        raise TypeError(f"the repetition of {F!r} must write 2 copies with the literal 2, got {two_copies!r}")
    count = literal.kind("copies" if base.name == "count" else "count")
    written = two_copies.head(*(count if argument is literal else base for argument in two_copies.args))
    return core.Lambda((count, base), written)


def _one_copy(F):
    """
    >>> from exprcore_numbers import Add
    >>> _one_copy(Add)
    Lambda(count, a, a)
    """
    kind = F.kind.output
    return core.Lambda((kind("count"), kind("a")), kind("a"))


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


_not_applied_yet = ("inverse", "copies_that_make_the_identity", "applied_to_each", "applied_to_each_when")


def declare_properties(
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
    """Declare the properties of F that normalise applies to its arguments.

    Parameters
    ==========

    F : function
        A declared function. A second declaration for the same F is refused.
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
        {twice: once} for F applied to F, written as
        F applied once, such as {Pow(Pow(x, a), b): Pow(x, Mul(a, b))}.
    applied_twice_when : condition, optional
        The condition that applied_twice needs, in
        the symbols of applied_twice, such as IsInteger(b).
    applied_to_each : dict of pattern to expression, optional
        Not applied yet, so refused. {combined: each} for F applied to a
        combination, written as the combination of F applied to each part, such
        as {Pow(Mul(x, y), n): Mul(Pow(x, n), Pow(y, n))}.
    applied_to_each_when : condition, optional
        Not applied yet, so refused. The condition that applied_to_each needs, in
        the symbols of applied_to_each, such as IsInteger(n).

    >>> from exprcore.assumptions import BoolKind, declare_function, true
    >>> from exprcore.core import Many, declare_constant, declare_kind
    >>> from exprcore.normalising import normalise
    >>> from exprcore_logic import Not
    >>> from exprcore_numbers import Add, Mul, NumberKind, Pow, Rational
    >>> Word = declare_kind("Word")
    >>> a, b, word = Word("a"), Word("b"), Word("word")
    >>> empty, void = declare_constant("empty", Word), declare_constant("void", Word)
    >>> Join = declare_function("Join", Many(Word), returns=Word, domain=true)
    >>> declare_properties(Join, is_associative=True, identity_element=empty)
    >>> normalise(Join(b, Join(a, b))), normalise(Join(b, empty, a))
    (Join(b, a, b), Join(b, a))

    The arguments of a commutative function are sorted, and an absorbing element replaces them.

    >>> Either = declare_function("Either", Many(Word), returns=Word, domain=true)
    >>> declare_properties(Either, is_associative=True, is_commutative=True, absorbing_element=void)
    >>> normalise(Either(b, a, b)), normalise(Either(b, void, a))
    (Either(a, b, b), void)

    Two copies of an argument of an idempotent function are one.

    >>> Both = declare_function("Both", Many(Word), returns=Word, domain=true)
    >>> declare_properties(Both, is_associative=True, is_commutative=True, is_idempotent=True)
    >>> normalise(Both(b, a, b)), normalise(Both(a, a, a))
    (Both(a, b), a)

    Copies of one argument are counted and written as repetition writes two of them.

    >>> Tally = declare_function("Tally", Many(Word), returns=Word, domain=true)
    >>> Times = declare_function("Times", NumberKind("times"), word, returns=Word, domain=true)
    >>> declare_properties(Tally, is_associative=True, is_commutative=True, repetition=Times(2, word))
    >>> normalise(Tally(a, b, a)), normalise(Tally(Times(2, a), Times(3, a)))
    (Tally(b, Times(2, a)), Times(5, a))

    Mul declares repetition=Pow(factor, 2) and Add declares repetition=Mul(2, term).

    >>> x, y, p = NumberKind("x"), NumberKind("y"), BoolKind("p")
    >>> normalise(Mul(x, y, x, x)), normalise(Add(x, y, x)), normalise(Add(Mul(2, x), Mul(3, x)))
    (Mul(y, Pow(x, 3)), Add(y, Mul(2, x)), Mul(5, x))

    A function applied twice is the function applied once.

    >>> Turn = declare_kind("Turn")
    >>> v, m, n = Turn("v"), NumberKind("m"), NumberKind("n")
    >>> Rotate = declare_function("Rotate", v, NumberKind("angle"), returns=Turn, domain=true)
    >>> declare_properties(Rotate, applied_twice={Rotate(Rotate(v, m), n): Rotate(v, Add(m, n))})
    >>> normalise(Rotate(Rotate(v, 1), 2)), normalise(Rotate(Rotate(Rotate(v, x), 2), y))
    (Rotate(v, 3), Rotate(v, Add(2, x, y)))

    Not declares applied_twice={Not(Not(p)): p}, and Pow {Pow(Pow(x, a), b): Pow(x, Mul(a, b))} with applied_twice_when=IsInteger(b).

    >>> normalise(Not(Not(p))), normalise(Pow(Pow(x, 3), -1)), normalise(Pow(Pow(x, 2), Rational(1, 2)))
    (p, Pow(x, -3), Pow(Pow(x, 2), Rational(1, 2)))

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
    >>> declare_properties(G, repetition=Pow(x, 3))
    Traceback (most recent call last):
        ...
    TypeError: the repetition of G must write 2 copies with the literal 2, got Pow(x, 3)
    >>> declare_properties(G, is_idempotent=True, repetition=Pow(x, 2))
    Traceback (most recent call last):
        ...
    TypeError: G is idempotent, so it has no repetition, got Pow(x, 2)
    >>> declare_properties(G, inverse=Pow(x, -1))
    Traceback (most recent call last):
        ...
    NotImplementedError: inverse is not applied yet
    >>> declare_properties(G, identity_element=G(x, 1))
    Traceback (most recent call last):
        ...
    NotImplementedError: identity_element at one position is not applied yet
    >>> declare_properties(G, is_commutative=True, identity_element=0)
    >>> G.properties, G.properties.absorbing_element, property_rules(G)
    (Properties(is_commutative=True, identity_element=0), None, [Rule(G(a, 0), a, name='g_identity')])

    Not applied yet: a value that is removed, or that is the result, at one position.

    >>> declare_properties(Rotate, identity_element=Rotate(v, 0))  # doctest: +SKIP
    >>> declare_properties(Pow, identity_element=Pow(x, 1), absorbing_element=Pow(1, x))  # doctest: +SKIP
    >>> normalise(Rotate(v, 0)), normalise(Pow(x, 1)), normalise(Pow(1, x))  # doctest: +SKIP
    (v, x, 1)

    Not applied yet: a function applied to a combination is the combination of it applied to each part.

    >>> declare_properties(  # doctest: +SKIP
    ...     Pow, applied_to_each={Pow(Mul(x, y), n): Mul(Pow(x, n), Pow(y, n))}, applied_to_each_when=IsInteger(n),
    ... )
    >>> declare_properties(  # doctest: +SKIP
    ...     Transpose, applied_to_each={Transpose(MatAdd(A, B)): MatAdd(Transpose(A), Transpose(B))},
    ... )
    >>> normalise(Pow(Mul(x, y), -1)), normalise(Transpose(MatAdd(A, B)))  # doctest: +SKIP
    (Mul(Pow(x, -1), Pow(y, -1)), MatAdd(Transpose(A), Transpose(B)))

    Not applied yet: an argument beside its inverse, and the copies that make the identity.

    >>> declare_properties(  # doctest: +SKIP
    ...     Compose, is_associative=True, identity_element=identity, inverse=Inverse(g),
    ...     copies_that_make_the_identity=4,
    ... )
    >>> normalise(Compose(g, Inverse(g))), normalise(Compose(g, g, g, g, h)), normalise(Compose(g, g, g))  # doctest: +SKIP
    (identity, h, Inverse(g))
    """
    _check_declared_function("declare_properties", F)
    if F in _properties_of_function:
        raise ValueError(f"the properties of {F!r} are already declared")
    given = dict(locals())
    for name in _not_applied_yet:
        if given[name] is not None:
            raise NotImplementedError(f"{name} is not applied yet")
    for name in _elements:
        if _is_at_one_position(F, given[name]):
            raise NotImplementedError(f"{name} at one position is not applied yet")
    _check_true_or_false("is_idempotent", is_idempotent)
    if is_idempotent:
        if repetition is not None:
            raise TypeError(f"{F!r} is idempotent, so it has no repetition, got {repetition!r}")
        given["repetition"] = _one_copy(F)
    bound = {name: _bind(F, name, given[name]) for name in _defaults if given[name] is not _defaults[name]}
    if bound.get("applied_twice_when") is not None:
        _checked_applied_twice_when(F, bound.get("applied_twice"), bound["applied_twice_when"])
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
    """
    >>> from exprcore_logic import Not
    >>> from exprcore_numbers import Add, Mul, Pow
    >>> property_rules(Add)[1:]
    [Rule(Add(a, a), Mul(2, a), name='add_two_copies'), Rule(Add(a, Mul(m, a)), Mul(Add(1, m), a), name='add_copy_and_copies'), Rule(Add(Mul(m, a), Mul(n, a)), Mul(Add(m, n), a), name='add_copies_and_copies')]
    >>> property_rules(Mul)[2:4]
    [Rule(Mul(a, a), Pow(a, 2), name='mul_two_copies'), Rule(Mul(a, Pow(a, m)), Pow(a, Add(1, m)), when=And(Or(Gt(re(m), 0), Ne(a, 0)), Or(Gt(re(Add(1, m)), 0), Ne(a, 0))), name='mul_copy_and_copies')]
    >>> property_rules(Pow), property_rules(Not)
    ([Rule(Pow(Pow(base, first), second), Pow(base, Mul(first, second)), when=And(IsInteger(second), Or(Gt(re(first), 0), Ne(base, 0))), name='pow_applied_twice')], [Rule(Not(Not(p)), p, name='not_applied_twice')])
    """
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
    elif repetition is not None:
        rules += _repetition_rules(F, repetition, a, prefix)
    if F.properties.applied_twice is not None:
        (twice, once), = F.properties.applied_twice.items()
        inner, = (arg for arg in twice.args if not arg.is_atom)
        when = F.properties.applied_twice_when
        needed = [true if when is None else when, domain_of(inner)]
        rules += _rule_where(twice, once, needed, f"{prefix}_applied_twice")
    return rules


def _repetition_rules(F, template, a, prefix):
    kind = template.args[0].kind
    m, n, one = kind("m"), kind("n"), kind(1)
    two = kind(one.value + one.value)

    def copies(count):
        return _written_with(template, count, a)

    rules = _rule_where(F(a, a), copies(two), [domain_of(copies(count)) for count in (one, two)], f"{prefix}_two_copies")
    add = _function_that_adds(kind)
    if add is None:
        return rules
    counts_together = (
        ("copy_and_copies", F(a, copies(m)), [one, m]),
        ("copies_and_copies", F(copies(m), copies(n)), [m, n]),
    )
    for name, pattern, counts in counts_together:
        needed = [domain_of(copies(count)) for count in (*counts, add(*counts))]
        rules += _rule_where(pattern, copies(add(*counts)), needed, f"{prefix}_{name}")
    return rules


def _written_with(template, count, base):
    count_symbol, _, written = template.args
    return written.head(*(count if arg == count_symbol else base for arg in written.args))


def _rule_where(pattern, replacement, needed, name):
    """The rule in a list, or no rule where a condition it needs cannot be written or never holds.

    >>> from exprcore.assumptions import false, true
    >>> from exprcore_numbers import Ne, NumberKind, Pow, log
    >>> x = NumberKind("x")
    >>> _rule_where(log(Pow(x, 1)), log(x), [true, Ne(x, 0), Ne(x, 0)], "log_of_one_copy")
    [Rule(log(Pow(x, 1)), log(x), when=Ne(x, 0), name='log_of_one_copy')]
    >>> _rule_where(log(Pow(x, 1)), log(x), [None], "never"), _rule_where(log(Pow(x, 1)), log(x), [false], "never")
    ([], [])
    """
    from ._normal_form import normalise

    if any(condition is None for condition in needed):
        return []
    needed = list(dict.fromkeys(normalise(condition) for condition in needed))
    needed = [condition for condition in needed if condition != true]
    if false in needed:
        return []
    if len(needed) > 1:
        both = _function_with(BoolKind, identity_element=true, absorbing_element=false)
        if both is None:
            return []
        needed = [normalise(both(*needed))]
    return [rule(pattern, replacement, when=needed[0] if needed else None, name=name)]


def _function_with(kind, evaluates=None, **properties):
    """A function declared to combine any number of the kind, with these properties and this evaluation.

    >>> from exprcore.assumptions import BoolKind, false, true
    >>> from exprcore_numbers import NumberKind
    >>> _function_with(BoolKind, identity_element=true, absorbing_element=false), _function_with(NumberKind, identity_element=7)
    (And, None)
    >>> _function_that_adds(NumberKind), _function_that_adds(BoolKind)
    (Add, None)
    """
    for function, declared in _properties_of_function.items():
        if (
            function.kind.inputs == (core.Many(kind),)
            and function.kind.output == kind
            and declared.is_associative
            and all(getattr(declared, name) == value for name, value in properties.items())
            and (evaluates is None or evaluate(function, list(evaluates[0])) == evaluates[1])
        ):
            return function
    return None


def _function_that_adds(kind):
    if not kind.literals:
        return None
    one = kind(1)
    return _function_with(kind, ((one, one), kind(one.value + one.value)), identity_element=kind(0))
