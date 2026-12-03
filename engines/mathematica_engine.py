"""MathematicaEngine reduces with the rules of a system in a Wolfram kernel, reached through wolframclient."""

from __future__ import annotations

import ctypes
import itertools
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Callable

from exprcore.core import Expr, Many, is_lambda
from engines.system import always_holds, rule_holds

__all__ = ["MathematicaEngine", "kernel_path", "stop_kernel"]

_sessions = {}
_contexts = itertools.count(1)
_limits = "$RecursionLimit = 100000, $IterationLimit = 1000000"
_tokens = re.compile(r"[^\s\[\]{},]+|[\[\]{},]")


def kernel_path():
    """The WolframKernel to start: $WOLFRAM_KERNEL, else WolframKernel on the PATH, else /usr/bin/WolframKernel, else None."""
    for path in (os.environ.get("WOLFRAM_KERNEL"), shutil.which("WolframKernel"), "/usr/bin/WolframKernel"):
        if path and os.access(path, os.X_OK):
            return path
    return None


class _DyingWithItsParent(subprocess.Popen):
    """A kernel that Linux kills when the thread that started it ends, so a process leaving by os._exit leaves no kernel."""

    def __init__(self, *args, **kwargs):
        prctl = ctypes.CDLL(None, use_errno=True).prctl
        super().__init__(*args, preexec_fn=lambda: prctl(1, signal.SIGKILL), **kwargs)


def _kernel():
    session = _sessions.get(os.getpid())
    if session is None:
        from wolframclient.evaluation import WolframLanguageSession
        from wolframclient.evaluation.kernel import kernelcontroller

        path = kernel_path()
        if path is None:
            raise RuntimeError("MathematicaEngine found no WolframKernel; set WOLFRAM_KERNEL")
        if sys.platform.startswith("linux"):
            kernelcontroller.Popen = _DyingWithItsParent
        session = WolframLanguageSession(path)
        session.start()
        _sessions[os.getpid()] = session
        threading._register_atexit(stop_kernel)
    return session


def stop_kernel():
    """Stop the kernel this process started, if any; a kernel of the parent of a forked process is left alone."""
    session = _sessions.pop(os.getpid(), None)
    if session is not None:
        process = session.kernel_controller.kernel_proc
        session.terminate()
        session.kernel_controller.join(5)
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()


def _evaluate(code):
    from wolframclient.language import wlexpr

    return _kernel().evaluate(wlexpr(code) if isinstance(code, str) else code)


def _symbols(e):
    return {e} if e.is_symbol else set() if e.is_atom else set().union(*map(_symbols, e.args))


