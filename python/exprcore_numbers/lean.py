"""to_lean writes an expression as a Lean term.

    >>> from exprcore_numbers import Lambda, NumberKind, sin
    >>> from exprcore_numbers.calculus import Derivative, Integral, NumberFunction
    >>> from exprcore_numbers.lean import to_lean, to_lean_example
    >>> x, y = NumberKind("x"), NumberKind("y")
    >>> to_lean(x - y)
    'Exprcore.Add [some x, Exprcore.Mul [Exprcore.lit (-1), some y]]'
    >>> to_lean(x ** 2)
    'Exprcore.Pow (some x) (Exprcore.lit 2)'

A declared function used as a value becomes a fun.

    >>> to_lean(Derivative(sin)(x))
    'Exprcore.apply (Exprcore.Derivative (fun z => Exprcore.sin (some z))) (some x)'

A call of a lambda or of a function symbol uses Exprcore.apply.

    >>> to_lean(Lambda(x, sin(x))(y))
    'Exprcore.apply (fun x => Exprcore.sin (some x)) (some y)'
    >>> f = NumberFunction("f")
    >>> to_lean(f(x) < y)
    'Exprcore.Lt (Exprcore.apply f (some x)) (some y)'

to_lean_example writes a line that Lean can check on its own.

    >>> print(to_lean_example(x - y))
    noncomputable example (x y : ℂ) : Exprcore.Number := Exprcore.Add [some x, Exprcore.Mul [Exprcore.lit (-1), some y]]

A function with no Lean definition is refused.

    >>> to_lean(Integral(sin, 0, x))
    Traceback (most recent call last):
        ...
    ValueError: Integral has no Lean definition: it is not in exprcore_numbers.lean.LEAN_NAMES

to_lean_rule writes the claim of a rule as a Lean proposition.

    >>> from exprcore_numbers import Add, Ne
    >>> from exprcore.rules import rule
    >>> a = NumberKind("a")
    >>> print(to_lean_rule(rule(a / a, 1, when=Ne(a, 0), name="div_self")))
    abbrev div_self : Prop :=
      ∀ (a : Exprcore.Number), Exprcore.Holds (Exprcore.Ne a (Exprcore.lit 0)) → a ≠ none → Exprcore.Mul [a, Exprcore.Pow a (Exprcore.lit (-1))] = Exprcore.lit 1

to_lean_claim writes the claim that two expressions are equal for every value of their symbols.

    >>> from exprcore_numbers import log
    >>> print(to_lean_claim("test_logs.test_zero_times_log_1", log(x) * 0, NumberKind(0), known=[Ne(x, 0)]))
    theorem test_logs.test_zero_times_log_1 (x : ℂ) :
        Exprcore.Holds (Exprcore.Ne (some x) (Exprcore.lit 0)) → Exprcore.Mul [Exprcore.log (some x), Exprcore.lit 0] = Exprcore.lit 0

to_lean_facts writes the facts recorded for a function.

    >>> for statement in to_lean_facts(Add):
    ...     print(statement)
    abbrev add_unordered : Prop :=
      Exprcore.Unordered Exprcore.Add
    abbrev add_flat : Prop :=
      Exprcore.Flat Exprcore.Add
"""

import re as _re
from fractions import Fraction

from exprcore import logic
from exprcore._core import Expr
from exprcore.functions import is_lambda
from exprcore.kinds import BoolKind, Many
from exprcore.rules import Rule, is_flat, is_unordered

from . import arithmetic, calculus, constants, elementary, relational
from .calculus import NumberFunction
from .kinds import NumberKind

__all__ = ["LEAN_NAMES", "to_lean", "to_lean_claim", "to_lean_example", "to_lean_facts", "to_lean_rule"]

