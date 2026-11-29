An early prototype of a symbolic manipulation core for computer algebra in Python. Declare the functions of a new mathematical object and their properties, such as associativity, and correct simplification follows. Functions declare where they are defined, so nothing that might be undefined is simplified away.

## Where this is heading

The example below illustrates the direction the project is taking. **It may not run as written**: parts of it are not implemented yet (see [issue 98](https://github.com/tilorc-bot/exprcore/issues/98)), and names may change.

It declares the symmetries of a square, a dihedral group, as a new mathematical object. An element is some number of quarter turns, then maybe a flip.

```python
from typing import NamedTuple

from exprcore import declare_function, declare_kind, set_operator
from exprcore.logic import true
from exprcore.normalising import normalise
from exprcore.properties import declare_properties
from exprcore_numbers import NumberKind


class Element(NamedTuple):
    rotations: int
    flipped: bool


def element(rotations, flipped):
    return Element(rotations % 4, bool(flipped))


DihedralKind = declare_kind("DihedralKind", literals=(Element,))
identity = DihedralKind(element(0, False))
r = DihedralKind(element(1, False))
s = DihedralKind(element(0, True))


def composed(first, second):
    first, second = first.value, second.value
    turn = -second.rotations if first.flipped else second.rotations
    return element(first.rotations + turn, first.flipped ^ second.flipped)


Compose = declare_function(
    "Compose", DihedralKind, DihedralKind, returns=DihedralKind, domain=true,
    evaluate_ground=composed,
)
Inverse = declare_function("Inverse", DihedralKind, returns=DihedralKind, domain=true)
Power = declare_function("Power", DihedralKind, NumberKind, returns=DihedralKind, domain=true)
set_operator(DihedralKind, "*", Compose)
set_operator(DihedralKind, "**", Power)

declare_properties(
    Compose,
    is_associative=True,
    identity_element=identity,
    inverse_function=Inverse,
    power_function=Power,
    copies_that_make_the_identity=4,
)
```

The author wrote how two elements compose, and declared which function inverts and which repeats. Everything below would follow from that, with `x` and `y` standing for any elements:

```python
x, y = DihedralKind("x"), DihedralKind("y")

r * s                        # nothing is simplified until you ask: Compose(r, s)
normalise(r * r * s)         # the element with two quarter turns and a flip
normalise(s * r) == normalise(r * s)   # False: the order matters
normalise(r * s * x)         # Compose(rs, x): neighbouring elements are combined
normalise(r * x * s)         # unchanged: x is between them
normalise(x * Inverse(x))    # identity
normalise(x * x * x)         # Inverse(x): four copies of anything are the identity
normalise(Inverse(x * y))    # Compose(Inverse(y), Inverse(x))
normalise(r ** 3)            # worked out from composed, with no evaluator for Power
```
