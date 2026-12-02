import argparse
import csv
import gc
import importlib
import math
import multiprocessing
import os
import platform
import random
import signal
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engines.conformance import SELECTIONS as _SELECTIONS
from engines.conformance import SHAPES as _SHAPES
from engines.conformance import abstract as _abstract
from engines.conformance import random_expression as _random_expression
from engines.conformance import selection as _selection
from engines.system import functions_for, system_of
from exprcore.normalising import normalise
from exprcore.rewriting import rewrite

SIZES = (10, 100, 1000)
DENSITIES = {"few": 3, "many": 30}
PARTS = ("to_engine", "reduce", "from_engine", "in_order")
OUTSIDE = {"Maude": ("engines.maude_engine", "MaudeEngine"), "Mathematica": ("engines.mathematica_engine", "MathematicaEngine")}
COLUMNS = [
    "engine", "selection", "shape", "size", "density", "status", "detail", "expressions", "nodes",
    "construct_us", *(f"{part}_us" for part in PARTS), "total_us", "totals_us", "round_trip_us", "batch_us",
    "recursion_limit",
]


class RewriteEngine:
    def __init__(self, system):
        self.rules = system.rules

    def reduce(self, e, ask=None):
        return rewrite(e, self.rules, ask)


class StandIn(RewriteEngine):
    def to_engine(self, e):
        return e

    def reduce_term(self, term, ask=None):
        return self.reduce(term, ask)

    def from_engine(self, term):
        return term

    def reduce_many(self, es, ask=None):
        return [self.reduce(e, ask) for e in es]

    def round_trip(self):
        return None


def nodes(e):
    stack, count = [e], 0
    while stack:
        e = stack.pop()
        count += 1
        if not e.is_atom:
            stack.extend(e.args)
    return count


def cell_expressions(shape, size, density, count):
    symbols = _abstract(*(f"s{i}" for i in range(DENSITIES[density])))
    return [_random_expression(random.Random(f"{shape} {size} {density} {i}"), size, shape, symbols) for i in range(count)]


def cell_system(es, selection):
    functions = {}
    for e in es:
        functions.update(dict.fromkeys(functions_for(e, **selection)))
    return system_of(*functions, **selection)


def pipeline(engine, system, selection):
    if engine is None:
        return [("reduce", lambda e: normalise(e, **selection), False)]
    if not hasattr(engine, "to_engine"):
        return [("reduce", engine.reduce, False), ("in_order", system.in_order, False)]
    return [
        ("to_engine", engine.to_engine, False), ("reduce", engine.reduce_term, True),
        ("from_engine", engine.from_engine, False), ("in_order", system.in_order, False),
    ]


def run_through(steps, e, upto):
    for _, f, _ in steps[:upto]:
        e = f(e)
    return e


def best(call, make_inputs, t0, args):
    loops = max(1, round(args.target / max(t0, 1e-9)))
    repeats = args.repeats if loops > 1 else max(1, min(args.repeats, int(args.repeats * args.target / max(t0, 1e-9))))
    times = []
    for _ in range(repeats):
        inputs = make_inputs(loops)
        gc.collect()
        gc.disable()
        try:
            start = time.perf_counter()
            for x in inputs:
                call(x)
            times.append((time.perf_counter() - start) / loops)
        finally:
            gc.enable()
    return min(times)


def kernel_round_trip(engine):
    if hasattr(engine, "round_trip"):
        return engine.round_trip
    if hasattr(engine, "session"):
        from wolframclient.language import wlexpr

        return lambda: engine.session.evaluate(wlexpr("Null"))
    return None


def cell(engine_class, selection_name, shape, size, density, args, send):
    selection = _selection(selection_name)
    es = cell_expressions(shape, size, density, args.expressions)
    system = cell_system(es, selection)
    send(("limit", sys.getrecursionlimit(), sum(map(nodes, es)) / len(es)))
    start = time.perf_counter()
    engine = None if engine_class is None else engine_class(system)
    send(("constructed", (time.perf_counter() - start) * 1e6))
    try:
        steps = pipeline(engine, system, selection)
        expected, first = [], []
        for i, e in enumerate(es):
            expected.append(normalise(e, **selection))
            send(("expected", i))
            values, times = [e], []
            for _, f, _ in steps:
                start = time.perf_counter()
                values.append(f(values[-1]))
                times.append(time.perf_counter() - start)
            first.append(times)
            send(("checked", i, values[-1] == expected[i]))
        for i, e in enumerate(es):
            send(("timing", i))
            parts = {}
            for k, (part, f, fresh) in enumerate(steps):
                given = run_through(steps, e, k)
                make = (lambda n, k=k: [run_through(steps, e, k) for _ in range(n)]) if fresh else (lambda n, given=given: [given] * n)
                parts[part] = best(f, make, first[i][k], args) * 1e6
            send(("timed", i, parts))
        if engine is not None and hasattr(engine, "reduce_many"):
            send(("batching",))
            start = time.perf_counter()
            results = engine.reduce_many(es)
            t0 = time.perf_counter() - start
            wrong = sum(system.in_order(r) != x for r, x in zip(results, expected))
            send(("batch", best(lambda given: engine.reduce_many(given), lambda n: [es] * n, t0, args) * 1e6 / len(es), wrong))
        trip = kernel_round_trip(engine)
        if trip is not None:
            send(("tripping",))
            start = time.perf_counter()
            trip()
            send(("round_trip", best(lambda _: trip(), lambda n: [None] * n, time.perf_counter() - start, args) * 1e6))
    finally:
        for name in ("close", "terminate"):
            if hasattr(engine, name):
                getattr(engine, name)()
                break