LEAN_NAMES = {
    arithmetic.Add: "Exprcore.Add",
    arithmetic.Mul: "Exprcore.Mul",
    arithmetic.Pow: "Exprcore.Pow",
    elementary.sin: "Exprcore.sin",
    elementary.cos: "Exprcore.cos",
    elementary.tan: "Exprcore.tan",
    elementary.exp: "Exprcore.exp",
    elementary.log: "Exprcore.log",
    relational.re: "Exprcore.re",
    constants.pi: "Exprcore.pi",
    constants.E: "Exprcore.E",
    constants.I: "Exprcore.I",
    relational.Eq: "Exprcore.Eq",
    relational.Ne: "Exprcore.Ne",
    relational.Lt: "Exprcore.Lt",
    relational.Le: "Exprcore.Le",
    relational.Gt: "Exprcore.Gt",
    relational.Ge: "Exprcore.Ge",
    logic.And: "Exprcore.And",
    logic.Or: "Exprcore.Or",
    logic.Not: "Exprcore.Not",
    logic.true: "Exprcore.true",
    logic.false: "Exprcore.false",
    calculus.Derivative: "Exprcore.Derivative",
}

_VARIABLE_TYPES = {NumberKind: "ℂ", BoolKind: "Prop", NumberFunction: "ℂ → Exprcore.Number"}
_RESULT_TYPES = {
    NumberKind: "Exprcore.Number",
    BoolKind: "Exprcore.Boolean",
    NumberFunction: "ℂ → Exprcore.Number",
}
_RULE_VARIABLE_TYPES = {
    NumberKind: "Exprcore.Number",
    BoolKind: "Exprcore.Boolean",
    NumberFunction: "Exprcore.NumberFunction",
}

_IDENTIFIER = _re.compile(r"[A-Za-z_][A-Za-z0-9_']*\Z")

# Words that Lean reads as keywords once Mathlib is imported, so they cannot
# be a plain variable name: every identifier-like token in the token table
# after `import Mathlib` (Lean v4.34.1), plus _ and a few tactic words.
# Writing an ordinary name between « and » does no harm, so a word too many
# here only makes the output less pretty.
_KEYWORDS = frozenset("""
    _ abbrev add_aesop_rules add_decl_doc alias assert_no_sorry
    assert_not_exists assert_not_imported assumeInstancesCommuteDummy at
    attribute axiom bif binder_predicate break builtin_cbv_simproc
    builtin_cbv_simproc_decl builtin_dsimproc builtin_dsimproc_decl
    builtin_grind_propagator builtin_initialize builtin_simproc
    builtin_simproc_decl by by_elab calc catch cbv_eval cbv_simproc
    cbv_simproc_decl class coinductive coinductive_fixpoint continue
    dbg_trace declare_aesop_rule_sets declare_bitwise_int_theorems
    declare_bitwise_uint_theorems declare_command_config_elab
    declare_command_config_elab_legacy declare_config_elab
    declare_config_elab_legacy declare_core_config_elab
    declare_int_theorems declare_simp_like_tactic declare_sint_simprocs
    declare_syntax_cat declare_term_config_elab declare_uint_simprocs
    declare_uint_theorems decreasing_by def def_eval_config_item def_wanted
    deprecate deprecated_module deprecated_syntax deriving distTriang do
    docs_to_verso dsimproc dsimproc_decl elab elab_rules elab_stx_quot else
    end erase_aesop_rules eval_prec eval_prio example exists export
    extend_docs extends finally for forall from from_lrat fun generalizing
    GL grind_annotated grind_pattern grind_propagator guard_min_heartbeats
    have haveI haveI' hiding idbg if import in include include_str
    inductive inductive_fixpoint inferInstanceAs infix infixl infixr
    init_grind_norm init_quot initialize initialize_simps_projections
    insert_to_additive_translation insert_to_dual_translation instance
    instance_wanted irreducible_def kerodon leading_parser lemma let
    let_delayed let_expr let_fun let_impl_detail let_tmp letI letI'
    library_note local logNamedError logNamedErrorAt logNamedWarning
    logNamedWarningAt lrat_proof macro macro_rules match match_expr matches
    max_prec meta mk_iff_of_inductive_prop mod_cast mut mutual
    name_poly_vars name_power_vars namespace nat_lit no_index nofun nomatch
    noncomputable nonrec norm_cast_add_elim nosimp notation notation3
    obtain omit only opaque open over partial partial_fixpoint PiType
    postfix prefix private proof_wanted Prop protected public recall
    recommended_spelling register_builtin_option register_error_explanation
    register_grind_attr register_hint register_label_attr
    register_linter_set register_option register_parser_alias
    register_simp_attr register_sym_dsimp register_sym_simp
    register_tactic_tag renaming repeat return run_cmd run_elab run_meta
    says scoped seal section set_library_suggestions set_option show
    show_panel_widgets show_term show_term_elab simproc simproc_decl sorry
    Sort stacks StateRefT structure sudo suffices suppress_compilation
    syntax tactic_alt tactic_extension tactic_name tactic_tag
    termination_by then theorem theorem_wanted this throwError throwErrorAt
    throwNamedError throwNamedErrorAt to to_additive_name_hint
    to_dual_insert_cast to_dual_insert_cast_fun to_dual_name_hint
    trailing_parser try Type unif_hint universe unless unlock_limits unsafe
    unseal unset_option unsuppress_compilation until using variable
    variables whatsnew where while with with_annotate_term
    with_weak_namespace without_expected_type
""".split())

