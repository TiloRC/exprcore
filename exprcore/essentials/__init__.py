from importlib import import_module as _import_module

_NAMES_IN = {
    "booleans": [
        "BoolKind",
        "false",
        "true",
    ],
    "context": [
        "CExpr",
        "Context",
    ],
    "functions": [
        "FunctionMacro",
        "Lambda",
        "declare_function_macro",
        "is_lambda",
    ],
    "registration": [
        "declare_function_attribute",
        "register",
        "registration_handler",
    ],
    "syntax": [
        "accept_plain_values",
        "accepts_plain_values",
        "set_operator",
    ],
}
_SUBMODULE_OF = {name: submodule for submodule, names in _NAMES_IN.items() for name in names}

__all__ = sorted(_SUBMODULE_OF)


def __getattr__(name):
    if name not in _SUBMODULE_OF:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(_import_module(f"{__name__}.{_SUBMODULE_OF[name]}"), name)
    globals()[name] = value
    return value


def __dir__():
    return __all__
