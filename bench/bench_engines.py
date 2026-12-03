import argparse
import csv
import gc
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
from engines.system import OPTIONAL, functions_for, system_of
from exprcore.normalising import normalise
from exprcore.rewriting import rewrite

SIZES = (10, 30, 100, 300, 1000)
FITTED = (100, 300, 1000)
SHOWN = (100, 1000)
CAPS = {"RewriteEngine": 300}
DENSITIES = {"few": 3, "many": 30}
TO_ENGINE, REDUCE_TERM, FROM_ENGINE, CALLBACK_SECONDS, CLOSE = OPTIONAL
PARTS = ("reduce", "in_order", TO_ENGINE, REDUCE_TERM, FROM_ENGINE)
COLUMNS = [
    "engine", "selection", "shape", "size", "density", "status", "detail", "expressions", "nodes", "out_nodes",
    "construct_us", "fixed_us", "total_us", "worst_us", "join_total_us", "meet_total_us",
    *(f"{part}_us" for part in PARTS), "callback_us", "own_us", "totals_us", "heads", "recursion_limit",
]


def _named(*names):
    join, meet, x = _abstract("Join", "Meet", "x")
    found = {F.name: F for F in functions_for(join(meet(x, x), x))}
    return [found[name] for name in names]


JOIN, MEET, SCALE, COUNT_PLUS, COUNT_TIMES = _named("Join", "Meet", "Scale", "CountPlus", "CountTimes")


class RewriteEngine:
    def __init__(self, system):
        self.rules = system.rules

    def reduce(self, e, ask=None):
        return rewrite(e, self.rules, ask)


def maude_engine():
    from engines.maude_engine import MaudeEngine

    return MaudeEngine


def native_maude():
    class NativeMaude(maude_engine()):
        native = {JOIN: "{0} + {1}", MEET: "gcd({0}, {1})", SCALE: "{0} * {1}", COUNT_PLUS: "{0} + {1}", COUNT_TIMES: "{0} * {1}"}

    return NativeMaude


def abstract_mathematica():
    from engines.mathematica_engine import MathematicaEngine

    class AbstractMathematica(MathematicaEngine):
        native = {JOIN: "Plus", MEET: "GCD", SCALE: "Times", COUNT_PLUS: "Plus", COUNT_TIMES: "Times"}

    return AbstractMathematica


OUTSIDE = {"Maude": maude_engine, "MaudeNative": native_maude, "Mathematica": abstract_mathematica}


class StandIn(RewriteEngine):
    def __init__(self, system):
        super().__init__(system)
        self.callback_seconds = 0.0

    def to_engine(self, e):
        return e

    def reduce_term(self, term, ask=None):
        start = time.perf_counter()
        result = rewrite(term, self.rules, ask)
        self.callback_seconds += (time.perf_counter() - start) / 2
        return result

    def from_engine(self, term):
        return term

    def reduce(self, e, ask=None):
        return self.from_engine(self.reduce_term(self.to_engine(e), ask))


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


def best(call, make_inputs, t0, args, clock=None):
    loops = max(1, round(args.target / max(t0, 1e-9)))
    repeats = args.repeats if loops > 1 else max(1, min(args.repeats, int(args.repeats * args.target / max(t0, 1e-9))))
    found = []
    for _ in range(repeats):
        inputs = make_inputs(loops)
        gc.collect()
        gc.disable()
        try:
            before = clock() if clock else 0.0
            start = time.perf_counter()
            for x in inputs:
                call(x)
            elapsed = time.perf_counter() - start
            found.append((elapsed / loops, ((clock() if clock else 0.0) - before) / loops))
        finally:
            gc.enable()
    return min(found)


def timed_once(f, x):
    start = time.perf_counter()
    value = f(x)
    return value, time.perf_counter() - start


