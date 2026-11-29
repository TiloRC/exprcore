from pathlib import Path

from exprcore_numbers import Add, Mul
from exprcore_numbers.arithmetic_rules import rules
from exprcore_numbers.lean import to_lean_facts, to_lean_rule

PATH = Path(__file__).resolve().parent / "Nary" / "ArithmeticRules" / "Statements.lean"

HEADER = """\
import Nary.Calculus
import Nary.Facts
import Nary.Logic
"""


def render():
    declarations = [to_lean_rule(r) for r in rules]
    declarations += [d for f in (Add, Mul) for d in to_lean_facts(f)]
    names = [d.split("abbrev ", 1)[1].split()[0] for d in declarations]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise ValueError(f"two statements have the same name: {', '.join(duplicates)}")
    fields = "".join(f"\n  {name} : Statement.{name}" for name in names)
    return (
        f"{HEADER}\nnamespace Nary.ArithmeticRules.Statement\n\n"
        + "\n\n".join(declarations)
        + "\n\nend Nary.ArithmeticRules.Statement\n\nnamespace Nary.ArithmeticRules\n\n"
        f"structure Proved : Prop where{fields}\n\nend Nary.ArithmeticRules\n"
    )


if __name__ == "__main__":
    PATH.parent.mkdir(exist_ok=True)
    PATH.write_text(render(), encoding="utf-8")
    print(f"wrote {PATH}")
