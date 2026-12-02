"""rule checks a rule and returns it.

    >>> from exprcore.rewriting import rule
    >>> from exprcore_logic import Not
    >>> from exprcore_numbers import BoolKind, Ne, NumberKind
    >>> a, p = NumberKind("a"), BoolKind("p")
    >>> r = rule(a / a, 1, when=Ne(a, 0))
    >>> r
    Rule(Mul(a, Pow(a, -1)), 1, when=Ne(a, 0))

A Rule keeps its pattern, replacement, condition and name.

    >>> r.pattern, r.replacement, r.condition, r.name
    (Mul(a, Pow(a, -1)), 1, Ne(a, 0), None)

The variable a is erased because it is not in the replacement.

    >>> r.variables, r.erased
    ((a,), (a,))

A rule can have a name.

    >>> rule(Not(Not(p)), p, name="double negation")
    Rule(Not(Not(p)), p, name='double negation')

Every symbol of the replacement must be in the pattern.

    >>> rule(a + 0, a + NumberKind("b"))
    Traceback (most recent call last):
        ...
    ValueError: every symbol of a rule must appear in its pattern, but b is in the replacement only

"""

from exprcore.assumptions import BoolKind
from exprcore.core import Expr, Kind, Many, is_lambda

__all__ = ["Rule", "flat", "is_flat", "is_unordered", "rule", "rule_class", "unordered"]

_unordered = set()
_flat = set()


def _subexpressions(e):
    stack = [e]
    while stack:
        e = stack.pop()
        yield e
        if not e.is_atom:
            stack.extend(reversed((e.head, *e.args)))


def _symbols(e):
    symbols = []
    for sub in _subexpressions(e):
        if is_lambda(sub):
            raise ValueError(
                f"a rule cannot contain a Lambda yet, got {sub!r}: variables "
                f"bound by a lambda need a design that does not exist yet"
            )
        if sub.is_symbol and sub not in symbols:
            symbols.append(sub)
    return symbols


class Rule:
    __slots__ = ("condition", "erased", "name", "pattern", "replacement", "variables")

    def __init__(self, pattern, replacement, when=None, name=None):
        if not isinstance(pattern, Expr):
            raise TypeError(f"the pattern of a rule must be an expression, got {pattern!r}")
        if pattern.is_symbol:
            raise ValueError(
                f"the pattern of a rule cannot be a bare symbol, got {pattern!r}: "
                f"it would match every expression of its kind"
            )
        if not isinstance(replacement, Expr):
            literals = getattr(pattern.kind, "literals", None) or ()
            if type(replacement) not in literals:
                raise TypeError(
                    f"the replacement must be an expression or a literal of {pattern.kind!r}, "
                    f"got {type(replacement).__name__}: {replacement!r}"
                )
            replacement = pattern.kind(replacement)
        if replacement.kind is not pattern.kind:
            raise TypeError(
                f"the replacement must be of the pattern's kind {pattern.kind!r}, "
                f"got {replacement.kind!r}: {replacement!r}"
            )
        if when is not None and not (isinstance(when, Expr) and when.kind is BoolKind):
            raise TypeError(f"the condition of a rule must be a BoolKind expression, got {when!r}")
        if name is not None and not isinstance(name, str):
            raise TypeError(f"the name of a rule must be a str or None, got {name!r}")

        variables = _symbols(pattern)
        in_replacement = _symbols(replacement)
        in_condition = _symbols(when) if when is not None else []
        kinds = {}
        for symbol in variables + in_replacement + in_condition:
            kind = kinds.setdefault(symbol.name, symbol.kind)
            if kind is not symbol.kind:
                raise ValueError(
                    f"a rule cannot have two symbols named {symbol.name} of different "
                    f"kinds, got {kind!r} and {symbol.kind!r}"
                )
        for where, symbols in (("replacement", in_replacement), ("condition", in_condition)):
            for symbol in symbols:
                if symbol not in variables:
                    raise ValueError(
                        f"every symbol of a rule must appear in its pattern, "
                        f"but {symbol!r} is in the {where} only"
                    )

        set_ = object.__setattr__
        set_(self, "pattern", pattern)
        set_(self, "replacement", replacement)
        set_(self, "condition", when)
        set_(self, "name", name)
        set_(self, "variables", tuple(variables))
        set_(self, "erased", tuple(v for v in variables if v not in in_replacement))

    def __setattr__(self, attribute, value):
        raise AttributeError("a Rule cannot be changed")

    def __repr__(self):
        parts = [repr(self.pattern), repr(self.replacement)]
        if self.condition is not None:
            parts.append(f"when={self.condition!r}")
        if self.name is not None:
            parts.append(f"name={self.name!r}")
        return f"Rule({', '.join(parts)})"