def cell(engine_class, selection_name, shape, size, density, args, send):
    selection = _selection(selection_name)
    es = cell_expressions(shape, size, density, args.expressions)
    system = cell_system(es, selection)
    send(("limit", sys.getrecursionlimit(), sum(map(nodes, es)) / len(es)))
    start = time.perf_counter()
    engine = None if engine_class is None else engine_class(system)
    send(("constructed", (time.perf_counter() - start) * 1e6))
    try:
        reduce = (lambda e: normalise(e, **selection)) if engine is None else engine.reduce
        parts = engine is not None and all(hasattr(engine, part) for part in PARTS[2:])
        clock = (lambda: getattr(engine, CALLBACK_SECONDS)) if parts and hasattr(engine, CALLBACK_SECONDS) else None
        firsts, wrong = [], 0
        for i, e in enumerate(es):
            expected = normalise(e, **selection)
            send(("expected", i, nodes(expected), "" if e.is_atom else repr(e.head)))
            first = {}
            result, first["reduce"] = timed_once(reduce, e)
            if engine is not None:
                ordered, first["in_order"] = timed_once(system.in_order, result)
                first["result"] = result
            else:
                ordered = result
            send(("checked", i, ordered == expected))
            wrong += ordered != expected
            if parts:
                term, first["to_engine"] = timed_once(engine.to_engine, e)
                reduced_term, first["reduce_term"] = timed_once(lambda t: engine.reduce_term(t), term)
                back, first["from_engine"] = timed_once(engine.from_engine, reduced_term)
                first["reduced_term"] = reduced_term
                send(("parts", i, system.in_order(back) == expected))
                wrong += system.in_order(back) != expected
            firsts.append(first)
        if wrong:
            return
        send(("fixing",))
        lone = _abstract("s0")[0]
        _, t0 = timed_once(reduce, lone)
        send(("fixed", best(reduce, lambda n: [lone] * n, t0, args)[0] * 1e6))
        for i, e in enumerate(es):
            send(("timing", i))
            first, found = firsts[i], {}
            inputs = {"reduce": e, "in_order": first.get("result"), "to_engine": e, "from_engine": first.get("reduced_term")}
            calls = {"reduce": reduce}
            if engine is not None:
                calls["in_order"] = system.in_order
            if parts:
                calls.update(to_engine=engine.to_engine, from_engine=engine.from_engine)
            for part, f in calls.items():
                found[part] = best(f, lambda n, x=inputs[part]: [x] * n, first[part], args)[0] * 1e6
            if parts:
                fresh = lambda n: [engine.to_engine(e) for _ in range(n)]
                seconds, callback = best(lambda t: engine.reduce_term(t), fresh, first["reduce_term"], args, clock)
                found["reduce_term"] = seconds * 1e6
                if clock is not None:
                    found["callback"] = callback * 1e6
            send(("timed", i, found))
    finally:
        if hasattr(engine, CLOSE):
            getattr(engine, CLOSE)()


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
    if message[0] in ("fixing", "timing"):
        return max(30.0, 3 * args.limit + 40 * args.repeats * args.target * len(PARTS))
    return args.limit


def medians(timed, heads, outs, shape):
    totals = [t["reduce"] + t.get("in_order", 0.0) for t in timed]
    row = dict(
        out_nodes=f"{statistics.median(outs):g}", total_us=f"{statistics.median(totals):.2f}", worst_us=f"{max(totals):.2f}",
        totals_us=";".join(f"{t:.2f}" for t in totals), heads=";".join(heads),
    )
    for part in (*PARTS, "callback"):
        values = [t[part] for t in timed if part in t]
        if values:
            row[f"{part}_us"] = f"{statistics.median(values):.2f}"
    if all("callback" in t for t in timed):
        row["own_us"] = f"{statistics.median(t['reduce_term'] - t['callback'] for t in timed):.2f}"
    if shape == "wide":
        for name, column in (("Join", "join_total_us"), ("Meet", "meet_total_us")):
            chosen = [t for t, head in zip(totals, heads) if head == name]
            if chosen:
                row[column] = f"{statistics.median(chosen):.2f}"
    return row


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
    timed, heads, outs, wrong, last, phase = [], [], [], {"checked": set(), "parts": set()}, None, "loading"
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
            elif kind == "expected":
                outs.append(last[2])
                heads.append(last[3])
            elif kind in wrong and not last[2]:
                wrong[kind].add(last[1])
            elif kind == "fixed":
                row["fixed_us"] = f"{last[1]:.2f}"
            elif kind == "timed":
                timed.append(last[2])
            elif kind == "error":
                row.update(status=last[1], detail=f"{last[2]} (after {phase})" if last[2] else f"after {phase}")
                break
            elif kind == "done":
                if wrong["checked"]:
                    row.update(status=f"disagree {len(wrong['checked'])}/{args.expressions}")
                elif wrong["parts"]:
                    row.update(status=f"parts disagree {len(wrong['parts'])}/{args.expressions}")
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
        row.update(medians(timed, heads, outs, key[1]))
    return row


