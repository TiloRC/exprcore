import doctest
import re
import sys
from pathlib import Path

import pytest

SOURCES = Path(__file__).resolve().parent.parent / "exprcore" / "core" / "src"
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
    ("operators", "plain_values"): {"plain_values_accepted"},
    ("order", "expr"): {"Expr", "View"},
    ("order", "kinds"): {"KindRef", "same_kind"},
    ("order", "literals"): {"sort_key_for"},
    ("repr", "expr"): {"Expr", "View"},
    ("repr", "kinds"): {"KindRef"},
    ("repr", "literals"): {"printer_for"},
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
    >>> paths_outside_the_imports("pub(crate) use crate::expr::Expr;\\nuse super::kinds;\\nuse crate as core;\\n")
    ['crate::', 'super::', 'crate as']
    """
    rest = re.sub(r"^use crate::[^;]*;$", "", source, flags=re.MULTILINE)
    return re.findall(r"\b(?:crate|super)\s*::|\bcrate\s+as\b", rest)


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


def test_the_helpers_import_no_module():
    assert module_graph()[HELPERS_ANY_MODULE_MAY_USE] == {}


def test_no_arrow_leads_back_to_its_module():
    arrows = ARROWS_OF_ISSUE_182 | ARROWS_ISSUE_182_DOES_NOT_DRAW.keys()
    for module in modules():
        assert module not in reachable(arrows, module)
