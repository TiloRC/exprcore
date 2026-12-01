"""Time one method over the corpus in this process and write per-case seconds as JSON.

    >>> bucket(3), bucket(12), bucket(200)
    ('1-4', '10-19', '80+')
"""

import json
import os
import sys
import time

METHODS = ("sympy_nocache", "sympy_cache", "exprcore_build", "normalise", "folding", "autosimp", "autosimp_indexed")
BUCKETS = ((4, "1-4"), (9, "5-9"), (19, "10-19"), (39, "20-39"), (79, "40-79"))


def bucket(n):
    for top, name in BUCKETS:
        if n <= top:
            return name
    return "80+"


def _median(values):
    values = sorted(values)
    return values[len(values) // 2]


def _per_case(run, repeats):
    times = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        run()
        times.append(time.perf_counter_ns() - start)
    return times


def measure(method, repeats):
    if method == "sympy_nocache":
        os.environ["SYMPY_USE_CACHE"] = "no"
    import corpus
    cases = corpus.corpus()
    compiled = []
    for case in cases:
        code, leaves = corpus.code_of(case["recipe"])
        compiled.append((compile(code, "<case>", "eval"), leaves, corpus.size(case["recipe"])))
    rows = []
    if method.startswith("sympy"):
        import sympy
        heads = corpus.SYMPY_HEADS
        for code, leaves, n in compiled:
            names = {**heads, **{f"L{i}": corpus.leaf_sympy(leaf) for i, leaf in enumerate(leaves)}}
            times = _per_case(lambda: eval(code, names), repeats)
            rows.append({"size": n, "first": times[0], "rest": _median(times[1:]) if repeats > 1 else times[0]})
        rows.append({"sympy": sympy.__version__})
        return rows
    from autosimp import autosimp, normalise_folding
    from exprcore.normalising.normal_form import normalise
    heads = corpus.EXPRCORE_HEADS
    for code, leaves, n in compiled:
        names = {**heads, **{f"L{i}": corpus.leaf_exprcore(leaf) for i, leaf in enumerate(leaves)}}
        if method == "exprcore_build":
            run = lambda: eval(code, names)
        else:
            e = eval(code, names)
            function = {"normalise": normalise, "folding": normalise_folding, "autosimp": autosimp,
                        "autosimp_indexed": lambda e: autosimp(e, indexed=True)}[method]
            run = lambda: function(e)
        times = _per_case(run, repeats)
        rows.append({"size": n, "first": times[0], "rest": _median(times[1:]) if repeats > 1 else times[0]})
    return rows


if __name__ == "__main__":
    method, repeats, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    with open(out, "w") as f:
        json.dump(measure(method, repeats), f)
