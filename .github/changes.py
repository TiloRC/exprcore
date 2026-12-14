import ast
import subprocess
import sys

DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
REGULAR_FILE = ("100644", "100755")
READ_BY_LEAN_JOB = (".github/workflows/ci.yml", "extensions/exprcore_numbers/lean_project/")


def code(source):
    """
    >>> code('def f():\\n    "Old."\\n    return 1\\n') == code('def f():\\n    "New."\\n    return 1\\n')
    True
    >>> code('"Added."\\nclass C:\\n    "Added."\\n    x = 1\\n') == code("class C:\\n    x = 1  # added\\n")
    True
    >>> code("async def f():\\n    'Only a docstring.'\\n") == code("async def f():\\n    'Still only one.'\\n")
    True
    >>> code("def f():\\n    return 1\\n") == code("def f():\\n    return 2\\n")
    False
    >>> code("x = 'not a docstring'\\n") == code("x = 'changed'\\n")
    False
    >>> code("def f():\\n    g()\\n    'not a docstring'\\n") == code("def f():\\n    g()\\n    'changed'\\n")
    False
    >>> code("def f():\\n    'Docstring.'\\n    'not a docstring'\\n") == code("def f():\\n    'not a docstring'\\n")
    False
    """
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, DOCUMENTED) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                del node.body[0]
    return ast.dump(tree)


def same_code(old, new):
    """
    >>> same_code(b"x = 1  # old\\n", b"x = 1\\n")
    True
    >>> same_code(b"x = 1\\n", b"x = (\\n")
    False
    """
    try:
        return code(old) == code(new)
    except (SyntaxError, ValueError):
        return False


def needs_lean(paths):
    """
    >>> needs_lean(["extensions/exprcore_numbers/lean.py", "exprcore/core/src/lib.rs", "pyproject.toml", ".github/changes.py"])
    False
    >>> needs_lean(["README.md", "extensions/exprcore_numbers/lean_project/Exprcore/Number.lean"])
    True
    >>> needs_lean(["extensions/exprcore_numbers/lean_project/lean-toolchain"]), needs_lean([".github/workflows/ci.yml"])
    (True, True)
    """
    return any(path.startswith(READ_BY_LEAN_JOB) for path in paths)


def git(*arguments, cwd=None):
    return subprocess.run(["git", *arguments], cwd=cwd, capture_output=True, check=True).stdout


def changed_files(base, head, cwd=None):
    start = git("merge-base", base, head, cwd=cwd).decode().strip()
    fields = git("diff", "--raw", "-z", "--no-renames", "--no-abbrev", start, head, cwd=cwd).decode().split("\0")
    return [(*entry.lstrip(":").split(), path) for entry, path in zip(fields[0::2], fields[1::2])]


def only_docstrings_changed(changes, cwd=None):
    return all(
        status == "M"
        and path.endswith(".py")
        and old_mode in REGULAR_FILE
        and new_mode in REGULAR_FILE
        and same_code(git("cat-file", "blob", old, cwd=cwd), git("cat-file", "blob", new, cwd=cwd))
        for old_mode, new_mode, old, new, status, path in changes
    )


def outputs(base, head, cwd=None):
    if not base:
        return {"docstrings_only": False, "lean": True}
    changes = changed_files(base, head, cwd)
    docstrings_only = only_docstrings_changed(changes, cwd)
    return {"docstrings_only": docstrings_only, "lean": not docstrings_only and needs_lean([c[-1] for c in changes])}


if __name__ == "__main__":
    for name, value in outputs(*sys.argv[1:3]).items():
        print(f"{name}={str(value).lower()}")
