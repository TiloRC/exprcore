import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
RUN = (
    "import runpy, sys\n"
    "runpy.run_path(sys.argv[1], run_name='__main__')\n"
    "print(*sorted(name for name in sys.modules if name.startswith('exprcore')))"
)
LOADS = {"core": {"exprcore", "exprcore.core", "exprcore.core._compiled"}}


def name_of(example):
    return example.relative_to(EXAMPLES).as_posix()


@pytest.mark.parametrize("example", sorted(EXAMPLES.rglob("*.py")), ids=name_of)
def test_an_example_runs_in_a_new_process_and_loads_only_its_layer(example):
    run = subprocess.run([sys.executable, "-c", RUN, str(example)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert set(run.stdout.splitlines()[-1].split()) == LOADS[example.relative_to(EXAMPLES).parts[0]]
