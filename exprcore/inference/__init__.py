"""An engine given assumptions makes a session, and a session answers True, False or None about an expression.

    >>> from exprcore.inference import BackwardChaining, Lookup, implies
    >>> from exprcore_logic import Not
    >>> from exprcore_numbers import Gt, Le, Ne, NumberKind, accept_plain_values, symbols
    >>> accept_plain_values(NumberKind)
    >>> a, b, x, y, z = symbols("a b x y z", NumberKind)

Lookup answers True for the assumptions themselves, and None means that it cannot tell.

    >>> session = Lookup().assume([Gt(x, 0), Not(Gt(y, 0))])
    >>> session.ask(Gt(x, 0)), session.ask(Ne(x, 0)), session.ask(Gt(y, 0))
    (True, None, None)

An engine answers False only if it is given the function that negates.

    >>> session = Lookup(negation=Not).assume([Gt(x, 0), Not(Gt(y, 0))])
    >>> session.ask(Gt(y, 0)), session.ask(Not(Gt(x, 0))), session.ask(Ne(x, 0))
    (False, False, None)

BackwardChaining also uses rules, in which every symbol stands for any expression of its kind.

    >>> positive = implies([Gt(a, 0)], Ne(a, 0))
    >>> total = implies([Gt(a, 0), Gt(b, 0)], Gt(a + b, 0))
    >>> opposite = implies([Gt(a, b)], Not(Le(a, b)))
    >>> engine = BackwardChaining([positive, total, opposite], negation=Not)
    >>> session = engine.assume([Gt(x, 0), Gt(y, 0)])
    >>> session.ask(Ne(x + y, 0)), session.ask(Le(x, 0)), session.ask(Gt(x, y))
    (True, False, None)

It knows only what the rules say, and it compares expressions as they are written.

    >>> session.ask(Gt(x + y + 1, 0)), session.ask(Ne(0, x))
    (None, None)

Assuming more makes a new session and leaves the old one as it was.

    >>> inner = session.assume([Gt(z, 0)])
    >>> inner.ask(Gt(x + z, 0)), session.ask(Gt(x + z, 0))
    (True, None)

The ask of a session is what rewrite takes as its ask.

    >>> from exprcore.rewriting import rewrite, rule
    >>> cancel = rule(a / a, 1, when=Ne(a, 0))
    >>> rewrite(x / x, [cancel], ask=session.ask), rewrite(z / z, [cancel], ask=session.ask)
    (1, Mul(z, Pow(z, -1)))

The limits bound the rules in a row and the work for one question, and past a limit the answer is None.

    >>> [BackwardChaining([positive, total], max_depth=n).assume([Gt(x, 0), Gt(y, 0)]).ask(Ne(x + y, 0)) for n in (1, 2)]
    [None, True]
    >>> BackwardChaining([positive], max_steps=1).assume([Gt(x, 0)]).ask(Ne(x, 0))
"""

from exprcore.core import _BackwardChaining as BackwardChaining
from exprcore.core import _Implication
from exprcore.core import _Lookup as Lookup

__all__ = ["BackwardChaining", "Lookup", "implies"]


def implies(premises, conclusion):
    """Make a rule for BackwardChaining: the conclusion holds where every premise does.

    Parameters
    ==========

    premises : list of expression
        What has to hold. If the list is empty, the conclusion always holds.
    conclusion : expression
        What then holds. Each symbol in the rule stands for any expression of
        its kind, the same one throughout the rule, even a symbol that is
        also in the assumptions. A Lambda in a premise or in the conclusion
        raises ValueError.

    Returns
    =======

    Implication
        To put in the list of rules given to BackwardChaining. rewrite does
        not take it.

    >>> from exprcore_numbers import Gt, Ne, NumberKind, accept_plain_values, symbols
    >>> accept_plain_values(NumberKind)
    >>> x, y = symbols("x y", NumberKind)
    >>> positive = implies([Gt(x, 0)], Ne(x, 0))
    >>> session = BackwardChaining([positive]).assume([Gt(y, 0)])
    >>> session.ask(Ne(y, 0)), session.ask(Ne(x, 0))
    (True, None)
    """
    return _Implication(premises, conclusion)
