import argparse
import gc
import importlib
import json
import os
import random
import sys
import timeit
from fractions import Fraction
from functools import cmp_to_key

STATEMENTS = [
    ("Add(x, y, z)", "Add(x, y, z)", 1),
    ("x + y", "x + y", 1),
    ("x * y", "x * y", 1),
    ("x < y", "x < y", 1),
    ("sin(x) * y < z", "sin(x) * y < z", 1),
    ("Eq(x + y, z).lhs", "Eq(x + y, z).lhs", 1),
    ("a == b, 90 nodes deep", "a == b", 1),
    ("hash(a), 90 nodes deep", "hash(a)", 1),
    ('NumberKind("x")', 'NumberKind("x")', 1),
    ("NumberKind(3)", "NumberKind(3)", 1),
    ("NumberKind(Fraction(1, 2))", "NumberKind(half)", 1),
    ("NumberKind(Fraction(4, 2))", "NumberKind(whole)", 1),
    ("x + 1", "x + 1", 1),
    ("x * half + 2", "x * half + 2", 1),
    ("repr of a sum of x, 2 rationals and 8 integers", "repr(literals)", 1),
    ("sum of 1000 terms with +, per term", "e = x\nfor _ in thousand: e = e + y", 1000),
    ("sort 200 polynomial terms", "sorted(polynomial, key=order)", 1),
    ("sort 200 terms sharing a long prefix", "sorted(shared_prefix, key=order)", 1),
    ("sort 50 left-nested sums 40 deep", "sorted(nested, key=order)", 1),
    ("sort 200 polynomial terms with rational coefficients", "sorted(rational, key=order)", 1),
    ("dict of 1000 terms, per insert and lookup of a twin", "table = dict.fromkeys(terms)\nfor e in twins: table[e]", 1000),
    ("== of equal 1500-node trees built separately", "big == big_twin", 1),
    ("normalise a sum of 100 polynomial terms", "normalise(polynomial_sum)", 1),
    ("sort 200 polynomial terms in the core", "sort_in_core(polynomial)", 1),
    ("sort 200 terms sharing a long prefix in the core", "sort_in_core(shared_prefix)", 1),
    ("sort 50 left-nested sums 40 deep in the core", "sort_in_core(nested)", 1),
    ("sort 200 sorted polynomial terms in the core", "sort_in_core(polynomial_sorted)", 1),
    ("first of each of 1000 terms and their twins in the core, per term", "first_of_each(terms_and_twins)", 2000),
]

SIZES = [
    ("resident bytes per x * y, 200000 kept", "x * y", 200000),
    ("resident bytes per Mul(3, x**5, z), 100000 kept", "Mul(3, x**5, z)", 100000),
]

UNITS = {label: "bytes" for label, _, _ in SIZES}


def namespace(nr):
    from exprcore.core import _compare_expressions, _compiled
    from exprcore.normalising import normalise

    x, y, z = (nr.NumberKind(name) for name in "xyz")
    symbols = [nr.NumberKind(f"v{i}") for i in range(50)]

    def deep():
        e = x
        for _ in range(30):
            e = nr.sin(e) * y + z
        return e

    def polynomial(seed, coefficient=lambda chosen: chosen.randint(-9, 9)):
        chosen = random.Random(seed)
        return [
            nr.Mul(coefficient(chosen), nr.Pow(x, chosen.randint(0, 9)), nr.Pow(y, chosen.randint(0, 9)))
            for _ in range(200)
        ]

    def left_nested(inner, depth=40):
        e = inner
        for _ in range(depth):
            e = nr.Add(e, x)
        return e

    def big_tree():
        return nr.Add(*(nr.Mul(i, nr.Pow(symbols[i % 50], i), nr.sin(nr.Add(x, i))) for i in range(150)))

    shared_prefix = [nr.Add(nr.sin(nr.sin(nr.sin(x))), i) for i in range(200)]
    nested = [left_nested(symbol) for symbol in symbols]
    random.Random(1).shuffle(shared_prefix)
    random.Random(2).shuffle(nested)
    order = cmp_to_key(_compare_expressions)
    terms = list(dict.fromkeys(nr.Mul(i, nr.Pow(symbols[i % 50], i % 7), z) for i in range(1000)))

    return {
        "Add": nr.Add, "Mul": nr.Mul, "Eq": nr.Eq, "sin": nr.sin, "NumberKind": nr.NumberKind,
        "x": x, "y": y, "z": z,
        "half": Fraction(1, 2), "whole": Fraction(4, 2),
        "literals": nr.Add(x, Fraction(1, 2), Fraction(-3, 4), *range(8)),
        "a": deep(), "b": deep(),
        "thousand": range(1000),
        "order": order,
        "sort_in_core": getattr(_compiled, "_sorted_expressions", lambda items: sorted(items, key=order)),
        "first_of_each": getattr(_compiled, "_first_of_each", lambda items: list(dict.fromkeys(items))),
        "polynomial_sorted": sorted(polynomial(0), key=order),
        "terms_and_twins": terms + [nr.Mul(*e.args) for e in terms],
        "rational": polynomial(4, lambda chosen: Fraction(chosen.randint(1, 9), chosen.randint(2, 9))),
        "polynomial": polynomial(0), "shared_prefix": shared_prefix, "nested": nested,
        "terms": terms, "twins": [nr.Mul(*e.args) for e in terms],
        "big": big_tree(), "big_twin": big_tree(),
        "normalise": normalise, "polynomial_sum": nr.Add(*polynomial(3)[:100]),
    }


def measure(nr, repeats, target, only=None):
    names = namespace(nr)
    results = {}
    for label, statement, operations in STATEMENTS:
        if only and label not in only:
            continue
        timer = timeit.Timer(statement, globals=dict(names))
        loops, seconds = timer.autorange()
        loops = max(1, round(loops * target / seconds))
        timer.timeit(loops)
        times = timer.repeat(repeats, loops)
        results[label] = [t / loops / operations * 1e9 for t in times]
    for label, expression, count in SIZES:
        if only and label not in only:
            continue
        code = compile(expression, label, "eval")
        gc.collect()
        before = resident_bytes()
        kept = [eval(code, names) for _ in range(count)]
        results[label] = [(resident_bytes() - before) / count]
        del kept
    return results


def resident_bytes():
    with open("/proc/self/statm") as statm:
        return int(statm.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")


def main():
    parser = argparse.ArgumentParser(description="Time building, comparing and hashing expressions.")
    parser.add_argument("--module", default="exprcore_numbers")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--target", type=float, default=0.1, help="seconds per repeat")
    parser.add_argument(
        "--only", action="append", metavar="LABEL",
        help="time only the operation with this label; can be given more than once",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    results = measure(
        importlib.import_module(args.module), args.repeats, args.target, args.only
    )
    if args.json:
        json.dump(results, sys.stdout)
        return
    width = max(len(label) for label in results)
    print(f"{'per operation':<{width}}  {'unit':>5}  {'min':>8}  {'max':>8}")
    for label, times in results.items():
        print(f"{label:<{width}}  {UNITS.get(label, 'ns'):>5}  {min(times):>8.1f}  {max(times):>8.1f}")


if __name__ == "__main__":
    main()