def child(connection, engine_class, key, args):
    os.setpgrp()
    if args.recursion_limit:
        sys.setrecursionlimit(args.recursion_limit)
    try:
        cell(engine_class, *key, args, connection.send)
        connection.send(("done",))
    except BaseException as error:
        connection.send(("error", type(error).__name__, str(error).splitlines()[0][:120] if str(error) else ""))
    connection.close()


def waiting(message, args):
    if message is None:
        return max(30.0, args.limit)
    if message[0] == "limit":
        return max(60.0, args.limit)
    if message[0] in ("timing", "batching", "tripping"):
        return max(30.0, 3 * args.limit + 40 * args.repeats * args.target * len(PARTS))
    return args.limit


def run_cell(engine_name, engine_class, key, args):
    row = dict(zip(("engine", "selection", "shape", "size", "density"), (engine_name, *key)))
    row.update(status="ok", detail="", expressions=args.expressions, recursion_limit=args.recursion_limit or sys.getrecursionlimit())
    if isinstance(engine_class, str):
        row.update(status=engine_class)
        return row
    ours, theirs = multiprocessing.Pipe(duplex=False)
    process = multiprocessing.get_context("fork").Process(target=child, args=(theirs, engine_class, key, args))
    process.start()
    theirs.close()
    timed, wrong, last, phase = [], 0, None, "loading"
    try:
        while True:
            if not ours.poll(waiting(last, args)):
                row.update(status="timeout", detail=f"after {phase}")
                break
            try:
                last = ours.recv()
            except EOFError:
                process.join()
                row.update(status=f"crashed ({process.exitcode})", detail=f"after {phase}")
                break
            kind = last[0]
            if kind != "error":
                phase = " ".join(map(str, last[:2]))
            if kind == "limit":
                row.update(recursion_limit=last[1], nodes=f"{last[2]:.1f}")
            elif kind == "constructed":
                row["construct_us"] = f"{last[1]:.1f}"
            elif kind == "checked":
                wrong += not last[2]
            elif kind == "timed":
                if wrong:
                    row.update(status=f"disagree {wrong}/{args.expressions}")
                    break
                timed.append(last[2])
            elif kind == "batch":
                row["batch_us"] = f"{last[1]:.2f}" if not last[2] else f"disagree {last[2]}/{args.expressions}"
            elif kind == "round_trip":
                row["round_trip_us"] = f"{last[1]:.2f}"
            elif kind == "error":
                row.update(status=last[1], detail=f"{last[2]} (after {phase})" if last[2] else f"after {phase}")
                break
            elif kind == "done":
                if wrong:
                    row.update(status=f"disagree {wrong}/{args.expressions}")
                break
    finally:
        if process.is_alive():
            os.killpg(process.pid, signal.SIGKILL)
        process.join()
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        ours.close()
    if row["status"] == "ok":
        for part in PARTS:
            values = [t[part] for t in timed if part in t]
            if values:
                row[f"{part}_us"] = f"{statistics.median(values):.2f}"
        totals = [sum(t.values()) for t in timed]
        row.update(total_us=f"{statistics.median(totals):.2f}", totals_us=";".join(f"{t:.2f}" for t in totals))
    return row


def engines_named(names):
    found = {"normalise": None, "RewriteEngine": RewriteEngine, "standin": StandIn}
    for name, (module, attribute) in OUTSIDE.items():
        try:
            found[name] = getattr(importlib.import_module(module), attribute)
        except Exception as error:
            found[name] = f"not available ({type(error).__name__})"
    unknown = [name for name in names if name not in found]
    if unknown:
        raise SystemExit(f"unknown engines {unknown}; known: {list(found)}")
    return {name: found[name] for name in names}


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def slope(points):
    xs, ys = [math.log(x) for x, _ in points], [math.log(y) for _, y in points]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


