"""Inputs as recipes: nested tuples that build the same unevaluated tree in exprcore or in SymPy.

    >>> recipe_of("x + 2*x")
    ('Add', ('sym', 'x'), ('Mul', ('int', 2), ('sym', 'x')))
    >>> build_exprcore(recipe_of("x + 2*x")), build_sympy(recipe_of("x + 2*x"))
    (Add(x, Mul(2, x)), 3*x)
    >>> size(recipe_of("x + 2*x"))
    5
"""

import random
from fractions import Fraction

import sympy

import exprcore_numbers as en

TEMPLATES = {
    "number folding": [
        "1 + 2 + {a}", "{a} + 2 + 3", "2*3*{a}", "{a}*2*3", "1 + {a} + 2 + {b}", "2*{a}*3*{b}",
        "{a} + 1/2 + 1/3", "{a}*(1/2)*4", "{a} - 1 - 1", "{a} + 0", "{a}*1", "0 + {a} + 0",
    ],
    "like terms": [
        "{a} + {a}", "2*{a} + {a}", "2*{a} + 3*{a}", "{a} - {a}", "{a} + {b} - {a}", "{a} + {a} + {a}",
        "2*{a} - 2*{a}", "{a}*{b} + 2*{a}*{b}", "{a} + {b} + {a} + {b}", "-{a} - {a}",
    ],
    "rational coefficients": [
        "{a}/2 + {a}/2", "{a}/3 + {a}/6", "{a}/2 - {a}", "(1/2)*{a} + (1/3)*{a}", "2*{a}/3", "{a}/2*4",
    ],
    "like bases": [
        "{a}*{a}", "{a}*{a}*{a}", "{a}**2*{a}", "{a}**2*{a}**3", "{a}**2/{a}", "{a}/{a}", "{a}**{b}*{a}**{c}",
        "{a}*{a}**{b}", "2*2**{a}", "2**{a}*2**{b}", "2**{a}*3**{a}", "{a}**(1/2)*{a}**(1/2)",
    ],
    "distribution": [
        "2*({a} + {b})", "-({a} + {b})", "(1/2)*({a} + 2)", "3*({a} + {b} + 1)", "{a}*({a} + {b})",
        "2*{a}*({a} + 1)", "-({a} - {b})", "2*(3*{a} + 1)",
    ],
    "powers of powers": [
        "({a}**2)**3", "({a}**2)**(1/2)", "({a}**(1/2))**2", "({a}**{b})**2", "({a}**2)**{b}", "({a}**-1)**-1",
        "({a}**3)**-1", "(({a}**2)**2)**2",
    ],
    "powers of products": [
        "(2*{a})**2", "({a}*{b})**2", "({a}*{b})**-1", "(2*{a}*{b})**3", "(2*{a})**(1/2)", "({a}*{b})**{c}",
        "(-{a})**2", "(-{a})**3", "1/(2*{a})", "(4*{a})**(1/2)",
    ],
    "negative exponents": [
        "{a}**-1*{a}**-1", "1/{a}**2", "{a}**-2*{a}**2", "{a}**-1*{a}", "1/(1/{a})", "{a}**-1 + {a}**-1",
    ],
    "special values": [
        "0*{a}", "{a}*0", "{a}**0", "{a}**1", "1**{a}", "0**{a}", "(-1)*(-1)*{a}", "(-1)**2*{a}", "(-1)**3*{a}",
        "{a} + (-1)*{a}", "{a}*(-1)*(-1)",
    ],
    "functions": [
        "sin(0)", "cos(0)", "exp(0)", "log(1)", "exp(1)", "log(E)", "sin(pi)", "cos(pi)", "exp(log({a}))",
        "log(exp({a}))", "sin(-{a})", "cos(-{a})", "sin(-2*{a})", "exp({a})*exp({b})", "exp({a})**2",
        "exp({a})*exp({a})", "E**{a}", "E**{a}*E**{b}", "log({a}**2)", "exp(2*log({a}))", "log({a}*{b})",
        "exp(I*pi)", "log(-1)", "sin(pi/2)", "cos(pi/2)", "sin({a})*0", "log({a})*0", "log({a}) - log({a})",
    ],
    "I": [
        "I*I", "I*I*I", "I**2", "I**3", "I**4", "I**5", "1/I", "I*{a}*I", "(2*I)**2", "I**-2", "(I*{a})**2",
    ],
    "roots of numbers": [
        "sqrt(4)", "sqrt(8)", "sqrt(1/4)", "4**(3/2)", "8**(1/3)", "sqrt(12)*{a}", "sqrt(2)*sqrt(2)", "sqrt(2)*sqrt(3)",
        "sqrt({a}**2)", "sqrt(4*{a}**2)", "2**(1/2)*2**(1/2)", "(-4)**(1/2)", "sqrt(-1)", "27**(2/3)",
    ],
    "nested": [
        "2*({a} + {a}) + {a}", "({a} + {a})**2", "({a}*{a})**2", "sin({a} + {a})", "exp({a} - {a})",
        "log({a}*{a}) + log({a}**2)", "({a} + 0)*({b}*1)", "(2*{a})*(3*{a})", "({a}**2*{b})**3/{a}",
        "sin(0*{a}) + cos(0*{a})", "{a}*({b} + {b})", "1/({a}*{b})*{a}", "(1 + 1)*{a} + (2 - 2)*{b}",
    ],
}

