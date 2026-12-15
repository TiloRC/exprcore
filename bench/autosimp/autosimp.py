"""autosimp is normalise with literals folded beside other arguments, then rewrite with RULES, until neither changes.

    >>> from exprcore_numbers import E, NumberKind, Pow, exp, log, sin
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> normalise(x + 1 + 2), normalise_folding(x + 1 + 2)
    (Add(1, 2, x), Add(3, x))
    >>> autosimp(Pow(E, x) * exp(0) + sin(0)), autosimp(x / x), autosimp(x / x, lambda condition: True)
    (exp(x), Mul(x, Pow(x, -1)), 1)
"""

from exprcore.assumptions import _holds, true
from exprcore.assumptions import domain_of
from exprcore.normalising._combining import _count_and_base, combine_arguments
from exprcore.normalising._traversal import bottom_up_every_node
from exprcore.normalising.normal_form import normalise
from exprcore.core import is_lambda
from exprcore.rewriting import rule
from exprcore.rewriting._matching import _apply, _flatten
from exprcore_logic import Or
from exprcore_numbers import E, I, Add, Gt, Mul, Ne, re, NumberKind, Pow, cos, exp, log, pi, sin
from exprcore_numbers._numbers import evaluate

a, b, c = NumberKind("a"), NumberKind("b"), NumberKind("c")
NEGATIVE_EXPONENTS = (-3, -2, -1)
POSITIVE_EXPONENTS = (2, 3, 4)


def _never(condition):
    return False


def _folded(head, args):
    literals = [arg for arg in args if arg.is_literal and arg.kind is NumberKind]
    if len(literals) < 2:
        return args
    value = evaluate(head, literals)
    if value is None:
        return args
    return [value, *(arg for arg in args if not (arg.is_literal and arg.kind is NumberKind))]


def _literal_count(e):
    return sum(1 for arg in e.args if arg.is_literal and arg.kind is NumberKind)


def _domains_the_copies_carry(args, walk):
    totals, carried = {}, {}
    for arg in args:
        count, base = _count_and_base(arg, Mul.properties.repetition)
        totals[base] = totals.get(base, 0) + count
        if count < 0:
            carried.setdefault(base, set()).add(walk(domain_of(arg)))
    return set().union(*(conditions for base, conditions in carried.items() if totals[base] < 0))


def normalise_folding(e, ask=None, own_domains=False):
    ask = ask or _never

    def at_node(head, args):
        literal = evaluate(head, args)
        if literal is not None:
            return literal
        if head == Add or head == Mul:
            args = _folded(head, args)
            if len(args) == 1:
                return args[0]
        local = holds
        if own_domains and head == Mul and NumberKind(0) not in args:
            carried = _domains_the_copies_carry(args, walk)
            if carried:
                def local(condition):
                    return holds(condition) or walk(condition) in carried
        result = combine_arguments(head, args, local, at_node)
        if not result.is_atom and result.head in (Add, Mul) and _literal_count(result) > 1:
            return at_node(result.head, list(result.args))
        return result

    walk = bottom_up_every_node(at_node)

    def holds(condition):
        return _holds(walk(condition), ask)

    return walk(e)


def _special_values():
    return [
        rule(exp(0), 1, name="exp_0"),
        rule(exp(1), E, name="exp_1"),
        rule(log(1), 0, name="log_1"),
        rule(log(E), 1, name="log_E"),
        rule(sin(0), 0, name="sin_0"),
        rule(cos(0), 1, name="cos_0"),
        rule(sin(pi), 0, name="sin_pi"),
        rule(cos(pi), -1, name="cos_pi"),
        rule(exp(Mul(I, pi)), -1, name="exp_I_pi"),
        rule(log(-1), Mul(I, pi), name="log_minus_1"),
        rule(Pow(I, 2), -1, name="I_squared"),
        rule(Pow(I, 3), Mul(-1, I), name="I_cubed"),
        rule(Pow(I, 4), 1, name="I_fourth"),
        rule(Pow(I, -1), Mul(-1, I), name="I_inverse"),
    ]


def _identities():
    return [
        rule(Pow(a, 1), a, name="pow_one"),
        rule(Pow(a, 0), 1, when=Ne(a, 0), name="pow_zero"),
        rule(Pow(1, a), 1, name="one_pow"),
        rule(Pow(E, a), exp(a), name="E_pow"),
        rule(exp(log(a)), a, when=Ne(a, 0), name="exp_log"),
        rule(sin(Mul(-1, a)), Mul(-1, sin(a)), name="sin_odd"),
        rule(cos(Mul(-1, a)), cos(a), name="cos_even"),
    ]


def _integer_powers():
    rules = []
    for n in NEGATIVE_EXPONENTS + POSITIVE_EXPONENTS:
        when = Or(Ne(a, 0), Gt(re(b), 0)) if n < 0 else None
        rules += [
            rule(Pow(Pow(a, b), n), Pow(a, Mul(b, n)), when=when, name=f"pow_pow_{n}"),
            rule(Pow(Mul(a, b), n), Mul(Pow(a, n), Pow(b, n)), name=f"pow_mul2_{n}"),
            rule(Pow(Mul(a, b, c), n), Mul(Pow(a, n), Pow(b, n), Pow(c, n)), name=f"pow_mul3_{n}"),
            rule(Pow(exp(a), n), exp(Mul(a, n)), name=f"pow_exp_{n}"),
        ]
    return rules


def _like_bases():
    return [
        rule(Mul(Pow(a, b), Pow(a, c)), Pow(a, Add(b, c)), when=Ne(a, 0), name="mul_pow_pow"),
        rule(Mul(a, Pow(a, b)), Pow(a, Add(b, 1)), when=Ne(a, 0), name="mul_base_pow"),
    ]


RULES = _special_values() + _identities() + _integer_powers()
SEARCH_RULES_SYMPY_DOES_NOT_APPLY = _like_bases()


def _rule_ask(ask):
    def rule_ask(condition):
        return normalise(condition) == true or ask(condition)
    return rule_ask


def _by_head(rules):
    index = {}
    for r in rules:
        index.setdefault(r.pattern.head, []).append(r)
    return {head: tuple(group) for head, group in index.items()}


def rewrite_indexed(e, index, ask):
    if e.is_atom or is_lambda(e):
        return e
    head = rewrite_indexed(e.head, index, ask)
    args = tuple(rewrite_indexed(arg, index, ask) for arg in e.args)
    if head != e.head or args != e.args:
        e = head(*args)
    flat_e = _flatten(e)
    for r in index.get(flat_e.head, ()):
        result = _apply(r, flat_e, ask)
        if result is not None and result != flat_e:
            return rewrite_indexed(result, index, ask)
    return e


RULE_INDEX = _by_head(RULES)


def autosimp(e, ask=None, rules=RULES, own_domains=False, procedures=(), steps=20, indexed=False):
    ask = ask or _never
    rule_ask = _rule_ask(ask)
    if indexed:
        index = RULE_INDEX if rules is RULES else _by_head(rules)
        rewrite = lambda e, rules, ask: rewrite_indexed(e, index, ask)
    else:
        from exprcore.rewriting import rewrite

    def simplify(e):
        return normalise_folding(e, ask, own_domains)

    e = simplify(e)
    for _ in range(steps):
        rewritten = rewrite(e, rules, rule_ask) if rules else e
        for procedure in procedures:
            rewritten = procedure(rewritten)
        if rewritten == e:
            return e
        e = simplify(rewritten)
    return e