def engines_named(names):
    found = {"normalise": None, "RewriteEngine": RewriteEngine, "standin": StandIn}
    for name, make in OUTSIDE.items():
        if name in names:
            try:
                found[name] = make()
            except Exception as error:
                found[name] = f"not available ({type(error).__name__})"
    unknown = [name for name in names if name not in found]
    if unknown:
        raise SystemExit(f"unknown engines {unknown}; known: {[*found, *OUTSIDE]}")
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


def above_fixed(cells):
    rows = [cells.get(size, {}) for size in FITTED]
    found = [(number(row.get("reduce_us")), number(row.get("fixed_us"))) for row in rows]
    if any(row.get("status") != "ok" or None in pair for row, pair in zip(rows, found)):
        return None, "-"
    if any(number(row["out_nodes"]) < 0.1 * number(row["nodes"]) for row in rows):
        return None, "collapse"
    if any(reduce - fixed < 0.25 * fixed for reduce, fixed in found):
        return None, "fixed"
    return [(size, reduce - fixed) for size, (reduce, fixed) in zip(FITTED, found)], None


def exponent(cells):
    points, reason = above_fixed(cells)
    if points is None:
        return reason
    if abs(slope(points[:2]) - slope(points[1:])) > 0.5:
        return "bend"
    return f"{slope(points):.2f}"


def local_slopes(cells):
    points, reason = above_fixed(cells)
    if points is None:
        return reason
    return f"{slope(points[:2]):.2f}, {slope(points[1:]):.2f}"


def table(header, lines):
    widths = [max(len(str(line[i])) for line in [header, *lines]) for i in range(len(header))]
    return ["  ".join(str(value).ljust(width) for value, width in zip(line, widths)).rstrip() for line in [header, *lines]]


def per_node(row, column):
    value = number(row.get(column))
    return "" if value is None else f"{value / int(row['size']):.3f}"


def median_worst(row):
    if row is None:
        return ""
    if row["status"] != "ok":
        return row["status"]
    return f"{per_node(row, 'total_us')} / {per_node(row, 'worst_us')}"


def share_line(rows, size):
    ok = [row for row in rows if int(row["size"]) == size and row["status"] == "ok" and number(row.get("total_us"))]
    pieces = {
        "own": lambda row: number(row.get("own_us")),
        "callback": lambda row: number(row.get("callback_us")),
        "to_engine+from_engine": lambda row: (number(row.get("to_engine_us")) or 0) + (number(row.get("from_engine_us")) or 0) or None,
        "in_order": lambda row: number(row.get("in_order_us")),
    }
    said = []
    for name, value in pieces.items():
        shares = [value(row) / number(row["total_us"]) for row in ok if value(row) is not None]
        if shares:
            said.append(f"{name} {statistics.median(shares):.0%} ({min(shares):.0%}-{max(shares):.0%})")
    if not said:
        return None
    return f"size {size}: " + ", ".join(said) + f" of total, median (range) over {len(ok)} cells"


