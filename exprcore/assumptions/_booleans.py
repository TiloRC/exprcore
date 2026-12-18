from exprcore.core import declare_kind, declare_literal, literal_constant

__all__ = ["BoolKind", "false", "true"]

BoolKind = declare_kind("BoolKind")
declare_literal(bool, kind=BoolKind, print_literal=lambda value: "true" if value else "false")
true, false = literal_constant(True, BoolKind), literal_constant(False, BoolKind)