ATOM_CHOICES = [("x", "y", "z"), ("sin(x)", "cos(y)", "z"), ("(x + 1)", "y", "(z - 1)")]


def hand_picked():
    cases = []
    for group, templates in TEMPLATES.items():
        for template in templates:
            sources = []
            for a, b, c in ATOM_CHOICES:
                source = template.format(a=a, b=b, c=c)
                if source not in sources:
                    sources.append(source)
            cases += [(group, source) for source in sources]
    return cases


def recipe_of(source):
    return recipe_of_sympy(sympy.parse_expr(source, evaluate=False))


SYMPY_NAMES = {sympy.Add: "Add", sympy.Mul: "Mul", sympy.Pow: "Pow", sympy.sin: "sin", sympy.cos: "cos",
               sympy.exp: "exp", sympy.log: "log"}


def recipe_of_sympy(s):
    if s.is_Symbol:
        return ("sym", s.name)
    if s.is_Integer:
        return ("int", int(s))
    if s.is_Rational:
        return ("rat", int(s.p), int(s.q))
    if s in (sympy.pi, sympy.E, sympy.I):
        return ("const", str(s))
    return (SYMPY_NAMES[s.func], *(recipe_of_sympy(arg) for arg in s.args))


EXPRCORE_HEADS = {"Add": en.Add, "Mul": en.Mul, "Pow": en.Pow, "sin": en.sin, "cos": en.cos, "exp": en.exp, "log": en.log}
EXPRCORE_CONSTANTS = {"pi": en.pi, "E": en.E, "I": en.I}
SYMPY_HEADS = {"Add": sympy.Add, "Mul": sympy.Mul, "Pow": sympy.Pow, "sin": sympy.sin, "cos": sympy.cos,
               "exp": sympy.exp, "log": sympy.log}
SYMPY_CONSTANTS = {"pi": sympy.pi, "E": sympy.E, "I": sympy.I}


def leaf_exprcore(recipe):
    kind = recipe[0]
    if kind == "sym":
        return en.NumberKind(recipe[1])
    if kind == "int":
        return en.NumberKind(recipe[1])
    if kind == "rat":
        return en.NumberKind(Fraction(recipe[1], recipe[2]))
    return EXPRCORE_CONSTANTS[recipe[1]]