class MathematicaEngine:
    """Each system is loaded once, into its own context of one kernel that the process shares; native maps each function with an evaluate to a Wolfram Language head."""

    native = {}

    def __init__(self, system):
        from wolframclient.language.expression import WLFunction, WLSymbol

        untranslated = [F for F in system.evaluators if F not in self.native]
        if untranslated:
            raise ValueError(
                f"MathematicaEngine cannot evaluate literals of {', '.join(map(repr, untranslated))}: "
                f"{type(self).__name__}.native gives no Wolfram Language head for them"
            )
        heads_of_rules = {r.pattern.head for r in system.rules}
        for F in system.associative:
            if F not in system.commutative and (F in system.evaluators or F in heads_of_rules):
                raise ValueError(
                    f"MathematicaEngine cannot run {F!r}, associative but not commutative: the rules give one "
                    f"orientation only"
                )
        self._function, self._symbol_of = WLFunction, WLSymbol
        self.system = system
        self.context = c = f"ExprCore{next(_contexts)}`"
        self._kinds, self._kind_list, self._atoms, self._atom_list, self._other_list = {}, [], {}, [], []
        self._heads = {F: f"{c}f{i}x{''.join(ch for ch in F.name if ch.isascii() and ch.isalnum())}"
                       for i, F in enumerate(system.functions)}
        self._functions = {head: F for F, head in self._heads.items()}
        self._wl_heads = {F: WLSymbol(head) for F, head in self._heads.items()}
        self._symbol, self._literal, self._other = f"{c}S", f"{c}L", f"{c}O"
        self._wl_symbol, self._wl_literal, self._wl_other = WLSymbol(self._symbol), WLSymbol(self._literal), WLSymbol(self._other)
        self._guarded = {r for r in system.rules if r.erased and always_holds(r, system)}
        self._conditional = [r for r in system.rules if r in self._guarded or not always_holds(r, system)]
        self._wl_foreign = WLSymbol(f"{c}withforeign")
        self.callback_seconds = 0.0
        self._helpers = []
        owned = {head: [] for head in self._heads.values()}
        for F in system.functions:
            owned[self._heads[F]] += self._structure(F)
        for j, r in enumerate(system.rules):
            head, rule = self._rule(j, r)
            owned[head].append(rule)
        attributes = [f"SetAttributes[{self._heads[F]}, Orderless]" for F in system.commutative]
        self._definitions = "; ".join([*attributes, *self._helpers, *self._driver(owned)]) + "; Null"
        self._loaded_in = None
        self._call("Null")

    def _call(self, code):
        session = _kernel()
        if self._loaded_in is not session:
            _evaluate(self._definitions)
            self._loaded_in = session
        return _evaluate(code)

    def close(self):
        """Remove this system's definitions from the kernel."""
        if self._loaded_in is not None and self._loaded_in is _sessions.get(os.getpid()):
            _evaluate(f'Quiet[ClearAll["{self.context}*"]; Remove["{self.context}*"]]')
        self._loaded_in = None

    def _kind(self, kind):
        index = self._kinds.get(kind)
        if index is None:
            index = self._kinds[kind] = len(self._kinds) + 1
            self._kind_list.append(kind)
        return index

    def _other_index(self, F):
        if F not in self._heads:
            self._heads[F] = (self._kind(F.kind.output), len(self._other_list))
            self._other_list.append(F)
        return self._heads[F]

    def _head(self, F):
        head = self._heads.get(F)
        if isinstance(head, str):
            return head
        k, i = self._other_index(F)
        return f"{self._other}[{k},{i}]"

    def _wl_head(self, F):
        head = self._wl_heads.get(F)
        if head is None:
            head = self._wl_heads[F] = self._function(self._wl_other, *self._other_index(F))
        return head

    def _atom_of(self, e):
        atom = self._atoms.get(e)
        if atom is None:
            k = self._kind(e.kind)
            if e.is_literal and type(e.value) is int:
                atom = (self._literal, self._wl_literal, k, e.value)
            else:
                atom = (self._symbol, self._wl_symbol, k, len(self._atom_list))
                self._atom_list.append(e)
            atom = self._atoms[e] = (f"{atom[0]}[{atom[2]},{atom[3]}]", self._function(*atom[1:]))
        return atom

    def to_engine(self, e: Expr):
        """The expression of e, sent as WXF: the kernel's parser reads no deeper than 255; a symbol, a lambda or a non-int literal is an index."""
        term, foreign = self._converted(e)
        return self._function(self._wl_foreign, term) if foreign and self._guarded else term

    def _converted(self, e):
        done, stack, foreign = [], [e], False
        while stack:
            item = stack.pop()
            if isinstance(item, tuple):
                head, n = item
                args = done[len(done) - n:]
                del done[len(done) - n:]
                done.append(self._function(head, *args))
            elif item.is_atom or is_lambda(item):
                done.append(self._atom_of(item)[1])
            else:
                foreign = foreign or not isinstance(self._heads.get(item.head), str)
                stack.append((self._wl_head(item.head), len(item.args)))
                stack.extend(reversed(item.args))
        return done[0], foreign

    def _alternatives(self, kind, inside):
        k = self._kind(kind)
        heads = [f"_{h}" for F, h in self._heads.items() if F in self.system.functions and F.kind.output == kind and F != inside]
        return "|".join([*heads, f"{self._symbol}[{k},_]", f"{self._literal}[{k},_]", f"{self._other}[{k},_][___]"])

    def _template(self, e, variables, parent=None, pattern=False):
        if e.is_symbol and e in variables:
            name = f"{self.context}v{variables.index(e)}"
            if not pattern:
                return name
            flat = parent if parent in self.system.associative else None
            return f"{name}:({self._alternatives(e.kind, flat)})"
        if e.is_atom:
            return self._atom_of(e)[0]
        args = [self._template(a, variables, e.head, pattern) for a in e.args]
        return self._head(e.head) + "[" + ",".join(args) + "]"

    def _rule(self, j, r):
        c, variables, F = self.context, list(r.variables), r.pattern.head
        head = self._heads[F]
        args = [self._template(a, variables, F, True) for a in r.pattern.args]
        replacement = self._template(r.replacement, variables)
        condition = None
        if r in self._conditional:
            names = ",".join(f"{c}v{variables.index(v)}" for v in variables)
            condition = f"{c}holds[{self._conditional.index(r)},{{{names}}}]"
        if r in self._guarded:
            erased = ",".join(f"{c}v{variables.index(v)}" for v in r.erased)
            condition = f"(!{c}foreign || FreeQ[{{{erased}}}, {self._other}[__]] || {condition})"
        if F in self.system.associative and len(args) == 2:
            return head, self._pair(j, r, head, args, replacement, condition)
        if F in self.system.associative:
            args.append(f"{c}r___")
            replacement = f"{head}[{replacement},{c}r]"
        if condition is not None:
            replacement = f"({replacement} /; {condition})"
        return head, (f"{head}[{','.join(args)}]", replacement)

    def _pair(self, j, r, head, args, replacement, condition):
        c, (first, second), variables = self.context, args, list(r.variables)
        shared = _symbols(r.pattern.args[0]) & _symbols(r.pattern.args[1]) & set(variables)
        key = "{" + ",".join(f"{c}v{variables.index(v)}" for v in sorted(shared, key=variables.index)) + "}"
        matched = f"{c}ok[{replacement}]" if condition is None else f"({c}ok[{replacement}] /; {condition})"
        at = f"Position[{c}l, {{p}}, {{{{1}}}}, Heads -> False][[All, 1]]"
        self._helpers.append(
            f"{c}m{j}[{c}l_] := {c}pairs[{c}l, {at.format(p=first)}, "
            f"GroupBy[{at.format(p=second)}, Replace[{c}l[[#]], {second} :> {key}] &], "
            f"Replace[#, {first} :> {key}] &, Replace[{{##}}, {{{first}, {second}}} :> {matched}] &, {r.replacement == r.pattern.args[1]}]"
        )
        return f"{head}[{c}a{j}___]", f"With[{{{c}w = {c}m{j}[{{{c}a{j}}}]}}, {head} @@ {c}w /; {c}w =!= {c}no]"

    def _structure(self, F):
        c, L, head, out = self.context, self._literal, self._heads[F], self._kind(F.kind.output)
        fn = self.native.get(F) if F in self.system.evaluators else None
        if F not in self.system.associative:
            if fn is None:
                return []
            many = [p for p in F.kind.inputs if getattr(p, "family", None) is Many]
            if many and len(F.kind.inputs) == 1:
                return [(f"{head}[{c}s:({L}[{self._kind(many[0].params[0])},_]...)]", f"{L}[{out},{fn} @@ {{{c}s}}[[All, 2]]]")]
            if many:
                raise ValueError(f"MathematicaEngine evaluates {F!r} only with a fixed number of arguments or one variadic parameter")
            params = [f"{L}[{self._kind(p)},{c}p{i}_]" for i, p in enumerate(F.kind.inputs)]
            values = ",".join(f"{c}p{i}" for i in range(len(params)))
            return [(f"{head}[{','.join(params)}]", f"{L}[{out},{fn}[{values}]]")]
        empty = [(f"{head}[]", self._template(r.pattern.args[1], [])) for r in self.system.rules if fn is None
                 and r.pattern.head == F and len(r.pattern.args) == 2 and r.condition is None
                 and r.replacement == r.pattern.args[0] and not _symbols(r.pattern.args[1]) & set(r.variables)][:1]
        if F not in self.system.commutative:
            return [*empty, (f"{head}[{c}a___,{head}[{c}b___],{c}z___]", f"{head}[{c}a,{c}b,{c}z]"), (f"{head}[{c}x_]", f"{c}x")]
        rules = [*empty, (f"{head}[{head}[{c}b___],{c}r___]", f"{head}[{c}b,{c}r]")]
        if fn is not None:
            literal, values = f"{L}[{out},_]", f"Cases[{{{c}s}}, {L}[{out},{c}q_] :> {c}q]"
            merged = f"{head}[{L}[{out},{fn} @@ {values}], Sequence @@ DeleteCases[{{{c}s}}, {literal}]]"
            rules += [
                (f"{head}[]", f"{L}[{out},{fn}[]]"),
                (f"{head}[{L}[{out},{c}p_]]", f"{L}[{out},{fn}[{c}p]]"),
                (f"{head}[{c}s___]", f"({merged} /; Count[{{{c}s}}, {literal}] > 1)"),
            ]
        rules.append((f"{head}[{c}x_]", f"{c}x"))
        return rules

    def _driver(self, owned):
        c = self.context
        holds = (f"{c}holds[{c}i_, {c}b_] := With[{{{c}v = {c}known[{{{c}i, {c}b}}]}}, "
                 f"If[BooleanQ[{c}v], {c}v, Sow[{{{c}i, {c}b}}, {c}tag]; False]]")
        definitions = [
            f"DownValues[{head}] = {{{', '.join(f'HoldPattern[{p}] :> {r}' for p, r in rules)}}}"
            for head, rules in owned.items() if rules
        ]
        text = "ToString[#, InputForm, PageWidth -> Infinity] &"
        run = (f"{c}run[{c}t_, {c}k_, {c}f_, {c}u_] := Block[{{{c}known = {c}k, {c}foreign = {c}f, {_limits}}}, "
               f"Module[{{{c}r, {c}q}}, {{{c}r, {c}q}} = Reap[If[{c}u, Update[]]; {c}t, {c}tag]; "
               f"{c}q = DeleteDuplicates[Flatten[{c}q, 1]]; "
               f"If[{c}q =!= {{}}, {c}last = {c}r]; {text} /@ {{{c}r, {c}q}}]]")
        pairs = (f"{c}pairs[{c}l_, {c}fs_, {c}g_, {c}kf_, {c}t_, {c}keep_] := Module[{{{c}u = ConstantArray[False, Length[{c}l]], "
                 f"{c}c = <||>, {c}s, {c}n, {c}q, {c}o, {c}r}}, {c}r = Reap[Do[If[!{c}u[[{c}i]], "
                 f"{c}q = {c}kf[{c}l[[{c}i]]]; {c}s = Lookup[{c}g, Key[{c}q], {{}}]; {c}n = Lookup[{c}c, Key[{c}q], 1]; "
                 f"While[{c}n <= Length[{c}s] && {c}u[[{c}s[[{c}n]]]], {c}n++]; {c}c[{c}q] = {c}n; "
                 f"While[{c}n <= Length[{c}s], If[{c}s[[{c}n]] =!= {c}i && !{c}u[[{c}s[[{c}n]]]], "
                 f"{c}o = {c}t[{c}l[[{c}i]], {c}l[[{c}s[[{c}n]]]]]; If[Head[{c}o] === {c}ok, "
                 f"{c}u[[{c}i]] = True; If[!{c}keep, {c}u[[{c}s[[{c}n]]]] = True; Sow[First[{c}o], {c}pt]]; Break[]]]; {c}n++]], "
                 f"{{{c}i, {c}fs}}], {c}pt][[2]]; If[FreeQ[{c}u, True], {c}no, Join[Flatten[{c}r, 1], Pick[{c}l, {c}u, False]]]]")
        return [*definitions, holds, pairs, f"SetAttributes[{c}run, HoldFirst]", run]

    def from_engine(self, text: str):
        """The expression, or list of them, of the InputForm text that reduce_term gave, read without recursion."""
        frames, done = [], []
        for token in _tokens.findall(text):
            if token == "[":
                frames.append((done.pop(), len(done)))
            elif token == "{":
                frames.append(("List", len(done)))
            elif token == "]" or token == "}":
                head, start = frames.pop()
                args = done[start:]
                del done[start:]
                done.append(self._built(head, args, text))
            elif token != ",":
                done.append(int(token) if token.lstrip("-").isdigit() else token)
        if len(done) != 1 or frames or isinstance(done[0], str):
            raise ValueError(f"MathematicaEngine got {text[:200]!r} back from the kernel")
        return done[0]

    def _built(self, head, args, text):
        if head == "List":
            return args
        if head == self._symbol:
            return self._atom_list[args[1]]
        if head == self._literal:
            return self._kind_list[args[0] - 1](args[1])
        if head == self._other:
            return ("other", args[1])
        if isinstance(head, tuple):
            return self._other_list[head[1]](*args)
        F = self._functions.get(head)
        if F is None:
            raise ValueError(f"MathematicaEngine got {text[:200]!r} back from the kernel")
        return F(*args)

    def _run(self, term, decided, foreign, again):
        W, S = self._function, self._symbol_of
        known = W(S("Association"), *(W(S("Rule"), [i, list(values)], holds) for i, values, holds in decided))
        return self._call(W(S(f"{self.context}run"), term, known, foreign, again))

    def reduce_term(self, term, ask: Callable[[Expr], bool | None] | None = None) -> str:
        """The InputForm text of the kernel's result of reducing term, an expression that to_engine gave; callback_seconds adds the time spent in rule_holds."""
        foreign = isinstance(term, self._function) and term.head == self._wl_foreign
        term = term.args[0] if foreign else term
        known, decided = set(), []
        result, requests = self._run(term, decided, foreign, False)
        while requests != "{}":
            start, new = time.perf_counter(), False
            for i, bindings in self.from_engine(requests):
                if (i, tuple(bindings)) in known:
                    continue
                known.add((i, tuple(bindings)))
                r = self._conditional[i]
                holds = rule_holds(r, dict(zip(r.variables, bindings)), ask)
                new = new or holds
                decided.append((i, [self._converted(v)[0] for v in bindings], holds))
            self.callback_seconds += time.perf_counter() - start
            if not new:
                break
            result, requests = self._run(self._symbol_of(f"{self.context}last"), decided, foreign, True)
        return result

    def reduce(self, e: Expr, ask: Callable[[Expr], bool | None] | None = None) -> Expr:
        return self.from_engine(self.reduce_term(self.to_engine(e), ask))

