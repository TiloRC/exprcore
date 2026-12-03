"""MaudeEngine loads a system as a Maude functional module and reduces with its equations modulo assoc and comm."""

from __future__ import annotations

import itertools
import re
import weakref
from time import perf_counter

import maude

from exprcore.core import Kind, Many, is_lambda
from engines.system import always_holds, rule_holds

__all__ = ["MaudeEngine"]

_modules = itertools.count()
_retired = []
_started = []


def _start():
    if not _started:
        maude.init(advise=False)
        _started.append(True)


def _word(text):
    return re.sub(r"[^A-Za-z0-9]", "", text)


def _is_function(e):
    return e.is_constant and e.kind.inputs is not None


def _is_plain(kind):
    return isinstance(kind, Kind) and kind.family is None


def _functions_of(e, found):
    if e.is_atom:
        return
    if _is_function(e.head):
        found.setdefault(e.head, None)
    for arg in e.args:
        _functions_of(arg, found)


def _literals_of(e, found):
    if e.is_atom:
        if not e.is_symbol and not _is_function(e):
            found.setdefault(e, None)
        return
    for arg in e.args:
        _literals_of(arg, found)


def _arguments_of_variadic(e, excluded, variadic):
    if e.is_atom:
        return
    for arg in e.args:
        if arg.is_symbol and variadic(e.head):
            excluded[arg].add(e.head)
        _arguments_of_variadic(arg, excluded, variadic)


def _key(e):
    return (e, repr(e.value)) if e.is_literal and type(e.value) is not int else e


def _applied(name, arguments):
    return f"{name}({', '.join(arguments)})" if arguments else name


def _folded(args, pair):
    result = args[-1]
    for a in reversed(args[:-1]):
        result = pair(a, result)
    return result


class _Hook(maude.Hook):
    def __init__(self, engine, run):
        super().__init__()
        self.engine, self.answer = engine, run

    def run(self, term, data):
        start = perf_counter()
        try:
            return self.answer(term)
        finally:
            self.engine.callback_seconds += perf_counter() - start


class _Foreign(Exception):
    pass