def leaf_sympy(recipe):
    kind = recipe[0]
    if kind == "sym":
        return sympy.Symbol(recipe[1])
    if kind == "int":
        return sympy.Integer(recipe[1])
    if kind == "rat":
        return sympy.Rational(recipe[1], recipe[2])
    return SYMPY_CONSTANTS[recipe[1]]


def is_leaf(recipe):
    return recipe[0] in ("sym", "int", "rat", "const")


def build_exprcore(recipe):
    if is_leaf(recipe):
        return leaf_exprcore(recipe)
    return EXPRCORE_HEADS[recipe[0]](*(build_exprcore(r) for r in recipe[1:]))


def build_sympy(recipe):
    if is_leaf(recipe):
        return leaf_sympy(recipe)
    return SYMPY_HEADS[recipe[0]](*(build_sympy(r) for r in recipe[1:]))


def size(recipe):
    return 1 if is_leaf(recipe) else 1 + sum(size(r) for r in recipe[1:])


def code_of(recipe):
    leaves = []

    def walk(r):
        if is_leaf(r):
            if r not in leaves:
                leaves.append(r)
            return f"L{leaves.index(r)}"
        return f"{r[0]}({', '.join(walk(child) for child in r[1:])})"

    return walk(recipe), leaves


LEAVES = [("sym", "x"), ("sym", "y"), ("sym", "z"), ("int", 0), ("int", 1), ("int", 2), ("int", -1), ("int", 3),
          ("rat", 1, 2), ("const", "pi"), ("const", "I"), ("const", "E")]
LEAF_WEIGHTS = [6, 5, 4, 1, 2, 2, 2, 1, 1, 0.5, 0.5, 0.5]
EXPONENTS = [("int", 2), ("int", 3), ("int", -1), ("int", -2), ("rat", 1, 2), ("sym", "x"), ("sym", "y")]


def random_recipe(rng, target):
    if target <= 1:
        return rng.choices(LEAVES, LEAF_WEIGHTS)[0]
    op = rng.choices(["Add", "Mul", "Pow", "sin", "cos", "exp", "log"], [5, 5, 2, 0.6, 0.6, 0.6, 0.6])[0]
    if op in ("sin", "cos", "exp", "log"):
        return (op, random_recipe(rng, target - 1))
    if op == "Pow":
        return ("Pow", random_recipe(rng, target - 2), rng.choice(EXPONENTS))
    arity = 2 if target < 4 else rng.choice([2, 2, 3])
    parts = sorted(rng.sample(range(1, target - 1), arity - 1)) if target - 1 > arity else list(range(1, arity))
    sizes = [hi - lo for lo, hi in zip([0, *parts], [*parts, target - 1])]
    return (op, *(random_recipe(rng, max(1, s)) for s in sizes))


RANDOM_SIZES = (5, 10, 20, 40, 80)


def random_cases(per_size=60, seed=20261201):
    rng = random.Random(seed)
    cases = []
    for target in RANDOM_SIZES:
        for _ in range(per_size):
            cases.append((f"random {target}", random_recipe(rng, target)))
    return cases


def prior_cases():
    try:
        from prior_corpus import PRIOR_CASES
    except ImportError:
        return []
    return [(f"PR #{number}", source) for number, source in PRIOR_CASES]


def corpus():
    cases = []
    seen = set()
    for group, source in prior_cases() + hand_picked():
        recipe = recipe_of(source)
        if recipe not in seen:
            seen.add(recipe)
            cases.append({"group": group, "source": source, "recipe": recipe})
    for group, recipe in random_cases():
        if recipe not in seen:
            seen.add(recipe)
            cases.append({"group": group, "source": str(build_sympy_unevaluated(recipe)), "recipe": recipe})
    return cases


def build_sympy_unevaluated(recipe):
    if is_leaf(recipe):
        return leaf_sympy(recipe)
    return SYMPY_HEADS[recipe[0]](*(build_sympy_unevaluated(r) for r in recipe[1:]), evaluate=False)