def report(rows, engines, args, sizes, elapsed, caps):
    base = args.recursion_limit or sys.getrecursionlimit()
    retried = [row for row in rows if row["recursion_limit"] != base]
    rows = [row for row in rows if row["recursion_limit"] == base]
    by = {}
    for row in rows:
        by.setdefault((row["engine"], row["selection"], row["shape"], row["density"]), {})[int(row["size"])] = row
    keys = [(s, shape, d) for s in _SELECTIONS for shape in _SHAPES for d in DENSITIES if any(key[1:] == (s, shape, d) for key in by)]
    names = [name for name in engines if not isinstance(engines[name], str)]
    shown = [size for size in SHOWN if size in sizes] or [max(sizes)]
    text = [
        "exprcore rewriting engines on random expressions over Join, Meet (any number of arguments) and Scale (two)",
        f"bench/bench_engines.py {' '.join(sys.argv[1:])}",
        f"{time.strftime('%Y-%m-%d %H:%MZ', time.gmtime())} on {platform.node()}, Python {platform.python_version()}, sizes {', '.join(map(str, sizes))}, "
        f"{args.expressions} expressions per cell, best of {args.repeats} repeats of {args.target * 1e3:g} ms "
        f"(a call slower than {args.repeats * args.target * 1e3:g} ms is timed once), limit {args.limit:g} s per reduction, "
        f"recursion limit {base}, took {elapsed / 60:.1f} min",
        "few and many: 3 and 30 distinct symbols; each cell runs in its own process, checked against normalise before it is timed",
        "Maude: MaudeEngine as it is (literals evaluated by Python hooks); MaudeNative: integer literals evaluated by Maude's +, gcd, *",
        "Mathematica: MathematicaEngine with native Plus, GCD, Times",
        "",
        "Columns, each the median over the expressions of a cell of their best times, in us:",
        "reduce: engine.reduce(e); in_order: system.in_order of its result, which normalise does not need; total: reduce + in_order",
        "worst: the total of the slowest expression of the cell; join_total, meet_total (wide cells): the total over the Join-headed "
        "and over the Meet-headed expressions only",
        "to_engine, reduce_term, from_engine: the three parts of reduce, timed alone; callback: the time reduce_term spends in Python "
        "called back by the engine (callback_seconds); own: reduce_term - callback",
        "For Maude and MaudeNative, own is Maude itself (with the term copy and the crossing into the hooks); to_engine, from_engine "
        "and callback are the shim's Python; in_order is the benchmark's. For Mathematica, own is the kernel with the transfer of the term",
        "fixed: reduce of a lone symbol, once per cell",
        f"exponent: least-squares slope of log(reduce - fixed) against log size over sizes {', '.join(map(str, FITTED))}; none is given "
        "where it would not mean growth:",
        "  collapse: the result has fewer than 10% of the input's nodes at one of those sizes; fixed: reduce - fixed is under a quarter "
        "of fixed at one of them; bend: the slopes 100-300 and 300-1000 differ by more than 0.5 (each engine's table gives both); "
        "-: a size is missing or not ok",
    ]
    for name, cap in caps.items():
        if name in names:
            text.append(f"{name} runs sizes up to {cap} only; its exponent is therefore -")
    text.append("a cell whose smaller size timed out is skipped: status 'skipped'; a cell whose engine failed to load, other than by ValueError, is run again once")
    for size in shown:
        text += ["", f"total us/node at size {size}: median / worst expression"]
        lines = [[s, shape, d, *(median_worst(by.get((name, s, shape, d), {}).get(size)) for name in names)] for s, shape, d in keys]
        text += table(["selection", "shape", "density", *names], lines)
    text += ["", f"exponent of reduce - fixed over sizes {', '.join(map(str, FITTED))}"]
    lines = [[s, shape, d, *(exponent(by.get((name, s, shape, d), {})) for name in names)] for s, shape, d in keys]
    text += table(["selection", "shape", "density", *names], lines)
    if "wide" in {row["shape"] for row in rows}:
        text += ["", "wide cells: total us/node over the Join-headed / the Meet-headed expressions"]
        lines = []
        for s, _, d in [key for key in keys if key[1] == "wide"]:
            for size in shown:
                line = [s, d, size]
                for name in names:
                    row = by.get((name, s, "wide", d), {}).get(size)
                    line.append("" if row is None else row["status"] if row["status"] != "ok" else
                                f"{per_node(row, 'join_total_us') or '-'} / {per_node(row, 'meet_total_us') or '-'}")
                lines.append(line)
        text += table(["selection", "density", "size", *names], lines)
    for name, engine in engines.items():
        text += ["", name]
        if isinstance(engine, str):
            text.append(engine)
            continue
        own = [row for row in rows if row["engine"] == name]
        fixed = [number(row.get("fixed_us")) for row in own if number(row.get("fixed_us")) is not None]
        if fixed:
            text.append(f"fixed us: median {statistics.median(fixed):.1f}, range {min(fixed):.1f}-{max(fixed):.1f} over the cells of sizes "
                        f"{', '.join(str(size) for size in sizes if any(int(row['size']) == size and row.get('fixed_us') for row in own))}")
        for size in shown:
            line = share_line(own, size)
            if line:
                text.append(line)
        columns = [c for c in ("total", "worst", "reduce", "in_order", "to_engine", "reduce_term", "callback", "own", "from_engine", "fixed")
                   if any(row.get(f"{c}_us") for row in own)]
        lines = []
        for s, shape, d in keys:
            cells = by.get((name, s, shape, d), {})
            for size in shown:
                row = cells.get(size)
                if row is None:
                    continue
                values = [row.get(f"{c}_us", "") for c in columns] if row["status"] == "ok" else [row["status"], *[""] * (len(columns) - 1)]
                lines.append([s, shape, d, size, *values, local_slopes(cells) if size == shown[0] else ""])
        text += table(["selection", "shape", "density", "size", *(f"{c} us" for c in columns), "slopes 100-300, 300-1000"], lines)
    failed = [row for row in rows if row["status"] != "ok" and not isinstance(engines.get(row["engine"]), str)]
    if failed:
        text += ["", "cells not timed"]
        text += table(["engine", "selection", "shape", "size", "density", "status", "detail"],
                      [[row[c] for c in ("engine", "selection", "shape", "size", "density", "status", "detail")] for row in failed])
    if retried:
        text += ["", f"cells that raised RecursionError at recursion limit {base}, rerun at {args.retry_recursion}"]
        lines = [[row[c] for c in ("engine", "selection", "shape", "size", "density", "status")] + [median_worst(row) if row["status"] == "ok" else ""]
                 for row in retried]
        text += table(["engine", "selection", "shape", "size", "density", "status", "total us/node median / worst"], lines)
    return "\n".join(text) + "\n"


