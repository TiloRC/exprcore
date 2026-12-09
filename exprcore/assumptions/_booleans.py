from exprcore.core import declare_kind

__all__ = ["BoolKind", "false", "true"]

BoolKind = declare_kind(
    "BoolKind", literals=bool, literals_as_arguments=False,
    print_literal=lambda value: "true" if value else "false",
)
true, false = BoolKind(True), BoolKind(False)