def rule(pattern, replacement, when=None, name=None):
    return Rule(pattern, replacement, when=when, name=name)


def _is_declared_function(e):
    return isinstance(e, Expr) and e.is_constant and e.kind.inputs is not None


def _check_declared_function(caller, f):
    if not _is_declared_function(f):
        raise TypeError(f"{caller} expects a declared function, got {f!r}")


def unordered(f):
    _check_declared_function("unordered", f)
    positions = tuple(
        p.params[0] if isinstance(p, Kind) and p.family is Many else p for p in f.params
    )
    if not positions or not all(isinstance(p, Kind) for p in positions):
        raise ValueError(
            f"unordered needs a function whose arguments can be reordered, got {f!r} "
            f"declared with {f.params!r}"
        )
    if len(set(positions)) != 1:
        raise ValueError(
            f"unordered needs a function whose arguments all have one kind, got {f!r} "
            f"of kind {f.kind!r}"
        )
    if f in _unordered:
        raise ValueError(f"{f!r} is already recorded as unordered")
    _unordered.add(f)


def flat(f):
    _check_declared_function("flat", f)
    if f.kind.inputs != (Many(f.kind.output),):
        raise ValueError(
            f"flat needs a function taking any number of arguments of the kind it "
            f"returns, and no others, got {f!r} of kind {f.kind!r}"
        )
    if f in _flat:
        raise ValueError(f"{f!r} is already recorded as flat")
    _flat.add(f)


def is_unordered(f):
    _check_declared_function("is_unordered", f)
    return f in _unordered


def is_flat(f):
    _check_declared_function("is_flat", f)
    return f in _flat


def _has_a_fixed_shape(e):
    return not any(sub in _flat or sub in _unordered for sub in _subexpressions(e))


def rule_class(rule: Rule) -> str:
    """Name how the pattern of a rule is found in an expression.

    Parameters
    ==========

    rule : Rule
        A rule. Only rule.pattern is read.

    Returns
    =======

    str
        "fixed_shape" where no function F in the pattern has is_flat(F) or
        is_unordered(F). Two more are for a pattern F(first, second) where F has
        both and no function inside first or second has either: "one_argument"
        where one of the two is a symbol and the other is not a symbol and does
        not contain it, and "shared_variable" where each contains the same one
        symbol and no other symbol. "other" for every other pattern, which is
        found by search.

    >>> from exprcore.assumptions import false
    >>> from exprcore.rewriting import rule, rule_class
    >>> from exprcore_logic import And, Not
    >>> from exprcore_numbers import Add, BoolKind, Mul, NumberKind, Pow
    >>> x, a, b, p = NumberKind("x"), NumberKind("a"), NumberKind("b"), BoolKind("p")
    >>> rule_class(rule(Pow(Pow(x, a), b), Pow(x, Mul(a, b))))
    'fixed_shape'
    >>> rule_class(rule(Add(a, 0), a)), rule_class(rule(Mul(a, Pow(b, 0)), a))
    ('one_argument', 'one_argument')
    >>> rule_class(rule(Add(a, a), Mul(2, a))), rule_class(rule(And(p, Not(p)), false))
    ('shared_variable', 'shared_variable')

    Found by search: two symbols, Mul inside Add or Pow, a second symbol beside the shared one, a third argument.

    >>> searched = (Add(a, b), Add(a, Mul(-1, a)), Pow(Mul(a, b), 2), Mul(Pow(a, b), Pow(a, 2)), Add(a, b, 0))
    >>> {rule_class(rule(pattern, 0)) for pattern in searched}
    {'other'}
    """
    pattern = rule.pattern
    if _has_a_fixed_shape(pattern):
        return "fixed_shape"
    head, args = pattern.head, pattern.args
    if not (head in _flat and head in _unordered and len(args) == 2 and all(map(_has_a_fixed_shape, args))):
        return "other"
    first, second = (_symbols(arg) for arg in args)
    if first == second and len(first) == 1:
        return "shared_variable"
    if [arg.is_symbol for arg in args].count(True) == 1 and not set(first) & set(second):
        return "one_argument"
    return "other"
