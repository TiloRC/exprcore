import doctest
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "exprcore" / "core" / "src"
INFERENCE_CRATE = ROOT / "exprcore" / "inference"
ROOT_MODULE = "lib"
HELPERS_ANY_MODULE_MAY_USE = "support"
ARROWS_OF_ISSUE_182 = {
    ("literals", "kinds"),
    ("expr", "kinds"),
    ("literal_constants", "expr"),
    ("literal_constants", "literals"),
    ("declared", "kinds"),
    ("declared", "expr"),
    ("application", "expr"),
    ("application", "kinds"),
    ("plain_values", "application"),
    ("plain_values", "literal_constants"),
    ("operators", "application"),
    ("operators", "literal_constants"),
    ("operators", "macros"),
    ("macros", "application"),
    ("macros", "declared"),
}
ARROWS_ISSUE_182_DOES_NOT_DRAW = {
    ("application", "literals"): {"literal_constant_arguments"},
    ("inference", "application"): {"apply", "printed_argument", "takes_only"},
    ("inference", "expr"): {"Expr", "View", "label"},
    ("operators", "plain_values"): {"plain_values_accepted"},
    ("order", "expr"): {"Expr", "View"},
    ("order", "kinds"): {"KindRef", "same_kind"},
    ("order", "literals"): {"sort_key_for"},
    ("repr", "expr"): {"Expr", "View"},
    ("repr", "kinds"): {"KindRef"},
    ("repr", "literals"): {"printer_for"},
}

METHODS_A_MODULE_ADDS_TO_A_CLASS_OF_ANOTHER = {
    ("literals", "Kind"): {"__call__", "literals"},
    ("literal_constants", "Expr"): {"head", "literal"},
    ("declared", "Expr"): {"names", "params", "__getattr__", "__dir__"},
    ("application", "Expr"): {"__call__"},
    ("repr", "Expr"): {"__repr__"},
    ("operators", "Expr"): {
        "__add__", "__radd__", "__sub__", "__rsub__", "__mul__", "__rmul__", "__truediv__", "__rtruediv__",
        "__pow__", "__rpow__", "__neg__",
    },
}


def imported_names(source):
    """
    >>> found = imported_names("use crate::kinds::{same_kind, KindRef};\\nuse crate::expr::Expr;\\n")
    >>> found == {"kinds": {"same_kind", "KindRef"}, "expr": {"Expr"}}
    True
    >>> for path in ["expr::*", "expr", "expr as e", "expr::{self}", "{expr::Expr, kinds}"]:
    ...     try:
    ...         print(imported_names(f"use crate::{path};"))
    ...     except AssertionError:
    ...         print("refused")
    refused
    refused
    refused
    refused
    refused
    """
    found = {}
    for path in re.findall(r"^use crate::([^;]*);$", source, re.MULTILINE):
        one = re.fullmatch(r"(\w+)::(?:(\w+)|\{\s*(\w+(?:,\s*\w+)*),?\s*\})", path)
        assert one and "self" not in path, f"write use crate::module::name or use crate::module::{{name, name}}, not use crate::{path}"
        module, name, names = one.groups()
        found.setdefault(module, set()).update(re.findall(r"\w+", name or names))
    return found


def paths_outside_the_imports(source):
    """
    >>> paths_outside_the_imports("use crate::expr::Expr;\\npub(crate) fn f() { crate::kinds::g(); super::h() }\\n")
    ['crate::', 'super::']
    >>> paths_outside_the_imports("pub(crate) use crate::expr::Expr;\\nuse super::kinds;\\nuse crate as core;\\nuse super as core;\\n")
    ['crate::', 'super::', 'crate as', 'super as']
    """
    rest = re.sub(r"^use crate::[^;]*;$", "", source, flags=re.MULTILINE)
    return re.findall(r"\b(?:crate|super)\s*::|\b(?:crate|super|self)\s+as\b", rest)


def python_methods(source):
    """
    >>> python_methods("#[pymethods]\\nimpl Expr {\\n    #[getter]\\n    pub(crate) fn head(&self) {\\n    }\\n}\\n")
    {'Expr': {'head'}}
    """
    found = {}
    for name, body in re.findall(r"^#\[pymethods\]\nimpl (\w+) \{\n(.*?)^\}$", source, re.MULTILINE | re.DOTALL):
        found.setdefault(name, set()).update(re.findall(r"^    (?:pub\(crate\) )?fn (\w+)", body, re.MULTILINE))
    return found


def functions_outside_classes(source):
    """
    >>> functions_outside_classes("pub(crate) fn f(n: u8) -> u8 {\\n    n\\n}\\n\\nimpl E {\\n    fn g() {\\n    }\\n}\\n")
    ['fn f(n: u8) -> u8 {\\n    n\\n}']
    >>> functions_outside_classes("fn f() -> u8 { 1 }\\nfn g() {\\n}\\n")
    ['fn f() -> u8 { 1 }', 'fn g() {\\n}']
    """
    return re.findall(r"^(?:pub\(crate\) )?(fn (?:[^\n]*\}|.*?^\}))$", source, re.MULTILINE | re.DOTALL)