def summary(rows, sizes):
    by = {}
    for row in rows:
        by.setdefault((row["engine"], row["selection"], row["shape"], row["density"]), {})[int(row["size"])] = row
    out = {}
    for key, cells in by.items():
        times = {size: number(cells[size].get("total_us")) for size in sizes if size in cells}
        ok = [(size, t) for size, t in times.items() if cells[size]["status"] == "ok" and t]
        failed = [f"{size}: {cells[size]['status']}" for size in sizes if size in cells and cells[size]["status"] != "ok"]
        middle = cells.get(100, {"status": "-"})
        per_node = f"{times[100] / 100:.3f}" if middle["status"] == "ok" else middle["status"]
        exponent = f"{slope(ok):.2f}" if len(ok) >= 2 else "-"
        fitted = "-".join(str(size) for size, _ in ok) if len(ok) >= 2 else ""
        parts = {part: number(middle.get(f"{part}_us")) or 0.0 for part in PARTS}
        total = sum(parts.values())
        share = f"{(parts['to_engine'] + parts['from_engine']) / total:.0%}" if total and middle["status"] == "ok" else "-"
        batch = number(middle.get("batch_us"))
        trip = number(middle.get("round_trip_us"))
        out[key] = dict(
            per_node=per_node, exponent=exponent, fitted=fitted if fitted != "-".join(map(str, sizes)) else "",
            failed="; ".join(failed), share=share, batch=f"{batch / 100:.3f}" if batch is not None else (middle.get("batch_us") or "-"),
            trip=f"{trip:.1f}" if trip is not None else "-",
        )
    return out


def table(header, lines):
    widths = [max(len(str(line[i])) for line in [header, *lines]) for i in range(len(header))]
    return ["  ".join(str(value).ljust(width) for value, width in zip(line, widths)).rstrip() for line in [header, *lines]]


def report(rows, engines, args, sizes, elapsed):
    base = args.recursion_limit or sys.getrecursionlimit()
    retried = [row for row in rows if row["recursion_limit"] != base]
    rows = [row for row in rows if row["recursion_limit"] == base]
    found = summary(rows, sizes)
    keys = [(s, shape, d) for s in _SELECTIONS for shape in _SHAPES for d in DENSITIES]
    text = [
        "exprcore rewriting engines on random expressions over Join, Meet (any number of arguments) and Scale (two)",
        f"bench/bench_engines.py {' '.join(sys.argv[1:])}",
        f"{time.strftime('%Y-%m-%d %H:%M')} on {platform.node()}, Python {platform.python_version()}, "
        f"{args.expressions} expressions per cell, best of {args.repeats} repeats of {args.target * 1e3:g} ms, "
        f"limit {args.limit:g} s per reduction, recursion limit {args.recursion_limit or sys.getrecursionlimit()}, "
        f"took {elapsed / 60:.1f} min",
        "us/node: microseconds per node at size 100, median over the expressions of a cell of the best time, all parts",
        f"exponent: slope of log time against log size over sizes {', '.join(map(str, sizes))}, least squares",
        "conversion: share of to_engine and from_engine in the time at size 100",
        "few and many: 3 and 30 distinct symbols",
        "",
        "us/node at size 100 (exponent)",
    ]
    names = [name for name in engines if not isinstance(engines[name], str)]
    lines = []
    for s, shape, d in keys:
        line = [s, shape, d]
        for name in names:
            got = found.get((name, s, shape, d))
            line.append("" if got is None else f"{got['per_node']} ({got['exponent']})")
        lines.append(line)
    text += table(["selection", "shape", "density", *names], lines)
    for name, engine in engines.items():
        text += ["", name]
        if isinstance(engine, str):
            text.append(engine)
            continue
        own = [row for row in rows if row["engine"] == name]
        outside, many, trip = (any(row.get(column) for row in own) for column in ("to_engine_us", "batch_us", "round_trip_us"))
        header = ["selection", "shape", "density", "us/node", "exponent", "fitted on", "failed"]
        header += ["conversion"] if outside else []
        header += ["batch us/node"] if many else []
        header += ["round trip us"] if trip else []
        lines = []
        for s, shape, d in keys:
            got = found.get((name, s, shape, d))
            if got is None:
                continue
            line = [s, shape, d, got["per_node"], got["exponent"], got["fitted"], got["failed"]]
            line += [got["share"]] if outside else []
            line += [got["batch"]] if many else []
            line += [got["trip"]] if trip else []
            lines.append(line)
        text += table(header, lines)
    if retried:
        text += ["", f"cells that raised RecursionError at recursion limit {base}, rerun at {args.retry_recursion}"]
        lines = [
            [row[c] for c in ("engine", "selection", "shape", "size", "density", "status")]
            + [f"{number(row['total_us']) / int(row['size']):.3f}" if row.get("total_us") else ""]
            for row in retried
        ]
        text += table(["engine", "selection", "shape", "size", "density", "status", "us/node"], lines)
    return "\n".join(text) + "\n"


