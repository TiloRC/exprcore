import os
import re
import subprocess
import sys
import sysconfig
from pathlib import Path

CRATE = Path(__file__).resolve().parent.parent


def test_the_rust_internal_examples_of_the_compiled_core_pass():
    environment = {**os.environ, "PYO3_PYTHON": sys.executable}
    if sysconfig.get_config_var("LIBDIR"):
        environment["LD_LIBRARY_PATH"] = sysconfig.get_config_var("LIBDIR")
    run = subprocess.run(
        ["cargo", "test", "--manifest-path", str(CRATE / "Cargo.toml"), "internal_examples::"],
        env=environment, capture_output=True, text=True,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    [passed] = re.findall(r"^test result: ok\. (\d+) passed; 0 failed; 0 ignored;", run.stdout, re.MULTILINE)
    assert int(passed) > 0
