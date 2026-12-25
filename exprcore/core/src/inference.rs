use std::cell::Cell;
use std::collections::HashSet;
use std::ffi::c_ulong;
use std::hash::{Hash, Hasher};

use exprcore_inference::{Answer, Limits, Rule, Term};
use pyo3::exceptions::{PyAttributeError, PyTypeError, PyValueError};
use pyo3::ffi::Py_TPFLAGS_HAVE_GC;
use pyo3::prelude::*;
use pyo3::types::{PyFrozenSet, PyIterator, PyList, PySet, PyTuple};
use pyo3::{PyTraverseError, PyVisit};

use crate::application::{apply, takes_only};
use crate::expr::{label, Expr, View};
use crate::support::describe;

thread_local! {
    static FAILURE: Cell<Option<PyErr>> = const { Cell::new(None) };
}

fn unless_failed<R>(after_a_failure: R, compute: impl FnOnce(Python<'_>) -> PyResult<R>) -> R {
    let failure = match FAILURE.take() {
        Some(earlier) => earlier,
        None => match Python::attach(compute) {
            Ok(computed) => return computed,
            Err(error) => error,
        },
    };
    FAILURE.set(Some(failure));
    after_a_failure
}

fn or_first_failure<R>(run: impl FnOnce() -> R) -> PyResult<R> {
    let outer = FAILURE.take();
    let result = run();
    match FAILURE.replace(outer) {
        Some(error) => Err(error),
        None => Ok(result),
    }
}

struct HeldExpr(Py<Expr>);

impl Clone for HeldExpr {
    fn clone(&self) -> Self {
        Python::attach(|py| HeldExpr(self.0.clone_ref(py)))
    }
}

impl PartialEq for HeldExpr {
    fn eq(&self, other: &Self) -> bool {
        self.0.is(&other.0) || unless_failed(false, |py| self.0.bind(py).as_any().eq(other.0.bind(py)))
    }
}

impl Eq for HeldExpr {}

impl Hash for HeldExpr {
    fn hash<H: Hasher>(&self, state: &mut H) {
        let address = self.0.as_ptr() as isize;
        state.write_isize(unless_failed(address, |py| self.0.bind(py).as_any().hash()));
    }
}

impl HeldExpr {
    fn of(e: &Bound<'_, Expr>) -> Self {
        HeldExpr(e.clone().unbind())
    }
}

impl Term for HeldExpr {
    type Sort = usize;

    fn head(&self) -> Option<Self> {
        Python::attach(|py| match self.0.get().view(py) {
            View::Apply { head, .. } => Some(HeldExpr::of(head)),
            _ => None,
        })
    }

    fn args(&self) -> Vec<Self> {
        Python::attach(|py| match self.0.get().view(py) {
            View::Apply { args, .. } => args
                .iter_borrowed()
                .map(|arg| HeldExpr::of(&arg.cast().expect("an argument is an expression")))
                .collect(),
            _ => Vec::new(),
        })
    }

    fn sort(&self) -> usize {
        self.0.get().kind_data().id()
    }

    fn identity(&self) -> usize {
        self.0.as_ptr() as usize
    }

    fn apply(&self, arg: &Self) -> Option<Self> {
        unless_failed(None, |py| {
            let (head, arg) = (self.0.bind(py), arg.0.bind(py));
            if !takes_only(head, arg) {
                return Ok(None);
            }
            Ok(Some(HeldExpr(apply(head, &PyTuple::new(py, [arg])?)?.unbind())))
        })
    }
}

fn traverse(
    visit: &PyVisit<'_>,
    for_each_term: impl FnOnce(&mut dyn FnMut(&HeldExpr)),
) -> Result<(), PyTraverseError> {
    let mut visited = Ok(());
    for_each_term(&mut |term| {
        if visited.is_ok() {
            visited = visit.call(&term.0);
        }
    });
    visited
}

fn can_hold_expressions(value: &Bound<'_, PyAny>) -> bool {
    let flags = value.get_type().getattr("__flags__").and_then(|flags| flags.extract::<c_ulong>());
    flags.map_or(true, |flags| flags & Py_TPFLAGS_HAVE_GC != 0)
}

const CHARACTERS_PRINTED_OF_ONE_THING: usize = 200;

fn shortened(text: &str) -> String {
    match text.char_indices().nth(CHARACTERS_PRINTED_OF_ONE_THING) {
        Some((end, _)) => format!("{}...", &text[..end]),
        None => text.to_string(),
    }
}

fn printed(value: &Bound<'_, PyAny>) -> PyResult<String> {
    if let Ok(e) = value.cast_exact::<Expr>() {
        return Ok(format!("an expression of kind {}", shortened(e.get().kind_data().name())));
    }
    if can_hold_expressions(value) {
        return Ok(format!("an object of type {}", shortened(&value.get_type().name()?.to_string())));
    }
    Ok(shortened(&describe(value)))
}

fn expression<'a, 'py>(e: &'a Bound<'py, PyAny>, expected: &str) -> PyResult<&'a Bound<'py, Expr>> {
    match e.cast_exact::<Expr>() {
        Ok(e) => Ok(e),
        Err(_) => Err(PyTypeError::new_err(format!("{expected}, got {}", printed(e)?))),
    }
}

fn in_order<'py>(values: &Bound<'py, PyAny>, expected: &str) -> PyResult<Bound<'py, PyIterator>> {
    let unordered = if values.is_instance_of::<PySet>() {
        "set"
    } else if values.is_instance_of::<PyFrozenSet>() {
        "frozenset"
    } else {
        return values.try_iter();
    };
    Err(PyTypeError::new_err(format!(
        "{expected}, got a {unordered}: pass a list or a tuple, because a {unordered} has no order"
    )))
}

