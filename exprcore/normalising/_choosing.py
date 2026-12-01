"""
    >>> from exprcore_numbers import Add, Mul
    >>> choice = _choice(only_properties=[("repetition", Add), "is_associative"])
    >>> choice.properties_of(Add)
    Properties(is_associative=True, repetition=Lambda(count, term, Mul(count, term)))
    >>> choice.properties_of(Mul)
    Properties(is_associative=True)
    >>> choice = _choice(without_functions=[Mul, (Add, "identity_element")])
    >>> choice.properties_of(Mul), choice.evaluates(Mul), choice.evaluates(Add)
    (Properties(), False, True)
    >>> choice.properties_of(Add)
    Properties(is_associative=True, is_commutative=True, repetition=Lambda(count, term, Mul(count, term)))
    >>> choice = _choice(only_properties=["is_associative", ("evaluate", Add)])
    >>> choice.properties_of(Add), choice.evaluates(Add), choice.evaluates(Mul)
    (Properties(is_associative=True), True, False)
    >>> choice = _choice(only_functions=[(Add, "evaluate"), Mul])
    >>> choice.properties_of(Add), choice.evaluates(Add), choice.evaluates(Mul)
    (Properties(), True, True)
    >>> _choice() is None
    True
"""

from __future__ import annotations

from typing import Callable, NamedTuple

from exprcore.assumptions import _has_evaluator
from exprcore.core import Expr

from ._properties import Properties, _defaults

__all__ = []

_whole = None
_names = (*_defaults, "evaluate")
_missing = object()


class _Axis(NamedTuple):
    keep: bool
    items: dict

    def allows(self, key, inner) -> bool:
        narrowed = self.items.get(key, _missing)
        mentioned = narrowed is not _missing and (narrowed is _whole or inner in narrowed)
        return mentioned == self.keep


class _Choice(NamedTuple):
    properties: _Axis | None
    functions: _Axis | None
    chosen: dict

    def allows(self, function: Expr, name: str) -> bool:
        return (self.properties is None or self.properties.allows(name, function)) and (
            self.functions is None or self.functions.allows(function, name)
        )

    def properties_of(self, function: Expr) -> Properties:
        if function not in self.chosen:
            declared = {name: value for name, value in function.properties if self.allows(function, name)}
            self.chosen[function] = Properties(declared)
        return self.chosen[function]

    def evaluates(self, function: Expr) -> bool:
        return self.allows(function, "evaluate")


def _choice(
    only_properties=None, without_properties=None, only_functions=None, without_functions=None,
) -> _Choice | None:
    """
    >>> from exprcore_numbers import Add, Pow, log
    >>> _choice(only_properties=["is_associative"], without_properties=["repetition"])
    Traceback (most recent call last):
        ...
    ValueError: give only_properties or without_properties, not both
    >>> _choice(only_properties=["associative"])
    Traceback (most recent call last):
        ...
    ValueError: 'associative' is not a property or evaluate: the names are is_associative, is_commutative, identity_element, absorbing_element, repetition, evaluate
    >>> _choice(without_functions=[(Add, "absorbing_element")])
    Traceback (most recent call last):
        ...
    ValueError: Add does not declare absorbing_element
    >>> _choice(only_properties=[("repetition", Pow)])
    Traceback (most recent call last):
        ...
    ValueError: Pow does not declare repetition
    >>> _choice(without_properties=[("evaluate", log)])
    Traceback (most recent call last):
        ...
    ValueError: log does not declare evaluate
    """
    properties = _axis("properties", only_properties, without_properties, _property_item)
    functions = _axis("functions", only_functions, without_functions, _function_item)
    if properties is None and functions is None:
        return None
    return _Choice(properties, functions, {})


def _axis(name: str, only, without, item: Callable) -> _Axis | None:
    if only is not None and without is not None:
        raise ValueError(f"give only_{name} or without_{name}, not both")
    if only is None and without is None:
        return None
    items = {}
    for key, narrowed in map(item, only if only is not None else without):
        before = items.get(key, frozenset())
        items[key] = _whole if narrowed is _whole or before is _whole else before | narrowed
    return _Axis(only is not None, items)


def _property_item(item) -> tuple[str, frozenset | None]:
    name, *functions = (item,) if isinstance(item, str) else item
    _check_property_name(name)
    for function in functions:
        _check_declared(function, name)
    return name, frozenset(functions) if functions else _whole


def _function_item(item) -> tuple[Expr, frozenset | None]:
    function, *names = item if isinstance(item, tuple) else (item,)
    for name in names:
        _check_property_name(name)
        _check_declared(function, name)
    return function, frozenset(names) if names else _whole


def _check_property_name(name) -> None:
    if name not in _names:
        raise ValueError(f"{name!r} is not a property or evaluate: the names are {', '.join(_names)}")


def _check_declared(function: Expr, name: str) -> None:
    if not (_has_evaluator(function) if name == "evaluate" else name in dict(function.properties)):
        raise ValueError(f"{function!r} does not declare {name}")