def run(engines, args, sizes, selections=None, shapes=None, progress=True, caps=None):
    rows = []
    keys = [(s, shape, d) for s in (selections or _SELECTIONS) for shape in (shapes or _SHAPES) for d in DENSITIES]
    for name, engine in engines.items():
        start = time.perf_counter()
        for s, shape, d in keys:
            timed_out = None
            for size in sizes:
                if size > (caps or {}).get(name, size):
                    continue
                key = (s, shape, size, d)
                if timed_out is not None:
                    rows.append(dict(zip(("engine", "selection", "shape", "size", "density"), (name, *key)), status="skipped",
                                     detail=f"timeout at {timed_out}", expressions=args.expressions,
                                     recursion_limit=args.recursion_limit or sys.getrecursionlimit()))
                    continue
                rows.append(run_cell(name, engine, key, args))
                if rows[-1]["status"] not in ("ok", "ValueError") and "(after limit" in rows[-1]["detail"]:
                    rows[-1] = run_cell(name, engine, key, args)
                if rows[-1]["status"] == "RecursionError" and args.retry_recursion:
                    rows.append(run_cell(name, engine, key, argparse.Namespace(**{**vars(args), "recursion_limit": args.retry_recursion})))
                if rows[-1]["status"] == "timeout":
                    timed_out = size
        if progress:
            print(f"{name}: {len(keys)} keys in {time.perf_counter() - start:.0f} s", file=sys.stderr, flush=True)
    return rows


class Wrong(StandIn):
    def reduce_term(self, term, ask=None):
        join, wrong = _abstract("Join", "wrong")
        return join(super().reduce_term(term, ask), wrong)


class Split(Wrong):
    reduce = RewriteEngine.reduce


class Slow(StandIn):
    def reduce_term(self, term, ask=None):
        time.sleep(60)


class Deep(StandIn):
    def reduce_term(self, term, ask=None):
        return self.reduce_term(term, ask)


PAIRS = (250, 500, 1000, 2000)
PAIRS_COLUMNS = ["engine", "n", "status", "reduce_ms", "own_ms", "callback_ms"]


