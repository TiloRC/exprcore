import doctest
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import exprcore_numbers as nr
import pytest
from exprcore_numbers.arithmetic_rules import rules
from exprcore_numbers.calculus import Derivative, Integral, NumberFunction
from exprcore_numbers.lean import to_lean, to_lean_claim, to_lean_example, to_lean_facts, to_lean_rule
from exprcore.logic import And, Not, true
from exprcore_matrices import Matrix, Trace
from exprcore.rules import rule

from conftest import require_proof, lean_claims

x, y = nr.NumberKind("x"), nr.NumberKind("y")
p = nr.BoolKind("p")
f = NumberFunction("f")


def test_to_lean():
    assert to_lean(nr.Pow(x, 2) * nr.pi) == "Exprcore.Mul [Exprcore.Pow (some x) (Exprcore.lit 2), Exprcore.pi]"
    assert to_lean(And(p, Not(x < 0), true)) == (
        "Exprcore.And [some p, Exprcore.Not (Exprcore.Lt (some x) (Exprcore.lit 0)), Exprcore.true]"
    )
    assert to_lean(Derivative(nr.Lambda(x, nr.sin(x)))(f(y))) == (
        "Exprcore.apply (Exprcore.Derivative (fun x => Exprcore.sin (some x))) (Exprcore.apply f (some y))"
    )
    assert to_lean(nr.NumberKind("I") + nr.NumberKind("fun")) == "Exprcore.Add [some I, some «fun»]"
    assert to_lean_example(f(x) * y + nr.sin(x)) == (
        "noncomputable example (x y : ℂ) (f : ℂ → Exprcore.Number) : Exprcore.Number := "
        "Exprcore.Add [Exprcore.Mul [Exprcore.apply f (some x), some y], Exprcore.sin (some x)]"
    )
    assert to_lean_example(nr.Lambda(x, x * y)) == (
        "noncomputable example (y : ℂ) : ℂ → Exprcore.Number := fun x => Exprcore.Mul [some x, some y]"
    )


def test_refused():
    with pytest.raises(ValueError, match="^Integral has no Lean definition"):
        to_lean(Integral(nr.sin, 0, x))
    with pytest.raises(ValueError, match="^Trace has no Lean definition"):
        to_lean(Trace(Matrix("A")) + 1)
    other_sin = nr.declare_function("sin", nr.NumberKind, returns=nr.NumberKind, domain=true)
    with pytest.raises(ValueError, match="^sin has no Lean definition"):
        to_lean(other_sin(x))
    with pytest.raises(ValueError, match="only a Lambda of one NumberKind variable"):
        to_lean(nr.Lambda((x, y), x * y))
    with pytest.raises(ValueError, match="two free symbols are named x"):
        to_lean_example(And(nr.BoolKind("x"), x < 1))
    with pytest.raises(ValueError, match="a symbol named some cannot be written in Lean"):
        to_lean(nr.NumberKind("some"))


def test_to_lean_rule():
    by_name = {r.name: r for r in rules}
    assert to_lean_rule(by_name["add_identity"]) == (
        "abbrev add_identity : Prop :=\n  ∀ (a : Exprcore.Number), Exprcore.Add [a, Exprcore.lit 0] = a"
    )
    assert to_lean_rule(by_name["mul_absorbing"]) == (
        "abbrev mul_absorbing : Prop :=\n"
        "  ∀ (a : Exprcore.Number), a ≠ none → Exprcore.Mul [a, Exprcore.lit 0] = Exprcore.lit 0"
    )
    assert to_lean_rule(by_name["exp_log"]) == (
        "abbrev exp_log : Prop :=\n"
        "  ∀ (a : Exprcore.Number), Exprcore.Holds (Exprcore.Ne a (Exprcore.lit 0)) → Exprcore.exp (Exprcore.log a) = a"
    )
    assert to_lean_rule(rule(f(x) * 0, 0, name="wrong")) == (
        "abbrev wrong : Prop :=\n  ∀ (x : Exprcore.Number) (f : Exprcore.NumberFunction), "
        "x ≠ none → Exprcore.Mul [Exprcore.apply f x, Exprcore.lit 0] = Exprcore.lit 0"
    )


def test_to_lean_rule_refused():
    with pytest.raises(ValueError, match="has no name"):
        to_lean_rule(rule(x + 0, x))
    with pytest.raises(ValueError, match="the name must be a plain identifier"):
        to_lean_rule(rule(x + 0, x, name="add zero"))


