from fractions import Fraction
from pathlib import Path

import exprcore_numbers as nr
from exprcore.essentials.booleans import false, true
from exprcore_logic import And, Not, Or
from exprcore_numbers.calculus import Derivative, NumberFunction
from exprcore_numbers.lean import to_lean_example

PATH = Path(__file__).resolve().parent / "Exprcore" / "PrinterExamples.lean"

HEADER = """\
import Exprcore.Calculus
import Exprcore.Facts
import Exprcore.Logic
"""

nr.accept_plain_values(nr.NumberKind)
x, y = nr.symbols("x y", nr.NumberKind)
p, q = nr.symbols("p q", nr.BoolKind)
f = nr.symbol("f", NumberFunction)

EXAMPLES = [
    x - y,
    x / 2,
    x * Fraction(-1, 2) + Fraction(3, 4),
    nr.Pow(nr.E, nr.I * nr.pi) + nr.log(nr.sin(x) + nr.cos(y) * nr.tan(x)),
    nr.exp(nr.re(x)) ** -3,
    nr.Add() * nr.Mul(),
    And(nr.Eq(x, 0), Or(p, Not(q)), nr.Ne(x, y), true),
    Or(x < y, x <= y, x > y, x >= y, false),
    nr.Lambda(x, x * x),
    nr.Lambda(x, nr.sin(x))(y + 1),
    f(x) + Derivative(f)(y),
    Derivative(Derivative(nr.sin)),
    nr.Lambda(y, Derivative(nr.Lambda(x, x * y))(y)),
    nr.symbol("I", nr.NumberKind) * nr.I + nr.symbol("pi", nr.NumberKind) + nr.symbol("fun", nr.NumberKind)
    + nr.symbol("at", nr.NumberKind) + nr.symbol("x 1", nr.NumberKind) + nr.symbol("θ", nr.NumberKind),
    And(nr.symbol("true", nr.BoolKind), nr.symbol("Not", nr.BoolKind), true),
]


def render():
    body = "\n".join(to_lean_example(e) for e in EXAMPLES)
    return (
        f"{HEADER}\n"
        f"{body}\n\n"
        "section\nopen Exprcore\n\n"
        f"{body}\n\n"
        "end\n\n"
        "namespace Exprcore\n\n"
        f"{body}\n\n"
        "end Exprcore\n"
    )


if __name__ == "__main__":
    PATH.write_text(render(), encoding="utf-8")
    print(f"wrote {PATH}")
