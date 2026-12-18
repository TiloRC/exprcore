An early prototype of a symbolic manipulation core for computer algebra in Python. Declare the functions of a new mathematical object and their properties, such as associativity, and correct simplification follows. Functions declare where they are defined, so nothing that might be undefined is simplified away.

### Where this is heading

The example below illustrates the direction the project is taking. It doesn't run as written (at least of the time of writing this). I figured the dihedral group would make a good example since it's simple yet interesting and beyond what is within the scope of what SymPy does (to demonstrate the aim to make it easy to implement a wide variety of mathematical objects). 

```python
from typing import NamedTuple

from exprcore.assumptions import declare_function, true
from exprcore.core import declare_kind, declare_literal, literal_constant, set_operator, symbols
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind


class Element(NamedTuple):
    rotations: int
    flipped: bool

    def __repr__(self):
        turned = {0: "", 1: "r"}.get(self.rotations, f"r^{self.rotations}")
        return turned + "s" * self.flipped or "1"


def element(rotations, flipped):
    return Element(rotations % 4, bool(flipped))


DihedralKind = declare_kind("DihedralKind")
declare_literal(Element, kind=DihedralKind)
identity = literal_constant(element(0, False), DihedralKind)
r, s = literal_constant(element(1, False), DihedralKind), literal_constant(element(0, True), DihedralKind)


def composed(first, second):
    first, second = first.value, second.value
    turn = -second.rotations if first.flipped else second.rotations
    return DihedralKind(element(first.rotations + turn, first.flipped ^ second.flipped))


Compose = declare_function(
    "Compose", DihedralKind, DihedralKind, returns=DihedralKind, domain=true,
    evaluate_ground=composed,
)
Inverse = declare_function("Inverse", DihedralKind, returns=DihedralKind, domain=true)
Power = declare_function("Power", DihedralKind, NumberKind, returns=DihedralKind, domain=true)
set_operator(Compose, "*")
set_operator(Power, "**")

declare_properties(
    Compose,
    is_associative=True,
    identity_element=identity,
    inverse_function=Inverse,
    power_function=Power,
    copies_that_make_the_identity=4,
)
```

With that declared, these simplifications would follow. `x` and `y` stand for any elements.

```python
>>> x, y = symbols("x y", DihedralKind)

>>> r * s
Compose(r, s)
>>> normalise(r * s)
rs
>>> normalise(s * r)
r^3s

>>> normalise(r * s * x)
Compose(rs, x)
>>> normalise(r * x * s)
Compose(r, x, s)

>>> normalise(x * Inverse(x))
1
>>> normalise(Inverse(x * y))
Compose(Inverse(y), Inverse(x))
>>> normalise(x * x * x)
Inverse(x)
>>> normalise(r ** literal_constant(3, NumberKind))
r^3
```

Nothing is simplified until `normalise` is called. Elements next to each other are combined, and the order matters, so `r` and `s` on either side of `x` stay where they are. The last four results come from the declared properties alone: nothing was written for `Inverse` or `Power` beyond naming them.