def test_generated_lean_file_is_current():
    script = Path(__file__).resolve().parents[1] / "lean" / "generate_rules.py"
    spec = importlib.util.spec_from_file_location("generate_rules", script)
    generate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generate)
    assert generate.PATH.read_text(encoding="utf-8") == generate.render(), (
        "lean/Exprcore/ArithmeticRules/Statements.lean is out of date: run "
        ".venv/bin/python lean/generate_rules.py, then prove any new statement"
    )


LEAN = Path(__file__).resolve().parents[1] / "lean"


def test_names_that_are_quoted_or_refused():
    assert to_lean(nr.NumberKind("θ")) == "some «θ»"
    for name in ("", "none", "Exprcore", "a»"):
        with pytest.raises(ValueError):
            to_lean(nr.NumberKind(name))
    with pytest.raises(ValueError):
        to_lean(nr.Lambda(x, NumberFunction("x")(y)))
    with pytest.raises(ValueError):
        to_lean_rule(rule(x + 0, x, name="fun"))


def test_facts_are_refused_for_a_function_that_does_not_take_a_list():
    for function in (nr.Pow, Integral):
        with pytest.raises(ValueError):
            to_lean_facts(function)


def test_no_proof_is_left_as_sorry():
    assert not [path.name for path in LEAN.joinpath("Exprcore").rglob("*.lean") if "sorry" in path.read_text(encoding="utf-8")]


def test_mathlib_is_the_version_of_the_lean_toolchain():
    version = LEAN.joinpath("lean-toolchain").read_text(encoding="utf-8").strip().split(":")[1]
    assert f'rev = "{version}"' in LEAN.joinpath("lakefile.toml").read_text(encoding="utf-8")


def test_no_axiom_is_declared():
    declared = re.compile(r"^\s*(private |protected )?axiom\b", re.M)
    assert not [path.name for path in LEAN.rglob("Exprcore/**/*.lean") if declared.search(path.read_text(encoding="utf-8"))]


def test_the_theorems_for_the_marked_tests_are_current():
    assert doctest.testmod(lean_claims).failed == 0
    script = LEAN / "generate_test_claims.py"
    result = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_a_theorem_no_marked_test_claims_is_removed_and_a_proof_written_by_hand_is_kept():
    text = lean_claims.PATH.read_text(encoding="utf-8")
    statements = [statement for statement, proof in lean_claims.declarations(text).values()]
    by_hand = text.replace(lean_claims.GENERAL_TACTIC, " by\n  simp", 1)
    assert lean_claims.render(statements, by_hand) == by_hand
    assert lean_claims.render(statements[1:], by_hand) == lean_claims.render(statements[1:], text) != text


def test_a_marked_test_with_no_theorem_or_a_theorem_for_another_claim_fails():
    name = "test_normalising.test_known_conditions_allow_more_1"
    proved = to_lean_claim(name, nr.log(x) * 0, nr.NumberKind(0), known=[nr.Ne(x, 0)])
    require_proof(proved, "tests/test_normalising.py::test_known_conditions_allow_more")
    with pytest.raises(pytest.fail.Exception, match="^no Lean proof for tests/test_a.py::test_b: .*\n\ntheorem test_a.test_b_1"):
        require_proof(to_lean_claim("test_a.test_b_1", x + 0, x), "tests/test_a.py::test_b")
    with pytest.raises(pytest.fail.Exception, match="^the Lean proof for tests/test_a.py::test_b is for another claim"):
        require_proof(to_lean_claim(name, nr.log(x) * 0, nr.NumberKind(0)), "tests/test_a.py::test_b")


def test_a_claim_that_uses_a_function_with_no_lean_definition_is_refused():
    with pytest.raises(ValueError, match="^Integral has no Lean definition"):
        to_lean_claim("test_a.test_b_1", Integral(nr.sin, 0, x), x)
    with pytest.raises(ValueError, match="the name must be a plain identifier"):
        to_lean_claim("test_a.test b_1", x + 0, x)


def test_a_wrong_claim_is_refuted_in_lean_and_is_not_among_the_theorems():
    wrong = to_lean_claim("wrong", nr.Mul(0, nr.log(x)), nr.NumberKind(0))
    assert wrong == "theorem wrong (x : ℂ) :\n    Exprcore.Mul [Exprcore.lit 0, Exprcore.log (some x)] = Exprcore.lit 0"
    binders, claim = wrong.removeprefix("theorem wrong ").split(" :\n    ")
    assert f"example : ¬ ∀ {binders}, {claim} :=" in LEAN.joinpath("Exprcore", "Equal.lean").read_text(encoding="utf-8")
    assert claim not in lean_claims.PATH.read_text(encoding="utf-8")