fn expressions<'py>(values: &Bound<'py, PyAny>, expected: &str) -> PyResult<Vec<Bound<'py, Expr>>> {
    in_order(values, expected)?.map(|value| Ok(expression(&value?, expected)?.clone())).collect()
}

fn facts_to_assume(facts: &Bound<'_, PyAny>) -> PyResult<Vec<HeldExpr>> {
    Ok(expressions(facts, "assume expects expressions")?.iter().map(HeldExpr::of).collect())
}

fn negation_head(negation: Option<&Bound<'_, PyAny>>) -> PyResult<Option<HeldExpr>> {
    let Some(negation) = negation else {
        return Ok(None);
    };
    let negation = expression(negation, "negation must be an expression")?;
    negation.hash()?;
    Ok(Some(HeldExpr::of(negation)))
}

fn cannot_be_copied(name: &str) -> PyErr {
    PyTypeError::new_err(format!("{name} cannot be copied or pickled, because an expression cannot"))
}

fn cannot_be_changed(engine: &Bound<'_, Engine>) -> PyResult<()> {
    Err(PyAttributeError::new_err(format!("a {} cannot be changed", engine.get_type().name()?)))
}

fn takes_a_symbol(function: &Bound<'_, Expr>) -> bool {
    matches!(function.get().view(function.py()), View::Declared { symbols: Some(_), .. })
}

fn symbols_of_a_rule<'py>(parts: Vec<Bound<'py, Expr>>) -> PyResult<Vec<Bound<'py, Expr>>> {
    let mut symbols = Vec::new();
    let mut visited = HashSet::new();
    let mut pending = parts;
    while let Some(e) = pending.pop() {
        if e.get().is_ground() || !visited.insert(e.as_ptr() as usize) {
            continue;
        }
        match e.get().view(e.py()) {
            View::Symbol { name } => {
                let kind = e.get().kind_data();
                if kind.signature().is_some() {
                    let name = shortened(&name.to_string());
                    return Err(PyValueError::new_err(format!(
                        "a rule cannot contain {name} yet: {name} is a symbol of {}, \
                         and a symbol of a rule cannot stand for a function",
                        shortened(kind.name())
                    )));
                }
                symbols.push(e);
            }
            View::Apply { head, args } => {
                if takes_a_symbol(head) {
                    let head = shortened(&label(head)?);
                    return Err(PyValueError::new_err(format!(
                        "a rule cannot contain {head} yet: {head} takes a symbol, \
                         and a rule holds for any expression in place of its symbols"
                    )));
                }
                pending.push(head.clone());
                for arg in args.iter() {
                    pending.push(arg.cast_into()?);
                }
            }
            _ => {}
        }
    }
    Ok(symbols)
}

#[pyclass(frozen, module = "exprcore.inference")]
struct Implication {
    variables: Vec<Py<Expr>>,
    premises: Vec<Py<Expr>>,
    conclusion: Py<Expr>,
}

impl Implication {
    fn rule(&self, py: Python<'_>) -> Rule<HeldExpr> {
        let terms = |parts: &[Py<Expr>]| parts.iter().map(|e| HeldExpr::of(e.bind(py))).collect();
        Rule {
            variables: terms(&self.variables),
            premises: terms(&self.premises),
            conclusion: HeldExpr::of(self.conclusion.bind(py)),
        }
    }
}

#[pymethods]
impl Implication {
    #[new]
    fn new(premises: &Bound<'_, PyAny>, conclusion: &Bound<'_, PyAny>) -> PyResult<Self> {
        let premises = expressions(premises, "the premises of a rule must be expressions")?;
        let conclusion = expression(conclusion, "the conclusion of a rule must be an expression")?;
        let parts = premises.iter().chain([conclusion]).cloned().collect();
        Ok(Implication {
            variables: symbols_of_a_rule(parts)?.into_iter().map(Bound::unbind).collect(),
            premises: premises.into_iter().map(Bound::unbind).collect(),
            conclusion: conclusion.clone().unbind(),
        })
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        let premises = PyList::new(py, &self.premises)?;
        Ok(format!("implies({}, {})", premises.repr()?, self.conclusion.bind(py).repr()?))
    }

