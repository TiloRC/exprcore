import doctest
import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / ".github" / "changes.py"
spec = importlib.util.spec_from_file_location("changes", SCRIPT)
changes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(changes)

MODULE = '"""Module."""\n\n\ndef f():\n    """\n    >>> f()\n    1\n    """\n    return 1\n\n\nclass C:\n    x = "text"\n'


def git(repository, *arguments):
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    subprocess.run(["git", *identity, *arguments], cwd=repository, check=True, capture_output=True)


def commit(repository, files, removed=()):
    for name, content in files.items():
        path = repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    for name in removed:
        (repository / name).unlink()
    git(repository, "add", "-A")
    git(repository, "commit", "-q", "--allow-empty", "-m", "change")


@pytest.fixture
def repository(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, {"extensions/exprcore_matrices/__init__.py": MODULE, "exprcore/tests/test_a.py": MODULE, "README.md": "Text.\n"})
    git(tmp_path, "tag", "base")
    return tmp_path


def result(repository):
    found = changes.outputs("base", "HEAD", cwd=repository)
    return found["docstrings_only"], found["lean"]


def test_the_doctests():
    found = doctest.testmod(changes)
    assert found.attempted > 0 and found.failed == 0


@pytest.mark.parametrize("new", [
    MODULE.replace("Module.", "Something else."),
    MODULE.replace(">>> f()\n    1", ">>> f() + 1\n    2"),
    MODULE.replace('"""Module."""\n\n\n', ""),
    MODULE.replace("class C:\n", 'class C:\n    """\n    >>> C.x\n    \'text\'\n    """\n'),
    MODULE.replace("return 1", "return 1  # one"),
])
def test_docstrings_and_comments_are_not_code(repository, new):
    commit(repository, {"extensions/exprcore_matrices/__init__.py": new})
    assert result(repository) == (True, False)


@pytest.mark.parametrize("new", [
    MODULE.replace("return 1", "return 2"),
    MODULE.replace('x = "text"', 'x = "other text"'),
    MODULE.replace("return 1", '"Not a docstring."\n    return 1'),
    MODULE + "def g(:\n",
])
def test_anything_else_is_code(repository, new):
    commit(repository, {"extensions/exprcore_matrices/__init__.py": new})
    assert result(repository) == (False, False)


def test_every_changed_file_counts(repository):
    commit(repository, {"extensions/exprcore_matrices/__init__.py": MODULE.replace("Module.", "Something else.")})
    assert result(repository) == (True, False)
    commit(repository, {"exprcore/tests/test_a.py": MODULE.replace("return 1", "return 2")})
    assert result(repository) == (False, False)


def test_a_new_a_removed_or_a_renamed_file_is_code(repository):
    git(repository, "branch", "removed")
    git(repository, "branch", "renamed")
    commit(repository, {"exprcore/tests/test_b.py": '"""Only a docstring."""\n'})
    assert result(repository) == (False, False)
    git(repository, "checkout", "-q", "removed")
    commit(repository, {}, removed=["exprcore/tests/test_a.py"])
    assert result(repository) == (False, False)
    git(repository, "checkout", "-q", "renamed")
    git(repository, "mv", "exprcore/tests/test_a.py", "exprcore/tests/test_c.py")
    commit(repository, {})
    assert result(repository) == (False, False)


def test_a_file_that_is_not_python_is_code(repository):
    commit(repository, {"README.md": "Other text.\n"})
    assert result(repository) == (False, False)


def test_lean_is_needed_for_a_change_in_the_lean_project(repository):
    commit(repository, {"extensions/exprcore_numbers/lean.py": "x = 1\n"})
    assert result(repository) == (False, False)
    commit(repository, {"extensions/exprcore_numbers/lean_project/Exprcore/Number.lean": "\n"})
    assert result(repository) == (False, True)


def test_lean_is_not_needed_for_a_docstring_in_the_lean_project(repository):
    commit(repository, {"extensions/exprcore_numbers/lean_project/generate.py": MODULE})
    git(repository, "tag", "-f", "base")
    commit(repository, {"extensions/exprcore_numbers/lean_project/generate.py": MODULE.replace("Module.", "Something else.")})
    assert result(repository) == (True, False)


def test_the_change_is_measured_from_where_the_branch_left_the_base(repository):
    git(repository, "checkout", "-q", "-b", "branch")
    commit(repository, {"extensions/exprcore_matrices/__init__.py": MODULE.replace("Module.", "Something else.")})
    git(repository, "checkout", "-q", "main")
    commit(repository, {"pyproject.toml": "\n"})
    found = changes.outputs("main", "branch", cwd=repository)
    assert (found["docstrings_only"], found["lean"]) == (True, False)


def test_without_a_base_everything_runs():
    assert changes.outputs("", "") == {"docstrings_only": False, "lean": True}


def test_the_script_prints_the_outputs(repository):
    commit(repository, {"extensions/exprcore_matrices/__init__.py": MODULE.replace("Module.", "Something else.")})
    printed = subprocess.run(
        ["python3", str(SCRIPT), "base", "HEAD"], cwd=repository, capture_output=True, text=True, check=True
    ).stdout
    assert printed == "docstrings_only=true\nlean=false\n"
