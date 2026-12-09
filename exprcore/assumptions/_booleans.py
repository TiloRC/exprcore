from exprcore.core import declare_kind, literal_constant

__all__ = ["BoolKind", "false", "true"]

BoolKind = declare_kind("BoolKind", literals=bool, print_literal=lambda value: "true" if value else "false")
true, false = literal_constant(True, BoolKind), literal_constant(False, BoolKind)
