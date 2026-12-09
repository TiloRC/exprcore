import argparse
import importlib
import json
import sys
import timeit
from fractions import Fraction

STATEMENTS = [
    ("Add(x, y, z)", "Add(x, y, z)", 1),
    ("x + y", "x + y", 1),
    ("x * y", "x * y", 1),
    ("x < y", "x < y", 1),
    ("sin(x) * y < z", "sin(x) * y < z", 1),
    ("Eq(x + y, z).lhs", "Eq(x + y, z).lhs", 1),
    ("a == b, 90 nodes deep", "a == b", 1),
    ("hash(a), 90 nodes deep", "hash(a)", 1),
    ('symbol("x", NumberKind)', 'symbol("x", NumberKind)', 1),
    ("NumberKind(3)", "NumberKind(3)", 1),
    ("NumberKind(Fraction(1, 2))", "NumberKind(half)", 1),
    ("NumberKind(Fraction(4, 2))", "NumberKind(whole)", 1),
    ("x + 1", "x + 1", 1),
    ("x * half + 2", "x * half + 2", 1),
    ("repr of a sum of x, 2 rationals and 8 integers", "repr(literals)", 1),
    ("sum of 1000 terms with +, per term", "e = x\nfor _ in thousand: e = e + y", 1000),
]


def namespace(nr):
    if hasattr(nr, "accept_plain_values"):
        nr.accept_plain_values(nr.NumberKind)
    x, y, z = nr.symbols("x y z", nr.NumberKind)

    def deep():
        e = x
        for _ in range(30):
            e = nr.sin(e) * y + z
        return e

    return {
        "Add": nr.Add, "Eq": nr.Eq, "sin": nr.sin, "NumberKind": nr.NumberKind, "symbol": nr.symbol,
        "x": x, "y": y, "z": z,
        "half": Fraction(1, 2), "whole": Fraction(4, 2),
        "literals": nr.Add(x, Fraction(1, 2), Fraction(-3, 4), *range(8)),
        "a": deep(), "b": deep(),
        "thousand": range(1000),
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
    return results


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
    print(f"{'ns per operation':<{width}}  {'min':>8}  {'max':>8}")
    for label, times in results.items():
        print(f"{label:<{width}}  {min(times):>8.1f}  {max(times):>8.1f}")


if __name__ == "__main__":
    main()
