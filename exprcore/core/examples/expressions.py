from exprcore.core import declare_kind, symbol

Length = declare_kind("Length")
Angle = declare_kind("Angle")

measured = {symbol("a", Length): 3.0, symbol("b", Length): 4.0, symbol("a", Angle): 0.5}

assert measured[symbol("a", Length)] == 3.0
assert measured[symbol("a", Angle)] == 0.5
assert symbol("a", Length) != symbol("a", Angle)
assert [variable.name for variable in measured if variable.kind == Length] == ["a", "b"]
