from ._core import _rule_fields, flat, is_flat, is_unordered, rule, unordered

__all__ = ["Rule", "flat", "is_flat", "is_unordered", "rule", "unordered"]

_set = object.__setattr__


class Rule:
    """pattern -> replacement, when condition. A class with slots, as the reference's behaves
    like one; the fields are checked and worked out in Rust (_rule_fields)."""

    __slots__ = ("condition", "erased", "name", "pattern", "replacement", "variables")

    def __init__(self, pattern, replacement, when=None, name=None):
        p, r, c, n, v, e = _rule_fields(pattern, replacement, when, name)
        _set(self, "pattern", p)
        _set(self, "replacement", r)
        _set(self, "condition", c)
        _set(self, "name", n)
        _set(self, "variables", v)
        _set(self, "erased", e)

    def __setattr__(self, name, value):
        raise AttributeError("a Rule cannot be changed")

    def __repr__(self):
        s = f"Rule({self.pattern!r}, {self.replacement!r}"
        if self.condition is not None:
            s += f", when={self.condition!r}"
        if self.name is not None:
            s += f", name={self.name!r}"
        return s + ")"
