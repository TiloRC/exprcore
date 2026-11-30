from ._core import (
    _enable_properties, _property_flag, declare_properties, declare_property, is_property, property_rules,
)

__all__ = ["declare_properties", "declare_property", "is_property", "property_rules"]


class Properties:
    """The declared properties of a function, wrapping a dict of their values. A class with one
    slot, as the reference's behaves like one (identity equality, attribute errors)."""

    __slots__ = ("_declared",)

    def __init__(self, declared):
        self._declared = declared

    def __getattr__(self, name):
        flag = _property_flag(name)
        try:
            return self._declared[name]
        except KeyError:
            return False if flag else None

    def __iter__(self):
        return iter(self._declared.items())

    def __repr__(self):
        return "Properties(" + ", ".join(f"{k}={v!r}" for k, v in self._declared.items()) + ")"


_enable_properties()
