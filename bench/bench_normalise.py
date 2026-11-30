import argparse
import gc
import json
import os
import platform
import random
import statistics
import sys
import time

FAMILIES = {
    "x + y": [2],
    "flat sum": [10, 100, 1000, 10000],
    "sum built with + in a loop": [10, 100, 500, 2000],
    "deep nesting": [10, 100, 300, 3000],
    "random tree": [100, 1000, 10000, 100000],
    "repeated subexpressions": [4, 8, 12, 16],
    "may have no value": [10, 100, 1000, 10000],
    "boolean tree": [100, 1000, 10000, 100000],
    "user function with a Python step": [10, 100, 1000, 10000],
}
SEED = 20261130
NUMBER_HEADS = [("Add", 0), ("Add", 0), ("Mul", 0), ("Mul", 0), ("Pow", 2), ("sin", 1), ("cos", 1)]
BOOLEAN_HEADS = [("And", 0), ("And", 0), ("Or", 0), ("Or", 0), ("Not", 1)]


def random_spec(rng, budget, heads, depth=0):
    if budget <= 1 or depth > 40:
        return ("leaf", rng.randrange(14))
    head, arity = rng.choice(heads)
    if head == "Pow":
        return ("Pow", random_spec(rng, budget - 1, heads, depth + 1), 2 + rng.randrange(2))
    if arity == 1:
        return (head, random_spec(rng, budget - 1, heads, depth + 1))
    arity = min(rng.randrange(2, 6), budget - 1)
    cuts = sorted(rng.sample(range(1, budget - 1), arity - 1)) if budget - 1 > arity else list(range(1, arity))
    sizes = [b - a for a, b in zip([0, *cuts], [*cuts, budget - 1])]
    return (head, *(random_spec(rng, size, heads, depth + 1) for size in sizes))


def build_spec(spec, lib, leaf):
    if spec[0] == "leaf":
        return leaf(spec[1])
    if spec[0] == "Pow":
        return lib["Pow"](build_spec(spec[1], lib, leaf), spec[2])
    return lib[spec[0]](*(build_spec(child, lib, leaf) for child in spec[1:]))


def exprcore_library():
    import exprcore_numbers as nr
    from exprcore.logic import And, Not, Or, false, true
    from exprcore.normalising import normalise
    from exprcore.properties import declare_properties, declare_property
    from exprcore.property_steps import step

    declare_property("is_cancelled_by_a_copy_in_bench")

    @step("is_cancelled_by_a_copy_in_bench", per_argument=True)
    def keep_one_of_an_odd_number(arg, copies):
        return copies % 2

    Toggle = nr.declare_function("Toggle", nr.Many(nr.NumberKind), returns=nr.NumberKind, domain=true)
    declare_properties(Toggle, is_associative=True, is_commutative=True, is_cancelled_by_a_copy_in_bench=True)
    return {
        "Add": nr.Add, "Mul": nr.Mul, "Pow": nr.Pow, "sin": nr.sin, "cos": nr.cos, "log": nr.log,
        "And": And, "Or": Or, "Not": Not, "true": true, "false": false, "Toggle": Toggle,
        "number": nr.NumberKind, "symbol": nr.NumberKind, "boolean": nr.BoolKind, "simplify": normalise,
    }


def sympy_library():
    import sympy
    return {
        "Add": sympy.Add, "Mul": sympy.Mul, "Pow": sympy.Pow, "sin": sympy.sin, "cos": sympy.cos,
        "log": sympy.log, "And": sympy.And, "Or": sympy.Or, "Not": sympy.Not,
        "true": sympy.true, "false": sympy.false, "number": sympy.Integer, "symbol": sympy.Symbol,
        "boolean": sympy.Symbol,
    }


def symengine_library():
    import symengine
    return {
        "Add": symengine.Add, "Mul": symengine.Mul, "Pow": symengine.Pow, "sin": symengine.sin,
        "cos": symengine.cos, "log": symengine.log, "And": symengine.And, "Or": symengine.Or,
        "Not": symengine.Not, "true": symengine.true, "false": symengine.false,
        "number": symengine.Integer, "symbol": symengine.Symbol,
        "boolean": lambda name: symengine.Lt(symengine.Symbol(name), 0),
    }