    fn __reduce_ex__(&self, _protocol: &Bound<'_, PyAny>) -> PyResult<()> {
        Err(cannot_be_copied("an Implication"))
    }

    fn __traverse__(&self, visit: PyVisit<'_>) -> Result<(), PyTraverseError> {
        self.variables.iter().chain(&self.premises).chain([&self.conclusion]).try_for_each(|e| visit.call(e))
    }
}

#[pyclass(frozen, module = "exprcore.inference")]
struct Session(Box<dyn exprcore_inference::Session<HeldExpr>>);

#[pymethods]
impl Session {
    fn ask(&self, query: &Bound<'_, PyAny>) -> PyResult<Option<bool>> {
        let query = HeldExpr::of(expression(query, "ask expects an expression")?);
        Ok(match or_first_failure(|| self.0.ask(&query))? {
            Answer::True => Some(true),
            Answer::False => Some(false),
            Answer::Unknown => None,
        })
    }

    fn assume(&self, facts: &Bound<'_, PyAny>) -> PyResult<Session> {
        let facts = facts_to_assume(facts)?;
        or_first_failure(|| self.0.assume(&facts)).map(Session)
    }

    fn __reduce_ex__(&self, _protocol: &Bound<'_, PyAny>) -> PyResult<()> {
        Err(cannot_be_copied("a Session"))
    }

    fn __traverse__(&self, visit: PyVisit<'_>) -> Result<(), PyTraverseError> {
        traverse(&visit, |each| self.0.for_each_term(each))
    }
}

#[pyclass(frozen, subclass, module = "exprcore.inference")]
struct Engine(Box<dyn exprcore_inference::Engine<HeldExpr>>);

#[pymethods]
impl Engine {
    fn assume(&self, facts: &Bound<'_, PyAny>) -> PyResult<Session> {
        let facts = facts_to_assume(facts)?;
        or_first_failure(|| self.0.assume(&facts)).map(Session)
    }

    fn __setattr__(slf: &Bound<'_, Self>, _name: &Bound<'_, PyAny>, _value: &Bound<'_, PyAny>) -> PyResult<()> {
        cannot_be_changed(slf)
    }

    fn __delattr__(slf: &Bound<'_, Self>, _name: &Bound<'_, PyAny>) -> PyResult<()> {
        cannot_be_changed(slf)
    }

    fn __reduce_ex__(slf: &Bound<'_, Self>, _protocol: &Bound<'_, PyAny>) -> PyResult<()> {
        Err(cannot_be_copied(&format!("a {}", slf.get_type().name()?)))
    }

    fn __traverse__(&self, visit: PyVisit<'_>) -> Result<(), PyTraverseError> {
        traverse(&visit, |each| self.0.for_each_term(each))
    }
}

#[pyclass(frozen, extends = Engine, module = "exprcore.inference")]
struct Lookup;

#[pymethods]
impl Lookup {
    #[new]
    #[pyo3(signature = (negation=None))]
    fn new(negation: Option<&Bound<'_, PyAny>>) -> PyResult<PyClassInitializer<Self>> {
        let engine = Engine(Box::new(exprcore_inference::Lookup::new(negation_head(negation)?)));
        Ok(PyClassInitializer::from(engine).add_subclass(Lookup))
    }
}

#[pyclass(frozen, extends = Engine, module = "exprcore.inference")]
struct BackwardChaining;

#[pymethods]
impl BackwardChaining {
    #[new]
    #[pyo3(signature = (rules, negation=None, *, max_steps=100000))]
    fn new(
        rules: &Bound<'_, PyAny>,
        negation: Option<&Bound<'_, PyAny>>,
        max_steps: usize,
    ) -> PyResult<PyClassInitializer<Self>> {
        let mut read = Vec::new();
        let expected = "BackwardChaining expects rules made by implies";
        for rule in in_order(rules, expected)? {
            let rule = rule?;
            let Ok(implication) = rule.cast_exact::<Implication>() else {
                return Err(PyTypeError::new_err(format!("{expected}, got {}", printed(&rule)?)));
            };
            read.push(implication.get().rule(rule.py()));
        }
        let negation = negation_head(negation)?;
        let limits = Limits { steps: max_steps };
        let engine = or_first_failure(|| exprcore_inference::BackwardChaining::new(read, negation))?;
        let engine = Engine(Box::new(engine.with_limits(limits)));
        Ok(PyClassInitializer::from(engine).add_subclass(BackwardChaining))
    }
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("_Implication", m.py().get_type::<Implication>())?;
    m.add("_Lookup", m.py().get_type::<Lookup>())?;
    m.add("_BackwardChaining", m.py().get_type::<BackwardChaining>())
}