_RESERVED = frozenset({"some", "none", "Exprcore"})


def _identifier(name):
    if not name:
        raise ValueError("a symbol with an empty name cannot be written in Lean")
    if name in _RESERVED:
        raise ValueError(
            f"a symbol named {name} cannot be written in Lean: it would hide "
            f"the Lean name {name} that the printed term uses"
        )
    if _IDENTIFIER.match(name) and name not in _KEYWORDS:
        return name
    if "»" in name or any(not c.isprintable() for c in name):
        raise ValueError(f"the symbol name {name!r} cannot be written in Lean")
    return f"«{name}»"


def _no_definition(e, why=""):
    return ValueError(f"{e!r} has no Lean definition{why}")


def _not_in_table(e):
    return _no_definition(e, ": it is not in exprcore_numbers.lean.LEAN_NAMES")


def _is_declared_function(e):
    return e.is_constant and e.kind.inputs is not None


class _Printer:
    def __init__(self, rule=False):
        self.rule = rule
        self.free = {}
        self.bound = []

    def symbol(self, e):
        for variable in reversed(self.bound):
            if variable.name == e.name:
                if variable.kind is not e.kind:
                    raise ValueError(
                        f"the symbol {e.name} of kind {e.kind!r} is inside a "
                        f"Lambda whose variable {e.name} is of kind "
                        f"{variable.kind!r}; Lean would read it as the variable"
                    )
                return _identifier(e.name)
        if e.kind not in _VARIABLE_TYPES:
            raise ValueError(
                f"the symbol {e.name} of kind {e.kind!r} has no Lean definition: "
                f"only symbols of NumberKind, BoolKind and {NumberFunction!r} "
                f"are printed"
            )
        known = self.free.setdefault(e.name, e)
        if known.kind is not e.kind:
            raise ValueError(
                f"two free symbols are named {e.name}, of kinds "
                f"{known.kind!r} and {e.kind!r}"
            )
        return _identifier(e.name)

    def argument(self, e):
        text, atomic = self.print(e)
        return text if atomic else f"({text})"

    def print(self, e):
        if not isinstance(e, Expr):
            raise TypeError(f"to_lean expects an expression, got {e!r}")

        if e.is_symbol:
            name = self.symbol(e)
            if e.kind is NumberFunction or self.rule:
                return name, True
            return f"some {name}", False

        if e.is_literal:
            if e.kind is not NumberKind:
                raise _no_definition(e, ": only NumberKind literals are printed")
            value = e.value
            if type(value) is Fraction:
                return f"Exprcore.rat ({value})", False
            return (f"Exprcore.lit {value}" if value >= 0 else f"Exprcore.lit ({value})"), False

        if e.is_constant:
            if e not in LEAN_NAMES:
                raise _not_in_table(e)
            name = LEAN_NAMES[e]
            if e.kind.inputs is None:
                return name, True
            if e.kind is not NumberFunction:
                raise _no_definition(
                    e, f" as a value: only a declared function of kind "
                    f"{NumberFunction!r} is printed as a value"
                )
            return f"fun z => {name} (some z)", False

        if is_lambda(e):
            *variables, body = e.args
            if len(variables) != 1 or e.kind is not NumberFunction:
                raise _no_definition(
                    e, ": only a Lambda of one NumberKind variable with a "
                    "NumberKind body is printed"
                )
            (variable,) = variables
            self.bound.append(variable)
            try:
                text = f"fun {_identifier(variable.name)} => {self.print(body)[0]}"
            finally:
                self.bound.pop()
            return text, False

        head = e.head
        if _is_declared_function(head):
            if head not in LEAN_NAMES:
                raise _not_in_table(head)
            name = LEAN_NAMES[head]
            inputs = head.kind.inputs
            run = bool(inputs) and inputs[-1].family is Many
            fixed = len(inputs) - run
            parts = [name] + [self.argument(a) for a in e.args[:fixed]]
            if run:
                rest = ", ".join(self.print(a)[0] for a in e.args[fixed:])
                parts.append(f"[{rest}]")
            if len(parts) == 1:
                return name, True
            return " ".join(parts), False
        if head.kind is not NumberFunction:
            raise _no_definition(
                head, f" as a function: only a call of an expression of kind "
                f"{NumberFunction!r} is printed"
            )
        (argument,) = e.args
        return f"Exprcore.apply {self.argument(head)} {self.argument(argument)}", False


