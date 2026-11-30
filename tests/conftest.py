import importlib.util
import random
import re
from pathlib import Path

import pytest

from exprcore._core import Expr
from exprcore.normalising import normalise
from exprcore_numbers import NumberKind
from exprcore_numbers.lean import to_lean_claim


def _load_generate_test_claims():
    path = Path(__file__).resolve().parents[1] / "lean" / "generate_test_claims.py"
    spec = importlib.util.spec_from_file_location("generate_test_claims", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lean_claims = _load_generate_test_claims()


def require_proof(statement, test):
    name = lean_claims.name_of(statement)
    found = lean_claims.declarations(lean_claims.PATH.read_text(encoding="utf-8")).get(name)
    fix = "run python lean/generate_test_claims.py, then lake build in lean/"
    if found is None:
        pytest.fail(
            f"no Lean proof for {test}: {fix}, or add to {lean_claims.PATH.name}\n\n"
            f"{statement} :={lean_claims.GENERAL_TACTIC}\n",
            pytrace=False,
        )
    if found[0] != statement:
        pytest.fail(
            f"the Lean proof for {test} is for another claim: {fix}\n\n"
            f"the test claims\n\n{statement}\n\n{lean_claims.PATH.name} proves\n\n{found[0]}\n",
            pytrace=False,
        )


@pytest.fixture
def check_normalises(request):
    """Assert that normalise(original) is expected and, in a test marked proved_in_lean, that Lean proves them equal.

    >>> @pytest.mark.proved_in_lean
    ... def test_zero_absorbs_a_logarithm_of_a_nonzero_number(check_normalises):
    ...     check_normalises(log(x) * 0, 0, known=[Ne(x, 0)])
    """
    is_marked = request.node.get_closest_marker("proved_in_lean") is not None
    statements = []

    def check(original, expected, known=()):
        expected = expected if isinstance(expected, Expr) else NumberKind(expected)
        if is_marked:
            test = re.sub(r"\W+", "_", request.node.name).strip("_")
            name = f"{request.node.module.__name__}.{test}_{len(statements) + 1}"
            statements.append(to_lean_claim(name, original, expected, known))
            request.node.user_properties.append(("lean_claim", statements[-1]))
        assert normalise(original, lambda condition: condition in known) == expected
        if is_marked and not request.config.option.no_lean_proof_required:
            require_proof(statements[-1], request.node.nodeid)

    return check


def pytest_addoption(parser):
    parser.addoption("--fuzz-seed", type=int, default=None)
    parser.addoption("--fuzz-examples", type=int, default=100)
    parser.addoption("--no-lean-proof-required", action="store_true")


def pytest_configure(config):
    if config.option.fuzz_seed is None:
        config.option.fuzz_seed = random.SystemRandom().randrange(2**32)


def pytest_report_header(config):
    return f"fuzz seed: {config.option.fuzz_seed}, examples: {config.option.fuzz_examples}"


def subexpressions(e):
    yield e
    if not e.is_atom:
        for arg in e.args:
            yield from subexpressions(arg)


def smaller(e):
    if e.is_atom:
        return
    seen = set()
    for arg in e.args:
        if arg.kind == e.kind and arg not in seen:
            seen.add(arg)
            yield arg
    for i, arg in enumerate(e.args):
        for new in [None, *smaller(arg)] if len(e.args) > 2 else smaller(arg):
            args = e.args[:i] + e.args[i + 1:] if new is None else e.args[:i] + (new,) + e.args[i + 1:]
            try:
                yield e.head(*args)
            except (TypeError, ValueError):
                pass


class Fuzz:
    def __init__(self, seed, examples, nodeid):
        self.seed, self.examples, self.nodeid = seed, examples, nodeid
        self.random = random.Random(f"{seed} {nodeid}")

    def command(self):
        return (
            f"PYTHONPATH=python python -m pytest -m fuzz --fuzz-seed={self.seed} "
            f"--fuzz-examples={self.examples} '{self.nodeid}'"
        )

    def fails(self, e, holds):
        try:
            outcome = holds(e, random.Random(f"{self.seed} {e!r}"))
        except Exception as error:
            return f"raises {error!r}"
        return None if outcome is True else str(outcome)

    def shrunk(self, e, holds):
        for _ in range(1000):
            for candidate in smaller(e):
                if self.fails(candidate, holds):
                    e = candidate
                    break
            else:
                return e
        return e

    def check(self, generate, holds):
        for _ in range(self.examples):
            e = generate(self.random)
            if self.fails(e, holds):
                small = self.shrunk(e, holds)
                pytest.fail(
                    f"fails for {small!r}, shrunk from {e!r}: {self.fails(small, holds)}\n"
                    f"seed {self.seed}, rerun with: {self.command()}",
                    pytrace=False,
                )


@pytest.fixture
def fuzz(request):
    config = request.config
    return Fuzz(config.option.fuzz_seed, config.option.fuzz_examples, request.node.nodeid)
