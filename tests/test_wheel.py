import subprocess
import sys
import zipfile
from importlib.machinery import EXTENSION_SUFFIXES
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ["exprcore", "exprcore_logic", "exprcore_numbers", "exprcore_matrices", "exprcore_extended_numbers"]
DIST_INFO = "exprcore-0.0.1.dist-info/"


def python_files(folder):
    for path in sorted(folder.iterdir()):
        if path.suffix == ".py":
            yield path
        elif (path / "__init__.py").is_file():
            yield from python_files(path)


@pytest.mark.wheel
def test_the_wheel_holds_the_modules_of_the_packages_the_compiled_module_and_the_dist_info(tmp_path):
    subprocess.run(
        [sys.executable, "-m", "maturin", "build", "-r", "-i", sys.executable, "--out", str(tmp_path)],
        cwd=ROOT, check=True, capture_output=True,
    )
    [wheel] = tmp_path.glob("*.whl")
    names = set(zipfile.ZipFile(wheel).namelist())
    modules = set()
    for package in PACKAGES:
        source = ROOT if package == "exprcore" else ROOT / "extensions"
        modules.update(path.relative_to(source).as_posix() for path in python_files(source / package))
    compiled = names & {f"exprcore/core/_compiled{suffix}" for suffix in EXTENSION_SUFFIXES}
    dist_info = {name.removeprefix(DIST_INFO) for name in names if name.startswith(DIST_INFO)}
    assert len(compiled) == 1
    assert {"METADATA", "WHEEL", "RECORD", "licenses/LICENSE"} <= dist_info <= {"METADATA", "WHEEL", "RECORD", "licenses/LICENSE", "sboms/exprcore.cyclonedx.json"}
    assert names - compiled - {DIST_INFO + name for name in dist_info} == modules
    assert len(modules) == 28