def to_lean(e):
    return _Printer().print(e)[0]


def _binders(printer):
    binders = []
    for kind, lean_type in _VARIABLE_TYPES.items():
        names = [_identifier(s.name) for s in printer.free.values() if s.kind is kind]
        if names:
            binders.append(f"({' '.join(names)} : {lean_type})")
    return binders


def to_lean_example(e):
    printer = _Printer()
    term = printer.print(e)[0]
    if e.kind not in _RESULT_TYPES:
        raise _no_definition(e, f": the kind {e.kind!r} has no Lean type")
    return " ".join(
        ["noncomputable example", *_binders(printer), ":", _RESULT_TYPES[e.kind], ":=", term]
    )


def to_lean_claim(name, original, expected, known=()):
    for part in name.split("."):
        _declaration_name(part, f"the claim {name}")
    printer = _Printer()
    equation = f"{printer.print(original)[0]} = {printer.print(expected)[0]}"
    hypotheses = [f"Exprcore.Holds {printer.argument(condition)}" for condition in known]
    claim = " → ".join([*hypotheses, equation])
    return f"theorem {' '.join([name, *_binders(printer)])} :\n    {claim}"


def _declaration_name(name, what):
    if name is None:
        raise ValueError(f"{what} has no name, so it cannot be a Lean theorem: give it name=")
    if not (_IDENTIFIER.match(name) and name not in _KEYWORDS):
        raise ValueError(
            f"{what} cannot be a Lean theorem named {name!r}: the name must be a "
            f"plain identifier that is not a Lean keyword"
        )
    return name


def to_lean_rule(r):
    if not isinstance(r, Rule):
        raise TypeError(f"to_lean_rule expects a Rule, got {r!r}")
    name = _declaration_name(r.name, f"the rule {r!r}")
    printer = _Printer(rule=True)
    pattern, replacement = printer.print(r.pattern)[0], printer.print(r.replacement)[0]
    hypotheses = [f"Exprcore.Holds {printer.argument(r.condition)}"] if r.condition is not None else []
    for v in r.erased:
        if v.kind is not NumberFunction:
            hypotheses.append(f"{_identifier(v.name)} ≠ none")
    binders = []
    for kind, lean_type in _RULE_VARIABLE_TYPES.items():
        names = [_identifier(v.name) for v in r.variables if v.kind is kind]
        if names:
            binders.append(f"({' '.join(names)} : {lean_type})")
    claim = " → ".join([*hypotheses, f"{pattern} = {replacement}"])
    if binders:
        claim = f"∀ {' '.join(binders)}, {claim}"
    return f"abbrev {name} : Prop :=\n  {claim}"


def to_lean_facts(f):
    if not _is_declared_function(f) or f not in LEAN_NAMES:
        raise _not_in_table(f)
    if len(f.kind.inputs) != 1 or f.kind.inputs[0].family is not Many:
        raise ValueError(
            f"the facts about {f!r} cannot be stated in Lean: Exprcore.Unordered and "
            f"Exprcore.Flat are defined only for a function that takes a list"
        )
    facts = [("unordered", "Exprcore.Unordered", is_unordered(f)), ("flat", "Exprcore.Flat", is_flat(f))]
    return [
        f"abbrev {_declaration_name(f'{f.name.lower()}_{fact}', repr(f))} : Prop :=\n"
        f"  {lean_fact} {LEAN_NAMES[f]}"
        for fact, lean_fact, recorded in facts if recorded
    ]