def run(engines, args, sizes, selections=None, shapes=None, progress=True):
    rows = []
    keys = [
        (s, shape, size, d) for s in (selections or _SELECTIONS) for shape in (shapes or _SHAPES)
        for size in sizes for d in DENSITIES
    ]
    for name, engine in engines.items():
        start = time.perf_counter()
        for key in keys:
            rows.append(run_cell(name, engine, key, args))
            if rows[-1]["status"] == "RecursionError" and args.retry_recursion:
                rows.append(run_cell(name, engine, key, argparse.Namespace(**{**vars(args), "recursion_limit": args.retry_recursion})))
        if progress:
            print(f"{name}: {len(keys)} cells in {time.perf_counter() - start:.0f} s", file=sys.stderr, flush=True)
    return rows


class Wrong(StandIn):
    def reduce_term(self, term, ask=None):
        join, wrong = _abstract("Join", "wrong")
        return join(self.reduce(term, ask), wrong)


class Slow(StandIn):
    def reduce_term(self, term, ask=None):
        time.sleep(60)


class Deep(StandIn):
    def reduce_term(self, term, ask=None):
        return self.reduce_term(term, ask)


def check(args):
    for shape in _SHAPES:
        for size in (10, 11, 100, 1000):
            assert {nodes(e) for e in cell_expressions(shape, size, "few", 4)} == {size}, (shape, size)
    args.expressions, args.limit, args.retry_recursion = 2, 2.0, 3000
    engines = {
        "normalise": None, "RewriteEngine": RewriteEngine, "standin": StandIn,
        "wrong": Wrong, "slow": Slow, "deep": Deep, "gone": "not available",
    }
    rows = run(engines, args, (10, 100), ["identity"], ["tree"], progress=False)
    status = {(row["engine"], row["size"]): row["status"] for row in rows if row["density"] == "few"}
    assert all(status[name, size] == "ok" for name in ("normalise", "RewriteEngine", "standin") for size in (10, 100)), status
    assert status["wrong", 100] == "disagree 2/2" and status["slow", 10] == "timeout", status
    assert status["deep", 10] == "RecursionError" and status["gone", 10] == "not available", status
    assert [row["recursion_limit"] for row in rows if row["engine"] == "deep"] == [1000, 3000] * 4, rows
    standin = [row for row in rows if row["engine"] == "standin"]
    assert all(None not in (number(row["to_engine_us"]), number(row["batch_us"]), number(row["round_trip_us"])) for row in standin), standin
    text = report(rows, engines, args, (10, 100), 0.0)
    assert "identity   tree   few" in text and "disagree 2/2" in text and "rerun at 3000" in text, text
    print("self-check passed")


def main():
    parser = argparse.ArgumentParser(description="Compare exprcore's rewriting engines on random expressions.")
    parser.add_argument("--engines", default="normalise,RewriteEngine,Maude,Mathematica", help="comma separated; also standin")
    parser.add_argument("--quick", action="store_true", help="sizes 10 and 100, 2 expressions, short repeats")
    parser.add_argument("--out", default=str(ROOT / "bench" / "engine_results"), help="writes OUT.csv and OUT.txt")
    parser.add_argument("--expressions", type=int, default=5, help="expressions per cell")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--target", type=float, default=0.03, help="seconds per repeat")
    parser.add_argument("--limit", type=float, default=10.0, help="seconds per reduction")
    parser.add_argument("--recursion-limit", type=int, default=0, help="sys.setrecursionlimit in each cell; 0 keeps it")
    parser.add_argument("--retry-recursion", type=int, default=20000, help="rerun a cell that raised RecursionError at this limit")
    parser.add_argument("--selections", help="comma separated subset of " + ",".join(_SELECTIONS))
    parser.add_argument("--shapes", help="comma separated subset of " + ",".join(_SHAPES))
    parser.add_argument("--check", action="store_true", help="run the self-check")
    args = parser.parse_args()
    if args.check:
        args.repeats, args.target = 2, 0.002
        check(args)
        return
    sizes = SIZES
    if args.quick:
        sizes, args.expressions, args.repeats, args.target, args.limit = (10, 100), 2, 2, 0.002, 2.0
    engines = engines_named(args.engines.split(","))
    start = time.perf_counter()
    rows = run(engines, args, sizes, args.selections and args.selections.split(","), args.shapes and args.shapes.split(","))
    elapsed = time.perf_counter() - start
    with open(f"{args.out}.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    Path(f"{args.out}.txt").write_text(report(rows, engines, args, sizes, elapsed))
    print(f"wrote {args.out}.csv and {args.out}.txt in {elapsed / 60:.1f} min", file=sys.stderr)


if __name__ == "__main__":
    main()