def builder(family, n, lib):
    X = [lib["symbol"](f"x{i}") for i in range(10)]
    P = [lib["boolean"](f"p{i}") for i in range(10)]
    S = [lib["symbol"](f"s{i:05}") for i in range(max(n, 10))]
    random.Random(SEED).shuffle(S)
    Add, Mul, sin, log = lib["Add"], lib["Mul"], lib["sin"], lib["log"]
    zero, one = lib["number"](0), lib["number"](1)

    def number_leaf(i):
        return X[i] if i < 10 else lib["number"](i - 9)

    def boolean_leaf(i):
        return P[i % 10] if i < 13 else lib["true"]

    if family == "x + y":
        x, y = X[0], X[1]
        return lambda: x + y
    if family == "flat sum":
        terms = S[:n]
        return lambda: Add(*terms)
    if family == "sum built with + in a loop":
        first, rest = S[0], S[1:n]

        def loop():
            e = first
            for s in rest:
                e = e + s
            return e
        return loop
    if family == "deep nesting":
        x, terms = X[0], S[:n]

        def nest():
            e = x
            for s in terms:
                e = sin(e) + s
            return e
        return nest
    if family == "random tree":
        spec = random_spec(random.Random(SEED + n), n, NUMBER_HEADS)
        return lambda: build_spec(spec, lib, number_leaf)
    if family == "repeated subexpressions":
        x, terms = X[0], S[:n]

        def repeated():
            e = x
            for s in terms:
                e = (e + s) * e
            return e
        return repeated
    if family == "may have no value":
        terms = S[: n // 3 + 1]
        return lambda: Add(*[Mul(zero, log(s)) + Mul(zero, sin(s)) + Mul(log(s), one) for s in terms])
    if family == "boolean tree":
        spec = random_spec(random.Random(SEED + n), n, BOOLEAN_HEADS)
        return lambda: build_spec(spec, lib, boolean_leaf)
    if family == "user function with a Python step":
        if "Toggle" not in lib:
            return None
        Toggle, terms = lib["Toggle"], [S[i % (n // 2 + 1)] for i in range(n)]
        return lambda: Toggle(*terms)
    raise ValueError(family)


def measure(function, target):
    start = time.perf_counter_ns()
    function()
    once = time.perf_counter_ns() - start
    loops = max(1, round(target * 1e9 / max(once, 1)))
    repeats = 7 if once * loops < 2e8 else 3
    samples = []
    for _ in range(repeats):
        gc.collect()
        gc.disable()
        try:
            start = time.perf_counter_ns()
            for _ in range(loops):
                function()
            samples.append((time.perf_counter_ns() - start) / loops)
        finally:
            gc.enable()
    return {"min": min(samples), "median": statistics.median(samples), "loops": loops, "repeats": repeats}


def size(e):
    count, pending = 0, [e]
    while pending:
        e = pending.pop()
        count += 1
        pending.extend(e.args)
    return count


def main():
    parser = argparse.ArgumentParser(description="Time simplifying expressions in exprcore, SymPy or SymEngine.")
    parser.add_argument("library", choices=["exprcore", "sympy", "symengine"])
    parser.add_argument("output")
    parser.add_argument("--target", type=float, default=0.2, help="seconds per repeat")
    parser.add_argument("--only", action="append", metavar="FAMILY")
    parser.add_argument("--largest", type=int, default=None, help="skip sizes above this")
    args = parser.parse_args()

    lib = {"exprcore": exprcore_library, "sympy": sympy_library, "symengine": symengine_library}[args.library]()
    rows = []
    for family, sizes in FAMILIES.items():
        if args.only and family not in args.only:
            continue
        for n in sizes:
            if args.largest is not None and n > args.largest:
                continue
            build = builder(family, n, lib)
            if build is None:
                continue
            row = {"family": family, "n": n}
            try:
                raw = build()
                row["nodes"] = size(raw)
                if args.library == "exprcore":
                    simplify = lib["simplify"]
                    row["simplified nodes"] = size(simplify(raw))
                    row["build only"] = measure(build, args.target)
                    row["simplify only"] = measure(lambda: simplify(raw), args.target)
                    row["build and simplify"] = measure(lambda: simplify(build()), args.target)
                else:
                    row["build and simplify"] = measure(build, args.target)
            except RecursionError:
                row["error"] = "RecursionError"
            rows.append(row)
            shown = {key: f"{value['min'] / 1e3:.2f} us" if isinstance(value, dict) else value for key, value in row.items()}
            print(shown, flush=True)
    meta = {
        "library": args.library, "python": sys.version, "machine": platform.node(),
        "sympy cache": os.environ.get("SYMPY_USE_CACHE", "yes"), "affinity": sorted(os.sched_getaffinity(0)),
        "recursion limit": sys.getrecursionlimit(), "label": os.environ.get("BENCH_LABEL"),
    }
    if args.library != "exprcore":
        meta["version"] = __import__(args.library).__version__
    with open(args.output, "w") as f:
        json.dump({"meta": meta, "rows": rows}, f, indent=1)


if __name__ == "__main__":
    main()
