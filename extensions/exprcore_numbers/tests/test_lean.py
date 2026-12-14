import importlib.util
from pathlib import Path

import exprcore_numbers as nr
import pytest
from exprcore.assumptions import true
from exprcore.rewriting import rule
from exprcore_logic import And, Not
from exprcore_matrices import Matrix, Trace
from exprcore_numbers.arithmetic_rules import rules
from exprcore_numbers.calculus import Derivative, Integral, NumberFunction
from exprcore_numbers.lean import to_lean, to_lean_example, to_lean_facts, to_lean_rule
from exprcore.core import symbol

x, y = nr.symbols("x y", nr.NumberKind)
p = nr.symbol("p", nr.BoolKind)
f = symbol("f", NumberFunction)


def test_to_lean():
    assert to_lean(nr.Pow(x, 2) * nr.pi) == "Exprcore.Mul [Exprcore.Pow (some x) (Exprcore.lit 2), Exprcore.pi]"
    assert to_lean(And(p, Not(x < 0), true)) == (
        "Exprcore.And [some p, Exprcore.Not (Exprcore.Lt (some x) (Exprcore.lit 0)), Exprcore.true]"
    )
    assert to_lean(Derivative(nr.Lambda(x, nr.sin(x)))(f(y))) == (
        "Exprcore.apply (Exprcore.Derivative (fun x => Exprcore.sin (some x))) (Exprcore.apply f (some y))"
    )
    assert to_lean(nr.symbol("I", nr.NumberKind) + nr.symbol("fun", nr.NumberKind)) == "Exprcore.Add [some I, some «fun»]"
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
        to_lean(Trace(symbol("A", Matrix)) + 1)
    other_sin = nr.declare_function("sin", nr.NumberKind, returns=nr.NumberKind, domain=true)
    with pytest.raises(ValueError, match="^sin has no Lean definition"):
        to_lean(other_sin(x))
    with pytest.raises(ValueError, match="only a Lambda of one NumberKind variable"):
        to_lean(nr.Lambda((x, y), x * y))
    with pytest.raises(ValueError, match="two free symbols are named x"):
        to_lean_example(And(nr.symbol("x", nr.BoolKind), x < 1))
    with pytest.raises(ValueError, match="a symbol named some cannot be written in Lean"):
        to_lean(nr.symbol("some", nr.NumberKind))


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


def generator(name):
    script = Path(__file__).resolve().parents[1] / "lean_project" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, script)
    generate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generate)
    return generate


def test_generated_lean_file_is_current():
    generate = generator("generate_rules")
    assert generate.PATH.read_text(encoding="utf-8") == generate.render(), (
        "extensions/exprcore_numbers/lean_project/Exprcore/ArithmeticRules/Statements.lean is out of date: run "
        ".venv/bin/python extensions/exprcore_numbers/lean_project/generate_rules.py, then prove any new statement"
    )


def test_generated_lean_examples_are_current():
    generate = generator("generate_examples")
    assert generate.PATH.read_text(encoding="utf-8") == generate.render(), (
        "extensions/exprcore_numbers/lean_project/Exprcore/PrinterExamples.lean is out of date: run "
        ".venv/bin/python extensions/exprcore_numbers/lean_project/generate_examples.py"
    )


LEAN = Path(__file__).resolve().parents[1] / "lean_project"


def test_names_that_are_quoted_or_refused():
    assert to_lean(nr.symbol("θ", nr.NumberKind)) == "some «θ»"
    for name in ("", "none", "Exprcore", "a»"):
        with pytest.raises(ValueError):
            to_lean(nr.symbol(name, nr.NumberKind))
    with pytest.raises(ValueError):
        to_lean(nr.Lambda(x, symbol("x", NumberFunction)(y)))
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
