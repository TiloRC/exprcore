"""engine_failures runs an engine on seeded cases over abstract functions and lists where it and normalise disagree.

    >>> class Unchanged:
    ...     def __init__(self, system):
    ...         pass
    ...     def reduce(self, e, ask=None):
    ...         return e
    >>> len(engine_failures(Unchanged))
    152

Seven random cases are left out, so a correct engine has no failures: there a rule absorbs each argument with a value, normalise all or none.

    >>> _, e, ask, chosen = list(conformance_cases(divergent=True))[DIVERGENT[4]]
    >>> e, normalise(e, ask, **chosen)
    (Meet(2, z, 2, x, y, 1, y, x, 0, y, y, Inverse(y), y, z), Meet(1, x, x, y, y, y, y, y, z, z, Inverse(y)))

Accepted differences of the rules from normalise, kept out of the cases: Scale(0, x) counts, symbolic counts combine, and false is not asked.

    >>> from exprcore.rewriting import rewrite
    >>> from engines.system import rule_holds, system_of
    >>> join, meet, scale, inverse, Term, Count, x = abstract("Join", "Meet", "Scale", "Inverse", "Term", "Count", "x")
    >>> rules = system_of(join, meet).rules
    >>> normalise(join(scale(0, x), x)), system_of(join).in_order(rewrite(join(scale(0, x), x), rules))
    (x, Scale(1, x))
    >>> normalise(join(x, scale(Count("n"), x))), rewrite(join(x, scale(Count("n"), x)), rules)
    (Join(x, Scale(n, x)), Scale(CountPlus(1, n), x))
    >>> absorbing = [r for r in rules if r.name == "meet_absorbing"][0]
    >>> normalise(meet(inverse(Term(0)), 1), lambda c: True), rule_holds(absorbing, {absorbing.variables[0]: inverse(Term(0))}, lambda c: True)
    (1, False)
    >>> join, meet, scale, x, y = abstract("Join", "Meet", "Scale", "x", "y")
    >>> join(x, scale(2, x), 0), meet(x, x, 1, y), scale(2, scale(3, y))
    (Join(x, Scale(2, x), 0), Meet(x, x, 1, y), Scale(2, Scale(3, y)))
    >>> import random
    >>> [random_expression(random.Random(1), 7, shape, abstract("x", "y")) for shape in SHAPES]
    [Join(x, y, y, x, x, 3), Join(Meet(Meet(x, y), x), y), Join(Scale(2, y), Meet(y, x))]
"""

from __future__ import annotations

import math
import random

from exprcore.assumptions import BoolKind, declare_function, false, true
from exprcore.core import FunctionKind, Lambda, Many, declare_kind

from exprcore.normalising import declare_properties, normalise

from .system import reduced

__all__ = ["DIVERGENT", "SELECTIONS", "SHAPES", "abstract", "conformance_cases", "engine_failures", "random_expression", "selection"]

_declared = {}
_AC = ["is_associative", "is_commutative"]
SELECTIONS = {
    "ac": {"only_properties": _AC},
    "identity": {"only_properties": [*_AC, "identity_element"]},
    "absorbing": {"only_properties": [*_AC, "absorbing_element"]},
    "idempotent": {"only_properties": [*_AC, ("repetition", "Meet")]},
    "repetition": {"only_properties": [*_AC, ("repetition", "Join")]},
    "applied_twice": {"only_properties": [*_AC, "applied_twice"]},
    "all": {},
}
SHAPES = ("wide", "chain", "tree")
DIVERGENT = (1, 7, 65, 85, 109, 134, 276)


def _declare():
    Term = declare_kind("Term", literals=int)
    Count = declare_kind("Count", literals=int)
    m, n, t = Count("m"), Count("n"), Term("t")
    plus = declare_function("CountPlus", Many(Count), returns=Count, domain=true, evaluate=lambda *a: Count(sum(c.value for c in a)))
    times = declare_function("CountTimes", Many(Count), returns=Count, domain=true, evaluate=lambda *a: Count(math.prod(c.value for c in a)))
    declare_properties(plus, is_associative=True, is_commutative=True, identity_element=0)
    declare_properties(times, is_associative=True, is_commutative=True, identity_element=1)
    scale = declare_function("Scale", m, t, returns=Term, domain=true, evaluate=lambda c, u: Term(c.value * u.value))
    declare_properties(scale, applied_twice={scale(m, scale(n, t)): scale(times(m, n), t)})
    join = declare_function("Join", Many(Term), returns=Term, domain=true, evaluate=lambda *a: Term(sum(u.value for u in a)))
    declare_properties(join, is_associative=True, is_commutative=True, identity_element=0, repetition=Lambda((m, t), scale(m, t)))
    meet = declare_function("Meet", Many(Term), returns=Term, domain=true, evaluate=lambda *a: Term(math.gcd(*(u.value for u in a))))
    declare_properties(meet, is_associative=True, is_commutative=True, is_idempotent=True, identity_element=0, absorbing_element=1)
    nonzero = declare_function("Nonzero", t, returns=BoolKind, domain=true, evaluate=lambda u: true if u.value else false)
    inverse = declare_function("Inverse", t, returns=Term, domain=nonzero(t))
    flip = declare_function("Flip", t, returns=Term, domain=true)
    declare_properties(flip, applied_twice={flip(flip(t)): t}, applied_twice_when=nonzero(t))
    _declared.update(
        Term=Term, Count=Count, Join=join, Meet=meet, Scale=scale, Nonzero=nonzero, Inverse=inverse, Flip=flip,
        CountPlus=plus, CountTimes=times, n=Count("n"),
    )


