"""Print per-size medians of the timing runs and their ratios to SymPy."""

import glob
import json
import statistics
import sys
from collections import defaultdict

from timing import BUCKETS, METHODS, bucket

ORDER = [name for _, name in BUCKETS] + ["80+", "all"]


def load(out):
    per = defaultdict(lambda: defaultdict(list))
    for path in glob.glob(f"{out}/*.json"):
        method = path.rsplit("/", 1)[1].split(".")[0]
        rows = [row for row in json.load(open(path)) if "size" in row]
        for i, row in enumerate(rows):
            per[method][i].append(row)
    return per


def table(out):
    per = load(out)
    sizes = [row[0]["size"] for _, row in sorted(per["normalise"].items())]
    values = {}
    for method in METHODS:
        for field in ("first", "rest"):
            case_medians = [statistics.median(r[field] for r in per[method][i]) for i in range(len(sizes))]
            values[method, field] = case_medians
    lines = []
    columns = [("sympy_nocache", "rest"), ("sympy_cache", "first"), ("sympy_cache", "rest"),
               ("exprcore_build", "rest"), ("normalise", "rest"), ("folding", "rest"), ("autosimp", "rest"), ("autosimp_indexed", "rest")]
    head = ["size", "cases"] + [f"{m} {f}" for m, f in columns] + ["normalise / sympy", "autosimp / sympy",
                                                                     "build+autosimp / sympy", "indexed / sympy"]
    lines.append("| " + " | ".join(head) + " |")
    lines.append("|" + "---|" * len(head))
    for name in ORDER:
        idx = [i for i, n in enumerate(sizes) if name == "all" or bucket(n) == name]
        if not idx:
            continue
        med = {c: statistics.median(values[c][i] for i in idx) / 1000 for c in columns}
        ratio = lambda key: statistics.median(values[key][i] / values["sympy_nocache", "rest"][i] for i in idx)
        both = statistics.median((values["exprcore_build", "rest"][i] + values["autosimp", "rest"][i])
                                 / values["sympy_nocache", "rest"][i] for i in idx)
        cells = [name, str(len(idx))] + [f"{med[c]:.1f}" for c in columns]
        cells += [f"{ratio(('normalise', 'rest')):.2f}", f"{ratio(('autosimp', 'rest')):.2f}", f"{both:.2f}",
                  f"{ratio(('autosimp_indexed', 'rest')):.2f}"]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(table(sys.argv[1]))
