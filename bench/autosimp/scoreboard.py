"""Score autosimp against SymPy's evaluated construction.

    >>> from exprcore_numbers import NumberKind, Pow
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> canonical(y + x) == canonical(x + y)
    True
    >>> extends_domain(Pow(x, -1) * x, NumberKind(1)), extends_domain(x + x, 2 * x)
    (True, False)
"""

import itertools
import json
import signal
import sys
import time
from functools import cmp_to_key

import sympy

from autosimp import autosimp, normalise_folding
from procedures import PROCEDURES
from corpus import build_exprcore, build_sympy, corpus, size
from exprcore.assumptions import domain_of, false, true
from exprcore.core import _compare_expressions
from exprcore.normalising.normal_form import normalise
from exprcore_logic import And, Not, Or
from exprcore_numbers import Add, Eq, Ge, Gt, Le, Lt, Mul, Ne, NumberKind, re
from translate import from_sympy, to_sympy

_key = cmp_to_key(_compare_expressions)
NUMERIC = {Ne: lambda a, b: a != b, Eq: lambda a, b: a == b, Gt: lambda a, b: a > b,
           Lt: lambda a, b: a < b, Ge: lambda a, b: a >= b, Le: lambda a, b: a <= b}


def canonical(e):
    if e.is_atom:
        return e
    args = [canonical(arg) for arg in e.args]
    if e.head in (Add, Mul):
        args.sort(key=_key)
    return e.head(*args)


def _symbols(e, found):
    if e.is_symbol:
        found.add(e)
    elif not e.is_atom:
        for arg in e.args:
            _symbols(arg, found)
    return found


def _substitute(e, values):
    if e.is_symbol:
        return values.get(e, e)
    if e.is_atom:
        return e
    return e.head(*(_substitute(arg, values) for arg in e.args))


def _number(e):
    value = complex(sympy.N(to_sympy(e, evaluate=True), 30))
    return complex(round(value.real, 12), round(value.imag, 12))


def _ground_truth(condition):
    if condition == true:
        return True
    if condition == false:
        return False
    head = condition.head
    if head == And:
        return all(_ground_truth(arg) for arg in condition.args)
    if head == Or:
        return any(_ground_truth(arg) for arg in condition.args)
    if head == Not:
        return not _ground_truth(condition.args[0])
    if head in NUMERIC:
        left, right = (_number(_without_re(arg)) for arg in condition.args)
        if head in (Ne, Eq):
            return NUMERIC[head](left, right)
        return NUMERIC[head](left.real, right.real)
    raise ValueError(f"cannot decide {condition!r}")


def _without_re(e):
    if e.is_atom:
        return e
    if e.head == re:
        return NumberKind(0) + _real_part(e.args[0])
    return e.head(*(_without_re(arg) for arg in e.args))


def _real_part(e):
    from fractions import Fraction
    value = _number(_without_re(e)).real
    return NumberKind(Fraction(value).limit_denominator(10**9))


def has_value(e):
    if e.is_atom:
        return True
    if not all(has_value(arg) for arg in e.args):
        return False
    try:
        return _ground_truth(domain_of(e))
    except (ZeroDivisionError, TypeError, ValueError, OverflowError):
        return False


POINT_VALUES = (0, 1, -1, -3, "I", "-I")


def _value(v):
    from exprcore_numbers import I
    return {"I": I, "-I": Mul(-1, I)}.get(v) if isinstance(v, str) else NumberKind(v)


def _total(e):
    if e.is_atom:
        return True
    return all(_total(arg) for arg in e.args) and normalise(domain_of(e)) == true


def extends_domain(before, after):
    if _total(before):
        return False
    symbols = sorted(_symbols(before, set()) | _symbols(after, set()), key=_key)
    for point in itertools.product(POINT_VALUES, repeat=len(symbols)):
        values = {s: _value(v) for s, v in zip(symbols, point)}
        if not has_value(_substitute(before, values)) and has_value(_substitute(after, values)):
            return True
    return False


def _always(condition):
    return True


LAYERS = {
    "normalise": lambda e, ask: normalise(e, ask),
    "folding": lambda e, ask: normalise_folding(e, ask),
    "rules": lambda e, ask: autosimp(e, ask),
    "own domains": lambda e, ask: autosimp(e, ask, own_domains=True),
}

UNSUPPORTED = (sympy.zoo, sympy.nan, sympy.oo, -sympy.oo)


def score_case(case, layers=LAYERS):
    recipe = case["recipe"]
    row = {"group": case["group"], "source": case["source"], "size": size(recipe)}
    reference = build_sympy(recipe)
    row["sympy"] = str(reference)
    if any(reference.has(u) for u in UNSUPPORTED):
        row["excluded"] = "SymPy gives an infinity or nan"
        return row
    try:
        target = canonical(from_sympy(reference))
    except ValueError as error:
        row["excluded"] = f"no translation: {error}"
        return row
    e = build_exprcore(recipe)
    row["outputs"] = {}
    row["match"] = {}
    for name, layer in layers.items():
        for ask_name, ask in (("none", None), ("true", _always)):
            result = canonical(layer(e, ask))
            row["outputs"][f"{name}/{ask_name}"] = repr(result)
            row["match"][f"{name}/{ask_name}"] = result == target
    row["target"] = repr(target)
    row["sympy_unsound"] = extends_domain(e, target)
    row["autosimp_unsound"] = extends_domain(e, autosimp(e, own_domains=True))
    if not row["match"]["own domains/true"]:
        row["fixed_by"] = [name for name, procedure in PROCEDURES.items()
                           if canonical(autosimp(e, _always, own_domains=True, procedures=(procedure,))) == target]
        if not row["fixed_by"]:
            together = canonical(autosimp(e, _always, own_domains=True, procedures=tuple(PROCEDURES.values())))
            row["fixed_by_all"] = together == target
            row["outputs"]["procedures/true"] = repr(together)
    return row


def _timeout(*_):
    raise TimeoutError


def main(out="results.json"):
    rows = []
    start = time.time()
    signal.signal(signal.SIGALRM, _timeout)
    for i, case in enumerate(corpus()):
        signal.alarm(20)
        try:
            rows.append(score_case(case))
        except TimeoutError:
            rows.append({"group": case["group"], "source": case["source"], "size": size(case["recipe"]),
                         "excluded": "scoring took over 20 seconds"})
        finally:
            signal.alarm(0)
        if i % 100 == 0:
            print(i, f"{time.time() - start:.1f}s", file=sys.stderr, flush=True)
    with open(out, "w") as f:
        json.dump(rows, f, indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:])