def reachable(arrows, start):
    """
    >>> sorted(reachable({("a", "b"), ("b", "c"), ("d", "a")}, "a"))
    ['b', 'c']
    """
    found = set()
    pending = [start]
    while pending:
        module = pending.pop()
        for source, target in arrows:
            if source == module and target not in found:
                found.add(target)
                pending.append(target)
    return found


def modules():
    return {path.stem: path.read_text(encoding="utf-8") for path in sorted(SOURCES.rglob("*.rs"))}


def module_graph():
    return {name: imported_names(source) for name, source in modules().items() if name != ROOT_MODULE}


def test_the_functions_that_read_the_sources():
    assert doctest.testmod(sys.modules[__name__]).failed == 0


def test_the_table_names_every_module_of_the_crate():
    drawn = {module for arrow in ARROWS_OF_ISSUE_182 | ARROWS_ISSUE_182_DOES_NOT_DRAW.keys() for module in arrow}
    found = modules()
    assert set(found) == drawn | {ROOT_MODULE, HELPERS_ANY_MODULE_MAY_USE}
    assert {path.parent for path in SOURCES.rglob("*.rs")} == {SOURCES}
    assert set(re.findall(r"^mod (\w+);$", found[ROOT_MODULE], re.MULTILINE)) == set(found) - {ROOT_MODULE}


@pytest.mark.parametrize("module", sorted(modules().keys() - {ROOT_MODULE}))
def test_a_module_names_another_module_only_in_its_imports(module):
    assert paths_outside_the_imports(modules()[module]) == []


def test_each_module_imports_only_along_the_arrows():
    beyond = {}
    for module, imported in module_graph().items():
        for target, names in imported.items():
            if target != HELPERS_ANY_MODULE_MAY_USE and target not in reachable(ARROWS_OF_ISSUE_182, module):
                beyond[module, target] = names
    assert beyond == ARROWS_ISSUE_182_DOES_NOT_DRAW


def test_only_the_listed_methods_are_added_to_a_class_of_another_module():
    added = {}
    for module, source in modules().items():
        assert source.count("pymethods") == len(re.findall(r"^#\[pymethods\]\nimpl \w+ \{$", source, re.MULTILINE))
        for name, methods in python_methods(source).items():
            if not re.search(rf"\bstruct {name}\b", source):
                added[module, name] = methods
    assert added == METHODS_A_MODULE_ADDS_TO_A_CLASS_OF_ANOTHER


def test_no_function_is_written_in_two_modules():
    found = [function for source in modules().values() for function in functions_outside_classes(source)]
    assert len(found) > 100
    assert {function for function in found if found.count(function) > 1} == set()


def test_the_helpers_import_no_module():
    assert module_graph()[HELPERS_ANY_MODULE_MAY_USE] == {}


def test_no_arrow_leads_back_to_its_module():
    arrows = ARROWS_OF_ISSUE_182 | ARROWS_ISSUE_182_DOES_NOT_DRAW.keys()
    for module in modules():
        assert module not in reachable(arrows, module)


def test_only_one_module_uses_the_inference_crate_and_no_module_imports_that_one():
    assert {name for name, source in modules().items() if "exprcore_inference" in source} == {"inference"}
    assert {name for name, imported in module_graph().items() if "inference" in imported} == set()


def test_the_inference_crate_depends_on_nothing():
    manifest = tomllib.loads((INFERENCE_CRATE / "Cargo.toml").read_text(encoding="utf-8"))
    assert manifest.keys() == {"package", "lib", "profile"}
    lock = tomllib.loads((INFERENCE_CRATE / "Cargo.lock").read_text(encoding="utf-8"))
    assert [package["name"] for package in lock["package"]] == ["exprcore-inference"]
    assert "build" not in manifest["package"] and not (INFERENCE_CRATE / "build.rs").exists()


def test_the_inference_crate_does_not_mention_python():
    sources = {path: path.read_text(encoding="utf-8") for path in (INFERENCE_CRATE / "src").rglob("*.rs")}
    assert INFERENCE_CRATE / "src" / "lib.rs" in sources
    assert [path for path, source in sources.items() if re.search("pyo3|python", source, re.IGNORECASE)] == []


def test_every_hash_table_of_the_inference_crate_has_a_fixed_seed():
    sources = {path.name: path.read_text(encoding="utf-8") for path in (INFERENCE_CRATE / "src").glob("*.rs")}
    of_the_standard_library = r"std::collections::(?:Hash|\{[^}]*Hash|\*|hash)|RandomState"
    assert {name for name, source in sources.items() if re.search(of_the_standard_library, source)} == {"hashed.rs"}
    tables = re.findall(r"std::collections::.*", sources["hashed.rs"])
    assert len(tables) == 2 and all("BuildHasherDefault<DefaultHasher>" in table for table in tables)