class MaudeEngine:
    """Reduce with Maude: each kind a sort, each variadic associative function a binary op with assoc (and comm)."""

    native = {}
    deepest = 2000
    remembered = 5000

    def __init__(self, system):
        heads_of_rules = {r.pattern.head for r in system.rules}
        for F in system.associative:
            if F not in system.commutative and (F in system.evaluators or F in heads_of_rules):
                raise ValueError(
                    f"MaudeEngine cannot run {F!r}, associative but not commutative: the rules give one orientation only"
                )
        _start()
        self.system = system
        self._ask = None
        self._error = None
        self._running = 0
        self.callback_seconds = 0.0
        self._atoms, self._atom_index, self._int_literals = [], {}, {}
        self._functions = self._gather_functions()
        self._shapes = {F: self._shape(F) for F in self._functions}
        self._kinds = self._gather_kinds()
        self._sort = {kind: f"K{i}x{_word(repr(kind))}" for i, kind in enumerate(self._kinds)}
        self._op = {F: f"f{i}x{_word(F.name)}" for i, F in enumerate(self._functions)}
        self._variadic = {F for F, shape in self._shapes.items() if shape == "variadic"}
        self._back = self._names_back()
        self._plain = _Loaded(self, guarded=False)
        self._kept, self._generation = len(self._atoms), 0
        guarded = any(r.erased and always_holds(r, system) for r in system.rules)
        self._mixed = None if guarded else self._plain

    def _gather_functions(self):
        found = dict.fromkeys(self.system.functions)
        for r in self.system.rules:
            _functions_of(r.pattern, found)
            _functions_of(r.replacement, found)
        return tuple(found)

    def _shape(self, F):
        params, output = F.kind.inputs, F.kind.output
        associative, commutative = F in self.system.associative, F in self.system.commutative
        kinds = [p.params[0] if isinstance(p, Kind) and p.family is Many else p for p in params]
        if not all(map(_is_plain, [*kinds, output])):
            raise ValueError(
                f"MaudeEngine cannot run {F!r} of kind {F.kind!r}: a kind of a family is not a sort; it would take "
                f"a sort for each member of the family met, or sorts with parameters"
            )
        variadic = any(p is not k for p, k in zip(params, kinds))
        if associative:
            if not (variadic and len(params) == 1 and kinds[0] is output):
                raise ValueError(
                    f"MaudeEngine cannot run {F!r} as associative: Maude's assoc needs any number of arguments "
                    f"of the kind it returns, and no others"
                )
            return "variadic"
        if variadic:
            if commutative:
                raise ValueError(
                    f"MaudeEngine cannot run {F!r} as commutative but not associative: Maude's comm is for "
                    f"binary operators, and {F!r} takes any number of arguments"
                )
            return "free"
        if commutative and (len(params) != 2 or params[0] is not params[1]):
            raise ValueError(f"MaudeEngine cannot run {F!r} as commutative: Maude's comm needs two arguments of one kind")
        return "fixed"

    def _gather_kinds(self):
        kinds = {}
        for F in self._functions:
            for p in F.kind.inputs:
                kinds.setdefault(p.params[0] if p.family is Many else p, None)
            kinds.setdefault(F.kind.output, None)
        for r in self.system.rules:
            for v in r.variables:
                kinds.setdefault(v.kind, None)
            for e in (r.pattern, r.replacement):
                found = {}
                _literals_of(e, found)
                kinds.update(dict.fromkeys(a.kind for a in found))
        return tuple(kinds)

    def _names_back(self):
        back = {"other": ("atom", None), "otherapply": ("apply", None), "noargs": ("end", None), "otherarg": ("arg", None)}
        for kind, s in self._sort.items():
            back.update({
                f"{s}int": ("int", kind), f"{s}lit": ("atom", None), f"{s}atom": ("atom", None),
                f"{s}apply": ("apply", None), f"{s}arg": ("arg", None),
            })
        for F, name in self._op.items():
            back[name] = (self._shapes[F] if self._shapes[F] == "free" else "function", F)
            back[f"{name}empty"] = ("empty", F)
        return back

    def _atom(self, e):
        key = _key(e)
        i = self._atom_index.get(key)
        if i is None:
            i = self._atom_index[key] = len(self._atoms)
            self._atoms.append(e)
        return i

    def _forget(self):
        for e in self._atoms[self._kept:]:
            del self._atom_index[_key(e)]
        del self._atoms[self._kept:]
        self._generation += 1
        self._int_literals.clear()
        for loaded in {self._plain, self._mixed} - {None}:
            loaded.integers.clear()
            loaded.atom_terms.clear()

    def to_engine(self, e):
        """The Maude term of e: each symbol, literal, foreign head or Lambda an index into a table of this engine, which reduce may clear."""
        term = self._term(e)
        term.generation = self._generation
        return term

    def _current(self, term):
        if getattr(term, "generation", self._generation) != self._generation:
            raise ValueError("MaudeEngine cannot use a term made before reduce cleared its table of atoms: call to_engine again")

    def _term(self, e):
        if self._mixed is self._plain:
            return self._plain.term(e)
        try:
            return self._plain.term(e, pure=True)
        except _Foreign:
            if self._mixed is None:
                self._mixed = _Loaded(self, guarded=True)
            return self._mixed.term(e)

    def reduce_term(self, term, ask=None):
        """term reduced by Maude, where a conditional rule asks rule_holds with this ask."""
        self._current(term)
        term = term.copy()
        before = self._ask, self._error
        self._ask, self._error = ask, None
        self._running += 1
        try:
            term.reduce()
            error = self._error
        finally:
            self._ask, self._error = before
            self._running -= 1
        if error is not None:
            raise error
        term.generation = self._generation
        return term

    def from_engine(self, term):
        self._current(term)
        done, stack = [], [term]
        while stack:
            term = stack.pop()
            if type(term) is tuple:
                make, k = term
                args = done[k:]
                del done[k:]
                done.append(make(*args))
                continue
            how, data = self._back[str(term.symbol())]
            if how == "function":
                children = list(term.arguments())
            elif how == "empty":
                children = []
            elif how == "free":
                [args] = term.arguments()
                children = self._listed(args)
            elif how == "apply":
                index, args = term.arguments()
                data, children = self._atoms[index.toInt()], self._listed(args)
            else:
                [index] = term.arguments()
                done.append(self._int_literal(data, int(str(index))) if how == "int" else self._atoms[index.toInt()])
                continue
            stack.append((data, len(done)))
            stack.extend(reversed(children))
        [e] = done
        return e

    def _int_literal(self, kind, n):
        e = self._int_literals.get((kind, n))
        if e is None:
            e = self._int_literals[kind, n] = kind(n)
        return e

    def _listed(self, term):
        args = []
        while self._back[str(term.symbol())][0] == "arg":
            first, term = term.arguments()
            args.append(first)
        return args

    def reduce(self, e, ask=None):
        if not self._running and len(self._atoms) + len(self._plain.atom_terms) > self.remembered:
            self._forget()
        return self.from_engine(self.reduce_term(self.to_engine(e), ask))

    def _failed(self, error):
        if self._error is None:
            self._error = error


