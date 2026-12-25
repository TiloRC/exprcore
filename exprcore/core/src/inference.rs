use std::cell::Cell;
use std::collections::HashSet;
use std::hash::{Hash, Hasher};

use exprcore_inference::{Answer, Limits, Rule, Term};
use pyo3::exceptions::{PyAttributeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyList;
use pyo3::{PyTraverseError, PyVisit};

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

#[derive(Clone, PartialEq, Eq, Hash)]
enum CoreTerm {
    Expression(HeldExpr),
    Head(HeldExpr),
    KindOfHead(usize),
}

impl CoreTerm {
    fn expression(e: &Bound<'_, Expr>) -> Self {
        CoreTerm::Expression(HeldExpr(e.clone().unbind()))
    }

    fn head_of_an_application(e: &Bound<'_, Expr>) -> Self {
        CoreTerm::Head(HeldExpr(e.clone().unbind()))
    }
}

impl Term for CoreTerm {
    fn head(&self) -> Option<Self> {
        match self {
            CoreTerm::Expression(e) => Python::attach(|py| match e.0.get().view(py) {
                View::Apply { head, .. } => Some(CoreTerm::head_of_an_application(head)),
                _ => None,
            }),
            CoreTerm::Head(e) => Some(CoreTerm::KindOfHead(e.0.get().kind_data().id())),
            CoreTerm::KindOfHead(_) => None,
        }
    }

    fn args(&self) -> Vec<Self> {
        match self {
            CoreTerm::Expression(e) => Python::attach(|py| match e.0.get().view(py) {
                View::Apply { args, .. } => args
                    .iter_borrowed()
                    .map(|arg| CoreTerm::expression(&arg.cast().expect("an argument is an expression")))
                    .collect(),
                _ => Vec::new(),
            }),
            CoreTerm::Head(e) => vec![CoreTerm::Expression(e.clone())],
            CoreTerm::KindOfHead(_) => Vec::new(),
        }
    }
}

fn traverse(
    visit: &PyVisit<'_>,
    for_each_term: impl FnOnce(&mut dyn FnMut(&CoreTerm)),
) -> Result<(), PyTraverseError> {
    let mut visited = Ok(());
    for_each_term(&mut |term| {
        if let (Ok(()), CoreTerm::Expression(e) | CoreTerm::Head(e)) = (&visited, term) {
            visited = visit.call(&e.0);
        }
    });
    visited
}

fn expression<'a, 'py>(e: &'a Bound<'py, PyAny>, expected: &str) -> PyResult<&'a Bound<'py, Expr>> {
    match e.cast_exact::<Expr>() {
        Ok(e) => Ok(e),
        Err(_) => Err(PyTypeError::new_err(format!("{expected}, got {}", describe(e)))),
    }
}

fn expressions<'py>(values: &Bound<'py, PyAny>, expected: &str) -> PyResult<Vec<Bound<'py, Expr>>> {
    let mut found = Vec::new();
    for value in values.try_iter()? {
        found.push(expression(&value?, expected)?.clone());
    }
    Ok(found)
}

fn facts_to_assume(facts: &Bound<'_, PyAny>) -> PyResult<Vec<CoreTerm>> {
    Ok(expressions(facts, "assume expects expressions")?.iter().map(CoreTerm::expression).collect())
}

fn negation_head(negation: Option<&Bound<'_, PyAny>>) -> PyResult<Option<CoreTerm>> {
    let expected = "negation must be an expression";
    negation.map(|negation| Ok(CoreTerm::head_of_an_application(expression(negation, expected)?))).transpose()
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
            View::Symbol { .. } => symbols.push(e),
            View::Apply { head, args } => {
                if takes_a_symbol(head) {
                    let head = label(head)?;
                    return Err(PyValueError::new_err(format!(
                        "a rule cannot contain {head} yet, got {}: {head} takes a symbol, \
                         and a rule holds for any expression in place of its symbols",
                        e.repr()?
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
    fn rule(&self, py: Python<'_>) -> Rule<CoreTerm> {
        let terms = |parts: &[Py<Expr>]| parts.iter().map(|e| CoreTerm::expression(e.bind(py))).collect();
        Rule {
            variables: terms(&self.variables),
            premises: terms(&self.premises),
            conclusion: CoreTerm::expression(self.conclusion.bind(py)),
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
struct Session(Box<dyn exprcore_inference::Session<CoreTerm>>);

#[pymethods]
impl Session {
    fn ask(&self, query: &Bound<'_, PyAny>) -> PyResult<Option<bool>> {
        let query = CoreTerm::expression(expression(query, "ask expects an expression")?);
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
struct Engine(Box<dyn exprcore_inference::Engine<CoreTerm>>);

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
    #[pyo3(signature = (rules, negation=None, *, max_depth=1000, max_steps=100000))]
    fn new(
        rules: &Bound<'_, PyAny>,
        negation: Option<&Bound<'_, PyAny>>,
        max_depth: usize,
        max_steps: usize,
    ) -> PyResult<PyClassInitializer<Self>> {
        let mut read = Vec::new();
        for rule in rules.try_iter()? {
            let rule = rule?;
            let Ok(implication) = rule.cast_exact::<Implication>() else {
                return Err(PyTypeError::new_err(format!(
                    "BackwardChaining expects rules made by implies, got {}",
                    describe(&rule)
                )));
            };
            read.push(implication.get().rule(rule.py()));
        }
        let negation = negation_head(negation)?;
        let limits = Limits { depth: max_depth, steps: max_steps };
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