def pairs_expression(n):
    arguments = list(_abstract(*(f"s{i}" for i in range(n // 2)))) * 2
    random.Random(f"pairs {n}").shuffle(arguments)
    return JOIN(*arguments)


def pairs_child(connection, engine_class, n):
    os.setpgrp()
    try:
        e = pairs_expression(n)
        system = cell_system([e], {})
        engine = engine_class and engine_class(system)
        connection.send(("loaded",))
        result, seconds = timed_once(engine.reduce if engine else normalise, e)
        if system.in_order(result) != normalise(e):
            raise ValueError("disagrees with normalise")
        connection.send(("reduced", seconds))
        if hasattr(engine, TO_ENGINE):
            term = engine.to_engine(e)
            engine.callback_seconds = 0.0
            _, seconds = timed_once(engine.reduce_term, term)
            connection.send(("own", seconds - engine.callback_seconds, engine.callback_seconds))
    except BaseException as error:
        connection.send(("error", type(error).__name__))
    connection.close()


def run_pairs(engines, args):
    rows = []
    for name, engine in engines.items():
        for n in PAIRS:
            row = {"engine": name, "n": n, "status": engine if isinstance(engine, str) else "ok"}
            rows.append(row)
            if isinstance(engine, str):
                continue
            ours, theirs = multiprocessing.Pipe(duplex=False)
            process = multiprocessing.get_context("fork").Process(target=pairs_child, args=(theirs, engine, n))
            process.start()
            theirs.close()
            wait = max(60.0, args.limit)
            while ours.poll(wait):
                try:
                    message = ours.recv()
                except EOFError:
                    break
                wait = args.limit
                if message[0] == "reduced":
                    row["reduce_ms"] = f"{message[1] * 1e3:.1f}"
                elif message[0] == "own":
                    row.update(own_ms=f"{message[1] * 1e3:.1f}", callback_ms=f"{message[2] * 1e3:.1f}")
                elif message[0] == "error":
                    row["status"] = message[1]
            else:
                row["status"] = "timeout"
            os.killpg(process.pid, signal.SIGKILL)
            process.join()
            ours.close()
            print(row, file=sys.stderr)
    return rows


def pairs_report(rows, args):
    lines = [[row.get(column, "") for column in PAIRS_COLUMNS] for row in rows]
    return "\n".join([
        f"pairs: Join of n arguments over n/2 symbols, each twice, shuffled; one reduction each, limit {args.limit:.0f} s; "
        "own is reduce_term less callback_ms", "", *table(PAIRS_COLUMNS, lines), "",
    ])


def check(args):
    for shape in _SHAPES:
        for size in (10, 11, *SIZES):
            assert {nodes(e) for e in cell_expressions(shape, size, "few", 4)} == {size}, (shape, size)
    args.expressions, args.limit, args.retry_recursion = 2, 2.0, 3000
    engines = {
        "normalise": None, "RewriteEngine": RewriteEngine, "standin": StandIn,
        "wrong": Wrong, "split": Split, "slow": Slow, "deep": Deep, "gone": "not available",
    }
    rows = run(engines, args, (10, 30, 100), ["identity"], ["tree", "wide"], progress=False, caps={"RewriteEngine": 30})
    status = {(row["engine"], row["shape"], row["size"]): row["status"] for row in rows if row["density"] == "few"}
    assert all(status[name, "tree", size] == "ok" for name in ("normalise", "standin") for size in (10, 30, 100)), status
    assert ("RewriteEngine", "tree", 100) not in status and status["RewriteEngine", "tree", 30] == "ok", status
    assert status["split", "tree", 10] == "parts disagree 2/2", status
    assert status["wrong", "tree", 100] == "disagree 2/2" and status["slow", "tree", 10] == "timeout", status
    assert status["slow", "tree", 30] == status["slow", "tree", 100] == "skipped", status
    assert status["deep", "tree", 10] == "RecursionError" and status["gone", "tree", 10] == "not available", status
    assert [row["recursion_limit"] for row in rows if row["engine"] == "deep"] == [1000, 3000] * 12, rows
    standin = [row for row in rows if row["engine"] == "standin"]
    for row in standin:
        callback, term, own = (number(row[f"{c}_us"]) for c in ("callback", "reduce_term", "own"))
        assert 0 < callback < term and own > 0 and number(row["fixed_us"]) > 0, row
        totals = list(map(float, row["totals_us"].split(";")))
        assert number(row["worst_us"]) == max(totals) and abs(number(row["total_us"]) - statistics.median(totals)) < 0.01, row
    wide = [row for row in rows if row["shape"] == "wide" and row["status"] == "ok"]
    assert all(row.get("join_total_us") or row.get("meet_total_us") for row in wide), wide
    assert all(not row.get("join_total_us") for row in rows if row["shape"] == "tree"), rows
    grown = {size: dict(status="ok", nodes=size, out_nodes=size, fixed_us=10.0, reduce_us=10.0 + size ** 1.5) for size in FITTED}
    assert exponent(grown) == "1.50", grown
    assert exponent({**grown, 300: {**grown[300], "out_nodes": 20}}) == "collapse"
    assert exponent({**grown, 100: {**grown[100], "fixed_us": 900}}) == "fixed"
    assert exponent({**grown, 1000: {**grown[1000], "reduce_us": 10.0 + 1000 ** 2.5}}) == "bend"
    assert exponent({**grown, 1000: {**grown[1000], "status": "timeout"}}) == "-"
    text = report(rows, engines, args, (10, 30, 100), 0.0, {"RewriteEngine": 30})
    assert "identity   tree   few" in text and "disagree 2/2" in text and "rerun at 3000" in text, text
    assert "skipped" in text and "own" in text and "Join-headed" in text and "RewriteEngine runs sizes up to 30" in text, text
    print("self-check passed")


def main():
    parser = argparse.ArgumentParser(description="Compare exprcore's rewriting engines on random expressions.")
    parser.add_argument("--engines", default="normalise,RewriteEngine,Maude,MaudeNative,Mathematica", help="comma separated; also standin")
    parser.add_argument("--quick", action="store_true", help="sizes 10 and 100, 2 expressions, short repeats")
    parser.add_argument("--out", default=str(ROOT / "bench" / "engine_results"), help="writes OUT.csv and OUT.txt")
    parser.add_argument("--expressions", type=int, default=5, help="expressions per cell")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--target", type=float, default=0.02, help="seconds per repeat")
    parser.add_argument("--limit", type=float, default=10.0, help="seconds per reduction")
    parser.add_argument("--recursion-limit", type=int, default=0, help="sys.setrecursionlimit in each cell; 0 keeps it")
    parser.add_argument("--retry-recursion", type=int, default=20000, help="rerun a cell that raised RecursionError at this limit")
    parser.add_argument("--selections", help="comma separated subset of " + ",".join(_SELECTIONS))
    parser.add_argument("--shapes", help="comma separated subset of " + ",".join(_SHAPES))
    parser.add_argument("--sizes", help="comma separated subset of " + ",".join(map(str, SIZES)))
    parser.add_argument("--check", action="store_true", help="run the self-check")
    parser.add_argument("--extra", choices=["pairs"], help="run only this extra measurement")
    args = parser.parse_args()
    if args.extra == "pairs":
        rows = run_pairs(engines_named(args.engines.split(",")), args)
        with open(f"{args.out}.csv", "w", newline="") as file:
            writer = csv.DictWriter(file, PAIRS_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        Path(f"{args.out}.txt").write_text(pairs_report(rows, args))
        return
    if args.check:
        args.repeats, args.target = 2, 0.002
        check(args)
        return
    sizes = tuple(int(size) for size in args.sizes.split(",")) if args.sizes else SIZES
    if args.quick:
        sizes, args.expressions, args.repeats, args.target, args.limit = (10, 100), 2, 2, 0.002, 2.0
    engines = engines_named(args.engines.split(","))
    start = time.perf_counter()
    rows = run(engines, args, sizes, args.selections and args.selections.split(","), args.shapes and args.shapes.split(","), caps=CAPS)
    elapsed = time.perf_counter() - start
    with open(f"{args.out}.csv", "w", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    Path(f"{args.out}.txt").write_text(report(rows, engines, args, sizes, elapsed, CAPS))
    print(f"wrote {args.out}.csv and {args.out}.txt in {elapsed / 60:.1f} min", file=sys.stderr)


if __name__ == "__main__":
    main()
