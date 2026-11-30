"""A kind declared with convert={int: complex} calls complex on an int wherever the kind is given an int.

    >>> Gaussian = declare_kind("Gaussian", literals=complex, convert={int: complex})
    >>> Gaussian(3), Gaussian(2j)
    ((3+0j), 2j)

normalise adds counts with their own +, assumed to commute and associate, and writes 0 and 1 as convert says.

    >>> from exprcore import Lambda, declare_function
    >>> from exprcore.logic import true
    >>> from exprcore.normalising import normalise
    >>> from exprcore.properties import declare_properties
    >>> z, count = Gaussian("z"), Gaussian("count")
    >>> Turn = declare_function("Turn", count, z, returns=Gaussian, domain=true)
    >>> Sum = declare_function("Sum", Many(Gaussian), returns=Gaussian, domain=true)
    >>> declare_properties(Sum, is_associative=True, repetition=Lambda((count, z), Turn(count, z)))
    >>> normalise(Sum(z, Turn(1j, z))), normalise(Sum(Turn(1j, z), Turn(-1j, z), z))
    (Turn((1+1j), z), z)
"""

from ._core import Many, declare_kind

__all__ = ["BoolKind", "Many"]

BoolKind = declare_kind("BoolKind")
