import contextlib
import io
import re
import sys
from pathlib import Path

import pytest

LEAN = Path(__file__).resolve().parent
PATH = LEAN / "Exprcore" / "TestClaims.lean"
PYTEST_ARGUMENTS = [str(LEAN.parent / "tests"), "-m", "proved_in_lean", "-q", "-p", "no:cacheprovider"]

HEADER = "import Exprcore.Equal\n\nnamespace Exprcore.TestClaims\n\n"
FOOTER = "end Exprcore.TestClaims\n"
GENERAL_TACTIC = " by\n  exprcore_equal"


def name_of(statement):
    return statement.split()[1]


def declarations(text):
    """The statement and the proof of each theorem of TestClaims.lean, by name.

    >>> declarations(HEADER + "theorem t.a_1 (x : ℂ) :\\n    some x = some x := by\\n  rfl\\n\\n" + FOOTER)
    {'t.a_1': ('theorem t.a_1 (x : ℂ) :\\n    some x = some x', ' by\\n  rfl')}
    """
    found = {}
    for block in re.split(r"^(?=theorem )", text[len(HEADER):len(text) - len(FOOTER)], flags=re.M):
        statement, separator, proof = block.partition(" :=")
        if separator:
            found[name_of(statement)] = (statement, proof.rstrip())
    return found


def render(statements, text):
    """TestClaims.lean with one theorem for each statement, keeping the proofs that text has.

    >>> old = render(["theorem t.a_1 :\\n    A", "theorem t.b_1 :\\n    B"], "").replace("exprcore_equal", "simp")
    >>> print(render(["theorem t.a_1 :\\n    A'", "theorem t.c_1 :\\n    C"], old), end="")
    import Exprcore.Equal
    <BLANKLINE>
    namespace Exprcore.TestClaims
    <BLANKLINE>
    theorem t.a_1 :
        A' := by
      simp
    <BLANKLINE>
    theorem t.c_1 :
        C := by
      exprcore_equal
    <BLANKLINE>
    end Exprcore.TestClaims
    """
    names = [name_of(statement) for statement in statements]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"two claims have the same name: {', '.join(duplicates)}")
    proofs = declarations(text)
    return HEADER + "".join(
        f"{statement} :={proofs.get(name, (None, GENERAL_TACTIC))[1]}\n\n"
        for name, statement in zip(names, statements)
    ) + FOOTER


class _Recorder:
    def __init__(self):
        self.statements = []

    def pytest_runtest_logreport(self, report):
        if report.when == "teardown":
            self.statements += [value for key, value in report.user_properties if key == "lean_claim"]


def recorded_statements():
    recorder = _Recorder()
    with contextlib.redirect_stdout(io.StringIO()):
        pytest.main([*PYTEST_ARGUMENTS, "--no-lean-proof-required"], plugins=[recorder])
    return recorder.statements


def main():
    old = PATH.read_text(encoding="utf-8") if PATH.exists() else ""
    new = render(recorded_statements(), old)
    if "--check" in sys.argv:
        stale = sorted(set(declarations(old)) - set(declarations(new)))
        sys.exit(f"{PATH} is out of date: run python {Path(__file__).name}. No marked test claims: {stale}" if new != old else 0)
    PATH.write_text(new, encoding="utf-8")
    print(f"wrote {PATH}: {len(declarations(new))} theorems, {len(set(declarations(new)) - set(declarations(old)))} new")
    sys.exit(pytest.main(PYTEST_ARGUMENTS))


if __name__ == "__main__":
    main()
