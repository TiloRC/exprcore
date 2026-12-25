"""Sort every case by the cheapest layer that matches SymPy, and every case no layer matches by what would fix it."""

import json
import re
import sys
from collections import defaultdict


def reached(row, ask):
    m = row["match"]
    if m[f"normalise/{ask}"]:
        return "properties alone (normalise)"
    if m[f"folding/{ask}"]:
        return "needs literal folding beside non-literals"
    if m[f"rules/{ask}"]:
        return "needs rules"
    if m[f"own domains/{ask}"]:
        return "needs copies combined under the domains they carry"
    return None


def _subclass(row):
    source, sympy_form, out = row["source"], row["sympy"], row["outputs"]["own domains/true"]
    symbol_free = not re.search(r"\b[a-z]\b", source.replace("pi", ""))
    if re.search(r"(sin|cos)\(Add\(.*pi", out):
        return "other: sin or cos of a sum with a multiple of pi (needs a sequence variable and the parity of the coefficient)"
    if symbol_free:
        return "other: numeric, blocked because normalise merges a literal into a rational power of itself (2*2**(1/2) -> 2**(3/2))"
    if "Pow(Pow(" in out:
        return "other: power of a power with a non-integer outer exponent (needs a branch predicate on the exponents)"
    if "Pow(0," in out:
        return "other: SymPy's 0**(2*x) -> 0**x"
    if re.search(r"Pow\(Mul\((-?\d|Rational)", out):
        return "other: number taken out of a rational power (needs a positivity predicate and integer roots)"
    if re.search(r"Pow\(\d+, [a-z]\).*Pow\(\d+, [a-z]\)", out):
        return "other: numeric bases with one exponent multiplied (2**x*3**x -> 6**x)"
    if re.search(r"(sin|cos)\(Add\(", out):
        return "other: sign of a sum inside sin or cos (SymPy's could_extract_minus_sign convention)"
    if "exp(" in out and "Pow(exp(" in out:
        return "other: power of exp with a symbolic exponent (needs a realness predicate)"
    return "other: unsorted"


def _ask_only_subclass(row):
    source = row["source"]
    if re.search(r"\bI\b|\bE\b|pi|cos\(\d|sin\(\d", source):
        return "ask=True only: needs facts about constants (I, E, pi, cos(2) are nonzero; re(I) = 0)"
    if re.search(r"0\*|\*0\b", source):
        return "ask=True only: the condition is implied by another term of the same sum or product"
    return "ask=True only: needs a fact about a symbol that SymPy also needs (sound, undecidable here)"


def mismatch_class(row):
    if row["sympy_unsound"]:
        if row["match"]["own domains/true"]:
            return "SymPy unsound (matches once ask=True)"
        return "SymPy unsound, and differs even with ask=True"
    if row["match"]["own domains/true"]:
        return _ask_only_subclass(row)
    fixed = row.get("fixed_by") or []
    if len(fixed) >= 1:
        return "needs " + fixed[0] if len(fixed) == 1 else "needs any of: " + "; ".join(fixed)
    if row.get("fixed_by_all"):
        return "needs several procedures together"
    return _subclass(row)


def main(path, ask="none", examples=2):
    rows = [row for row in json.load(open(path)) if "match" in row]
    layers = defaultdict(list)
    classes = defaultdict(list)
    for row in rows:
        layer = reached(row, ask)
        if layer is not None:
            layers[layer].append(row)
        else:
            classes[mismatch_class(row)].append(row)
    show = lambda row: f"`{row['source'][:70]}` → SymPy `{row['sympy'][:50]}`"
    print(f"Matched, by the cheapest layer that matches (ask={ask}):\n")
    print("| layer | cases | examples |\n|---|---|---|")
    for name, group in layers.items():
        sample = [r for r in group if r["size"] > 2][:examples] or group[:examples]
        print(f"| {name} | {len(group)} | " + "; ".join(show(r) for r in sample) + " |")
    print(f"\nNot matched by autosimp (ask={ask}), by class:\n")
    print("| class | cases | examples (autosimp gives) |\n|---|---|---|")
    for name, group in sorted(classes.items(), key=lambda item: -len(item[1])):
        sample = sorted(group, key=lambda r: r["size"])[:examples]
        out = lambda r: r["outputs"][f"own domains/{ask}"][:60]
        print(f"| {name} | {len(group)} | " + "; ".join(f"{show(r)}, autosimp `{out(r)}`" for r in sample) + " |")


if __name__ == "__main__":
    main(*sys.argv[1:])