class _Loaded:
    def __init__(self, engine, guarded):
        self.engine, self.guarded = engine, guarded
        self.system = engine.system
        self.name = _retired.pop() if _retired else f"EXPRCORE-ENGINE-{next(_modules)}"
        self.integers, self.atom_terms, self.hook_runs = {}, {}, {}
        text = self.module_text()
        maude.input(text)
        self.module = maude.getModule(self.name)
        if self.module is None:
            raise ValueError(f"Maude did not load the module for {self.system!r}:\n{text}")
        self.find_symbols()
        self.hooks = [_Hook(engine, run) for run in self.hook_runs.values()]
        for name, hook in zip(self.hook_runs, self.hooks):
            maude.connectEqHook(name, hook)
        weakref.finalize(engine, _retired.append, self.name)

    def hook_name(self, name, run):
        hook = f"{_word(self.name)}{name}"
        self.hook_runs[hook] = run
        return hook

    def module_text(self):
        e = self.engine
        self.excluding = {}
        rules = [self.rule_text(i, r) for i, r in enumerate(self.system.rules)]
        lines = [
            f"fmod {self.name} is", "  protecting INT .", "  sorts Other Args .", "  op other : Nat -> Other [ctor] .",
            "  op otherapply : Nat Args -> Other [ctor] .", "  op noargs : -> Args [ctor] .",
            "  op otherarg : Other Args -> Args [ctor] .",
        ]
        for kind, s in e._sort.items():
            lines += [
                f"  sorts {s} {s}base {s}lit {s}maybe .", f"  subsorts {s}lit < {s}base < {s} < {s}maybe .",
                f"  op {s}int : Int -> {s}lit [ctor] .", f"  op {s}lit : Nat -> {s}lit [ctor] .",
                f"  op {s}atom : Nat -> {s}base [ctor] .", f"  op {s}none : -> {s}maybe [ctor] .",
                f"  op {s}apply : Nat Args -> {s}base [ctor] .", f"  op {s}arg : {s} Args -> Args [ctor] .",
            ]
        for (kind, excluded), name in self.excluding.items():
            others = [f"{e._op[G]}app" for G in e._variadic if G.kind.output is kind and G not in excluded]
            lines += [f"  sort {name} .", f"  subsorts {' '.join([f'{e._sort[kind]}base', *others])} < {name} < {e._sort[kind]} ."]
        for F, name in e._op.items():
            lines += self.function_text(F, name)
        lines += rules
        lines.append("endfm")
        return "\n".join(lines)

    def sort_of_variable(self, v, excluded):
        e = self.engine
        if not excluded:
            return e._sort[v.kind]
        key = (v.kind, frozenset(excluded))
        if key not in self.excluding:
            self.excluding[key] = f"{e._sort[v.kind]}not{'x'.join(sorted(e._op[F] for F in excluded))}"
        return self.excluding[key]

    def function_text(self, F, name):
        e = self.engine
        out = e._sort[F.kind.output]
        shape = e._shapes[F]
        if shape == "variadic":
            attributes = "assoc comm" if F in self.system.commutative else "assoc"
            lines = [
                f"  sort {name}app .", f"  subsort {name}app < {out} .",
                f"  op {name} : {out} {out} -> {name}app [{attributes}] .", f"  op {name}empty : -> {out}base [ctor] .",
            ]
            arguments = [f"{out}lit", f"{out}lit"]
            lines += [f"  eq {name}empty = {self.text(i, {})} ." for i in self.identities(F)]
        elif shape == "free":
            lines = [f"  op {name} : Args -> {out}base ."]
            arguments = ["Args"]
        else:
            arguments = [f"{e._sort[p]}lit" for p in F.kind.inputs]
            attributes = " [comm]" if F in self.system.commutative else ""
            lines = [f"  op {name} : {' '.join(s[:-3] for s in arguments)} -> {out}base{attributes} ."]
        if F not in self.system.evaluators:
            return lines
        evaluator = self.system.evaluators[F]
        if F in e.native and shape != "free":
            lines += self.native_text(F, name, [s[:-3] for s in arguments], out)
        else:
            hook = self.hook_name(f"{name}eval", self.evaluating(evaluator, F.kind.output, shape == "free"))
            variables = [f"L{j}:{s}" for j, s in enumerate(arguments)]
            lines += [
                f"  op {name}eval : {' '.join(arguments)} -> {out}maybe [special (id-hook SpecialHubSymbol ({hook}))] .",
                f"  ceq {_applied(name, variables)} = R:{out} if R:{out} := {_applied(name + 'eval', variables)} .",
            ]
        if shape == "variadic":
            empty = self.hook_name(f"{name}evalempty", self.evaluating(evaluator, F.kind.output, False))
            lines += [
                f"  op {name}evalempty : -> {out}maybe [special (id-hook SpecialHubSymbol ({empty}))] .",
                f"  ceq {name}empty = R:{out} if R:{out} := {name}evalempty .",
            ]
        return lines

    def identities(self, F):
        for r in self.system.rules:
            if r.pattern.head == F and r.condition is None and len(r.pattern.args) == 2 and r.replacement in r.pattern.args:
                identity = r.pattern.args[1 - r.pattern.args.index(r.replacement)]
                if identity.is_atom and not identity.is_symbol:
                    yield identity
                    return

    def native_text(self, F, name, arguments, out):
        variables = [f"I{j}:Int" for j in range(len(arguments))]
        left = _applied(name, [f"{s}int({v})" for s, v in zip(arguments, variables)])
        return [f"  eq {left} = {out}int({self.engine.native[F].format(*variables)}) ."]

    def rule_text(self, i, r):
        e = self.engine
        excluded = {v: set() for v in r.variables}
        _arguments_of_variadic(r.pattern, excluded, e._variadic.__contains__)
        names = {v: f"V{j}:{self.sort_of_variable(v, excluded[v])}" for j, v in enumerate(r.variables)}
        pattern = self.text(r.pattern, names)
        if pattern in names.values():
            raise ValueError(f"MaudeEngine cannot run {r!r}: its pattern is a variable once folded")
        replacement = self.text(r.replacement, names)
        if always_holds(r, self.system) and not (self.guarded and r.erased):
            return f"  eq {pattern} = {replacement} ."
        sorts = " ".join(e._sort[v.kind] for v in r.variables)
        hook = self.hook_name(f"rule{i}", self.holding(r))
        condition = _applied(f"holds{i}", [names[v] for v in r.variables])
        return (
            f"  op holds{i} : {sorts} -> Bool [special (id-hook SpecialHubSymbol ({hook}))] .\n"
            f"  ceq {pattern} = {replacement} if {condition} = true ."
        )

    def text(self, x, names):
        e = self.engine
        if x.is_symbol:
            return names[x]
        if x.is_atom:
            s = e._sort[x.kind]
            if x.is_literal and type(x.value) is int:
                return f"{s}int({x.value})"
            return f"{s}{'lit' if x.is_literal else 'atom'}({e._atom(x)})"
        name = e._op[x.head]
        args = [self.text(a, names) for a in x.args]
        shape = e._shapes[x.head]
        if shape == "fixed":
            return _applied(name, args)
        if shape == "free":
            listed = "noargs"
            for a, written in reversed(list(zip(x.args, args))):
                listed = f"{e._sort[a.kind]}arg({written}, {listed})"
            return f"{name}({listed})"
        if not args:
            return f"{name}empty"
        return _folded(args, lambda a, b: f"{name}({a}, {b})")

    def find_symbols(self):
        m, e = self.module, self.engine
        integer = m.findSort("Int").kind()
        args = m.findSort("Args").kind()
        other = m.findSort("Other").kind()
        kind_of = {kind: m.findSort(s).kind() for kind, s in e._sort.items()}
        self.other = m.findSymbol("other", [integer], other)
        self.noargs = m.findSymbol("noargs", [], args).makeTerm([])
        self.apply = {None: m.findSymbol("otherapply", [integer, args], other)}
        self.arg = {None: m.findSymbol("otherarg", [other, args], args)}
        self.symbol_int, self.symbol_lit, self.symbol_atom, self.none = {}, {}, {}, {}
        for kind, s in e._sort.items():
            k = kind_of[kind]
            self.symbol_int[kind] = m.findSymbol(f"{s}int", [integer], k)
            self.symbol_lit[kind] = m.findSymbol(f"{s}lit", [integer], k)
            self.symbol_atom[kind] = m.findSymbol(f"{s}atom", [integer], k)
            self.none[kind] = m.findSymbol(f"{s}none", [], k).makeTerm([])
            self.apply[kind] = m.findSymbol(f"{s}apply", [integer, args], k)
            self.arg[kind] = m.findSymbol(f"{s}arg", [k, args], args)
        self.true, self.false = m.parseTerm("true"), m.parseTerm("false")
        self.symbol, self.empty = {}, {}
        for F, name in e._op.items():
            out = kind_of[F.kind.output]
            shape = e._shapes[F]
            if shape == "variadic":
                self.symbol[F] = m.findSymbol(name, [out, out], out)
                self.empty[F] = m.findSymbol(f"{name}empty", [], out).makeTerm([])
            elif shape == "free":
                self.symbol[F] = m.findSymbol(name, [args], out)
            else:
                self.symbol[F] = m.findSymbol(name, [kind_of[p] for p in F.kind.inputs], out)

    def evaluating(self, evaluator, kind, free):
        e = self.engine

        def run(term):
            try:
                args = e._listed(next(iter(term.arguments()))) if free else list(term.arguments())
                args = [e.from_engine(a) for a in args]
                if all(a.is_literal for a in args):
                    value = evaluator(*args)
                    if value is not None and value.is_atom and value.kind is kind:
                        return self.term(value)
            except BaseException as error:
                e._failed(error)
            return self.none[kind]

        return run

    def holding(self, r):
        e = self.engine

        def run(term):
            try:
                bindings = dict(zip(r.variables, (e.from_engine(a) for a in term.arguments())))
                return self.true if rule_holds(r, bindings, e._ask) else self.false
            except BaseException as error:
                e._failed(error)
                return self.false

        return run

    def integer(self, n):
        term = self.integers.get(n)
        if term is None:
            term = self.integers[n] = self.module.parseTerm(str(n))
        return term

    def term(self, root, pure=False):
        e, done, stack = self.engine, [], [(root, 0)]
        while stack:
            x, depth = stack.pop()
            if depth is None:
                k = len(done) - len(x.args)
                args = done[k:]
                del done[k:]
                done.append(self.applied(x, args))
                continue
            shape = None if x.is_atom else e._shapes.get(x.head)
            if x.is_atom or shape != "variadic" and is_lambda(x):
                key = _key(x)
                term = self.atom_terms.get(key)
                if term is None:
                    term = self.atom_terms[key] = self.atom_term(x)
                done.append(term)
                continue
            if shape is None and pure:
                raise _Foreign
            below = depth + (len(x.args) if shape in (None, "free") else 1)
            if below > e.deepest:
                raise ValueError(
                    f"MaudeEngine cannot reduce an expression deeper than {e.deepest}, where each argument of a foreign or free "
                    f"function adds a level, as Maude holds them as a list: Maude would overflow its stack"
                )
            stack.append((x, None))
            stack.extend((a, below) for a in reversed(x.args))
        [term] = done
        return term

    def applied(self, x, args):
        F, e = x.head, self.engine
        shape = e._shapes.get(F)
        if shape is None:
            kind = x.kind if x.kind in self.symbol_atom else None
            return self.apply[kind].makeTerm([self.integer(e._atom(F)), self.arguments(x.args, args)])
        if shape == "variadic":
            return self.symbol[F].makeTerm(args) if len(args) > 1 else args[0] if args else self.empty[F]
        if shape == "free":
            return self.symbol[F].makeTerm([self.arguments(x.args, args)])
        return self.symbol[F].makeTerm(args)

    def arguments(self, args, terms):
        result = self.noargs
        for a, term in zip(reversed(args), reversed(terms)):
            kind = a.kind if a.kind in self.symbol_atom else None
            result = self.arg[kind].makeTerm([term, result])
        return result

    def atom_term(self, x):
        kind = x.kind
        if kind not in self.symbol_atom:
            return self.other.makeTerm([self.integer(self.engine._atom(x))])
        if x.is_literal and type(x.value) is int:
            return self.symbol_int[kind].makeTerm([self.integer(x.value)])
        made = self.symbol_lit if x.is_literal else self.symbol_atom
        return made[kind].makeTerm([self.integer(self.engine._atom(x))])
