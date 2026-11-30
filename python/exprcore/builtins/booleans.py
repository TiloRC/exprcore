from exprcore.core import _calling_with_returns, declare_constant, declare_kind

__all__ = ["BoolKind", "false", "true"]

BoolKind = declare_kind("BoolKind")
true = declare_constant("true", BoolKind)
false = declare_constant("false", BoolKind)
_calling_with_returns(BoolKind, True, true)
_calling_with_returns(BoolKind, False, false)
