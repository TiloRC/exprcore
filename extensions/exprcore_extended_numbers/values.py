"""
    >>> NonFinite.ComplexInfinity, NonFinite.ComplexInfinity.value
    (NonFinite.ComplexInfinity, 'zoo')
    >>> sorted(NonFinite, key=place), [value.value for value in NonFinite]
    ([NonFinite.Infinity, NonFinite.ComplexInfinity, NonFinite.NaN], ['oo', 'zoo', 'nan'])
"""

from enum import Enum

__all__ = ["NonFinite"]


class NonFinite(Enum):
    Infinity = "oo"
    ComplexInfinity = "zoo"
    NaN = "nan"

    def __repr__(self):
        return f"NonFinite.{self.name}"


def place(value):
    return list(NonFinite).index(value)


def printed(value):
    return value.value
