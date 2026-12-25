import os
import subprocess
import sys
import sysconfig
from pathlib import Path

CRATE = Path(__file__).resolve().parent.parent


def test_the_rust_examples_of_the_compiled_core_pass():
    environment = {**os.environ, "PYO3_PYTHON": sys.executable, "LD_LIBRARY_PATH": sysconfig.get_config_var("LIBDIR")}
    run = subprocess.run(
        ["cargo", "test", "--manifest-path", str(CRATE / "Cargo.toml"), "examples::"],
        env=environment, capture_output=True, text=True,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert "test result: ok. 6 passed" in run.stdout