def abstract(*names):
    if not _declared:
        _declare()
    return tuple(_declared[name] if name in _declared else _declared["Term"](name) for name in names)


def selection(name):
    if not _declared:
        _declare()
    chosen = SELECTIONS[name].get("only_properties")
    if chosen is None:
        return {}
    return {"only_properties": [(item[0], _declared[item[1]]) if isinstance(item, tuple) else item for item in chosen]}


def random_expression(rng, size, shape, symbols, partial=False):
    join, meet, scale, inverse, Term, Count = abstract("Join", "Meet", "Scale", "Inverse", "Term", "Count")

    def leaf():
        e = rng.choice(symbols) if rng.random() < 0.8 else Term(rng.randrange(4))
        return inverse(e) if partial and rng.random() < 0.1 else e

    def tree(size):
        if size == 1:
            return leaf()
        if size == 4:
            return rng.choice((join, meet))(leaf(), leaf(), leaf())
        f = rng.choice((join, meet, scale))
        if f is scale:
            return scale(Count(rng.randrange(2, 4)), tree(size - 2))
        half = (size - 1) // 2
        rest = size - 1 - half
        half, rest = (1, rest + 1) if half == 2 else (half, rest)
        half, rest = (half + 1, 1) if rest == 2 else (half, rest)
        return f(tree(half), tree(rest))

    if shape == "wide":
        return rng.choice((join, meet))(*(leaf() for _ in range(size - 1)))
    if shape == "chain":
        e, left = (rng.choice((join, meet))(leaf(), leaf(), leaf()), size - 4) if size % 2 == 0 else (leaf(), size - 1)
        for _ in range(left // 2):
            f = rng.choice((join, meet, scale))
            e = scale(Count(rng.randrange(2, 4)), e) if f is scale else f(e, leaf())
        return e
    return tree(size)


def _asks():
    nonzero, x = abstract("Nonzero", "x")
    return {
        "no ask": None, "ask True": lambda condition: True,
        "ask Nonzero(x)": lambda condition: True if condition == nonzero(x) else None, "ask False": lambda condition: False,
    }


def _chosen():
    join, meet, scale, flip, inverse, plus, times, n, x, y, z, Term, Count = abstract(
        "Join", "Meet", "Scale", "Flip", "Inverse", "CountPlus", "CountTimes", "n", "x", "y", "z", "Term", "Count",
    )
    g = FunctionKind((Term,), Term)("g")
    yield from ((e, {"outside": (inverse,)}) for e in (meet(inverse(x), 1), join(meet(inverse(z), 1), x), meet(flip(inverse(x)), 1)))
    yield from ((e, {}) for e in (meet(g(z), 1), meet(scale(2, inverse(x)), 1), join(Term(2**62), Term(2**62), x), scale(Count(2**40), Term(2**40))))
    yield from ((e, {}) for e in _chosen_inside(join, meet, scale, flip, inverse, plus, times, n, x, y, z, Term))


def _chosen_inside(join, meet, scale, flip, inverse, plus, times, n, x, y, z, Term):
    yield from (flip(flip(x)), flip(flip(z)), flip(flip(Term(0))), flip(flip(Term(2))), flip(flip(flip(x))), join(flip(flip(x)), x))
    yield from (meet(inverse(x), 1), meet(inverse(z), 1), join(inverse(x), inverse(x)), join(x, 0), meet(y, 0))
    yield from (join(x, y, x, y), join(scale(2, x), scale(3, x)), join(y, scale(2, y)), join(z, z, z, z), scale(2, scale(3, y)))
    yield from (meet(join(Term(2), Term(-1)), y), meet(x, meet(y, x)), scale(plus(n, 0), x), scale(times(n, 1), x))
    yield from (join(), meet(), join(x), meet(inverse(z)), scale(2, join()), Lambda((x,), join(x, 0)), Lambda((x,), meet(inverse(x), 1)))


def conformance_cases(seed=0, count=300, divergent=False):
    """Seeded random expressions, then chosen ones under each ask, each with its ask and chosen properties."""
    x, y, z = abstract("x", "y", "z")
    asks = _asks()
    rng = random.Random(seed)
    for i in range(count):
        chosen = rng.choice(list(SELECTIONS))
        shape, ask = rng.choice(SHAPES), rng.choice(list(asks)[:3])
        e = random_expression(rng, rng.randrange(3, 30), shape, (x, y, z), partial=True)
        if divergent or i not in DIVERGENT:
            yield f"{chosen}, {ask}: {e!r}", e, asks[ask], selection(chosen)
    for e, chosen in _chosen():
        for ask in asks:
            yield f"chosen, {ask}: {e!r}", e, asks[ask], chosen


def engine_failures(engine: type, cases=None) -> list:
    """The (case, expected, result) where reduced(engine, e, ask) is not normalise(e, ask); result may be an exception."""
    failures = []
    for name, e, ask, chosen in conformance_cases() if cases is None else cases:
        expected = normalise(e, ask, **{name: value for name, value in chosen.items() if name != "outside"})
        try:
            result = reduced(engine, e, ask, **chosen)
        except Exception as error:
            result = error
        if result != expected:
            failures.append((name, expected, result))
    return failures
