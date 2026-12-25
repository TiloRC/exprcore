import subprocess
import sys
import tarfile
import venv
import zipfile
from importlib.machinery import EXTENSION_SUFFIXES
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ["exprcore", "exprcore_logic", "exprcore_numbers", "exprcore_matrices"]
DIST_INFO = "exprcore-0.0.1.dist-info/"


def python_files(folder):
    for path in sorted(folder.iterdir()):
        if path.suffix == ".py":
            yield path
        elif (path / "__init__.py").is_file():
            yield from python_files(path)


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    folder = tmp_path_factory.mktemp("wheel")
    subprocess.run(
        [sys.executable, "-m", "maturin", "build", "-r", "-i", sys.executable, "--out", str(folder)],
        cwd=ROOT, check=True, capture_output=True,
    )
    [path] = folder.glob("*.whl")
    return path


@pytest.mark.wheel
def test_the_wheel_holds_the_modules_of_the_packages_the_compiled_module_and_the_dist_info(wheel):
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


@pytest.mark.wheel
def test_the_installed_wheel_imports_outside_the_checkout(wheel, tmp_path):
    venv.create(tmp_path / "venv", with_pip=True)
    [python] = (tmp_path / "venv").glob("*/python")
    subprocess.run(
        [python, "-I", "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)],
        cwd=tmp_path, check=True, capture_output=True,
    )
    for module in ["exprcore.core", "exprcore.essentials.booleans", "exprcore.inference"]:
        code = f"import sys, {module}\nprint(sys.modules[{module!r}].__file__)"
        run = subprocess.run([python, "-I", "-c", code], cwd=tmp_path, check=True, capture_output=True, text=True)
        assert Path(run.stdout.strip()).is_relative_to(tmp_path / "venv")


@pytest.mark.wheel
def test_the_source_distribution_holds_the_rust_sources_of_both_crates(tmp_path):
    subprocess.run(
        [sys.executable, "-m", "maturin", "sdist", "--out", str(tmp_path)], cwd=ROOT, check=True, capture_output=True,
    )
    [path] = tmp_path.glob("*.tar.gz")
    with tarfile.open(path) as archive:
        names = {name.partition("/")[2] for name in archive.getnames()}
    for crate in ("exprcore/core", "exprcore/inference"):
        sources = {path.relative_to(ROOT).as_posix() for path in (ROOT / crate / "src").rglob("*.rs")}
        assert sources and sources | {f"{crate}/Cargo.toml"} <= names
