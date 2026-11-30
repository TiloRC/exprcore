use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, LazyLock, Mutex, PoisonError};

use pyo3::exceptions::{PyAttributeError, PyRecursionError, PyRuntimeError, PyStopIteration, PyTypeError, PyValueError};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::pyclass::CompareOp;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyBool, PyBytes, PyDict, PyList, PyString, PyTuple};

use crate::steps::apply_property_steps;
use crate::{apply, same_kind, structural_eq, Expr, Form, KindRef, PROPERTIES};

pub struct Behaviour {
    properties: PyOnceLock<HeadProperties>,
    is_lambda: AtomicBool,
}

impl Behaviour {
    pub fn new() -> Self {
        Behaviour { properties: PyOnceLock::new(), is_lambda: AtomicBool::new(false) }
    }
}

pub struct HeadProperties {
    pub is_associative: bool,
    pub is_commutative: bool,
    pub identity_element: Option<Py<PyAny>>,
    declared: Vec<(Vec<u8>, Py<PyAny>)>,
    resolved: Mutex<Option<(usize, Arc<[ResolvedStep]>)>>,
}

#[derive(Clone, Copy, PartialEq)]
pub enum Action {
    NoCopiesOfTheIdentity,
    OneCopyOfEach,
    OnlyTheAbsorbingElement,
    PythonPerArgument,
    PythonWhole,
}

pub struct ResolvedStep {
    pub position: usize,
    pub action: Action,
    pub function: Py<PyAny>,
    pub declared_value: Option<Py<PyAny>>,
}

struct RegisteredStep {
    function: Py<PyAny>,
    commutative_only: bool,
    per_argument: bool,
}

static STEPS: LazyLock<Mutex<HashMap<Vec<u8>, RegisteredStep>>> = LazyLock::new(|| Mutex::new(HashMap::new()));
static STEPS_VERSION: AtomicUsize = AtomicUsize::new(0);
static BUILT_IN_STEPS: Mutex<Option<Arc<[Py<PyAny>; 3]>>> = Mutex::new(None);

struct Hooks {
    evaluate: Py<PyAny>,
    domains_globals: Py<PyDict>,
    functions_globals: Py<PyDict>,
    true_: Py<Expr>,
    has_a_value: Py<PyAny>,
    apply_property_steps: Py<PyAny>,
}

static HOOKS: Mutex<Option<Arc<Hooks>>> = Mutex::new(None);

fn hooks() -> PyResult<Arc<Hooks>> {
    let hooks = HOOKS.lock().unwrap_or_else(PoisonError::into_inner);
    hooks.clone().ok_or_else(|| PyRuntimeError::new_err("exprcore.normalising sets the hooks of normalise"))
}

fn built_in_action(py: Python<'_>, built_in: Option<&[Py<PyAny>; 3]>, step: &RegisteredStep, has_value: bool) -> Action {
    let python_action = if step.per_argument { Action::PythonPerArgument } else { Action::PythonWhole };
    let Some([identity, idempotent, absorbing]) = built_in else { return python_action };
    let function = step.function.bind(py);
    match (step.per_argument, has_value) {
        (true, true) if function.is(identity) => Action::NoCopiesOfTheIdentity,
        (true, false) if function.is(idempotent) => Action::OneCopyOfEach,
        (false, true) if function.is(absorbing) => Action::OnlyTheAbsorbingElement,
        _ => python_action,
    }
}

impl HeadProperties {
    pub fn steps(&self, py: Python<'_>) -> Arc<[ResolvedStep]> {
        let version = STEPS_VERSION.load(Ordering::Acquire);
        let mut resolved = self.resolved.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some((resolved_version, steps)) = resolved.as_ref() {
            if *resolved_version == version {
                return steps.clone();
            }
        }
        let registered = STEPS.lock().unwrap_or_else(PoisonError::into_inner);
        let built_in = BUILT_IN_STEPS.lock().unwrap_or_else(PoisonError::into_inner).clone();
        let mut steps = Vec::new();
        for (position, (name, value)) in self.declared.iter().enumerate() {
            let Some(step) = registered.get(name) else { continue };
            if step.commutative_only && !self.is_commutative {
                continue;
            }
            let has_value = !name.starts_with(b"is_");
            steps.push(ResolvedStep {
                position,
                action: built_in_action(py, built_in.as_deref(), step, has_value),
                function: step.function.clone_ref(py),
                declared_value: has_value.then(|| value.clone_ref(py)),
            });
        }
        drop(registered);
        let steps: Arc<[ResolvedStep]> = steps.into();
        let replaced = resolved.replace((version, steps.clone()));
        drop(resolved);
        drop(replaced);
        drop(built_in);
        steps
    }
}

pub fn steps_version() -> usize {
    STEPS_VERSION.load(Ordering::Acquire)
}

pub fn properties_of<'a>(head: &'a Bound<'_, Expr>) -> PyResult<Option<&'a HeadProperties>> {
    let py = head.py();
    let expr = head.get();
    if expr.kind.signature.is_none() || PROPERTIES.get(py).is_none() {
        return Err(PyAttributeError::new_err("'Expr' object has no attribute 'properties'"));
    }
    match &expr.form {
        Form::Declared { behaviour, .. } => Ok(behaviour.properties.get(py)),
        _ if expr.hash.is_none() => Err(error_of(head.getattr("properties").map(drop))),
        _ => Ok(None),
    }
}

fn unhashable() -> PyErr {
    PyTypeError::new_err("unhashable literal in expression")
}

fn error_of(result: PyResult<()>) -> PyErr {
    result.err().unwrap_or_else(unhashable)
}

fn same_expr<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<bool> {
    Ok(a.is(b) || structural_eq(a, b)?)
}

fn should_evaluate(args: &[Bound<'_, PyAny>]) -> bool {
    for arg in args {
        match arg.cast_exact::<Expr>() {
            Ok(arg) if matches!(arg.get().form, Form::Literal { .. }) => continue,
            Ok(_) => return false,
            Err(_) => return true,
        }
    }
    true
}

#[pyclass(frozen, module = "exprcore", name = "_Normaliser")]
pub struct Normaliser {
    known: Option<Py<PyAny>>,
}

#[pymethods]
impl Normaliser {
    #[new]
    #[pyo3(signature = (known=None))]
    fn new(known: Option<Py<PyAny>>) -> Self {
        Normaliser { known }
    }

    fn normalise<'py>(slf: &Bound<'py, Self>, e: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        walk(slf, e)
    }

    fn has_a_value(slf: &Bound<'_, Self>, e: &Bound<'_, PyAny>) -> PyResult<bool> {
        has_a_value(slf, e)
    }

    fn _holds<'py>(slf: &Bound<'py, Self>, condition: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        holds(slf, condition)
    }
}

fn is_lambda(py: Python<'_>, e: &Expr) -> PyResult<bool> {
    let Form::Apply { head, .. } = &e.form else { return Ok(false) };
    if !matches!(&head.get().form, Form::Declared { behaviour, .. } if behaviour.is_lambda.load(Ordering::Relaxed)) {
        return Ok(false);
    }
    let Some(lambda_functions) = hooks()?.functions_globals.bind(py).get_item(intern!(py, "_lambda_functions"))? else {
        return Ok(false);
    };
    let head = head.bind(py);
    let inputs = head.getattr(intern!(py, "kind"))?.getattr(intern!(py, "inputs"))?;
    Ok(lambda_functions.call_method1(intern!(py, "get"), (inputs,))?.is(head))
}

fn is_left_alone(py: Python<'_>, e: &Expr) -> PyResult<bool> {
    Ok(!matches!(e.form, Form::Apply { .. }) || is_lambda(py, e)?)
}

struct Visit<'py> {
    head: Bound<'py, PyAny>,
    args: Bound<'py, PyTuple>,
    next: usize,
    done: Vec<Bound<'py, PyAny>>,
}

impl<'py> Visit<'py> {
    fn of(e: &Bound<'py, Expr>) -> Self {
        let py = e.py();
        let Form::Apply { head, args } = &e.get().form else { unreachable!("only applications are visited") };
        let args = args.bind(py).clone();
        Visit { head: head.bind(py).clone().into_any(), done: Vec::with_capacity(args.len() + 1), args, next: 0 }
    }

    fn next_child(&mut self) -> Option<Bound<'py, PyAny>> {
        let child = match self.next {
            0 => Some(self.head.clone()),
            i => self.args.get_item(i - 1).ok(),
        };
        self.next += 1;
        child
    }
}

fn walk<'py>(normaliser: &Bound<'py, Normaliser>, root: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    let root = match root.cast_exact::<Expr>() {
        Ok(root) if !is_left_alone(root.py(), root.get())? => root,
        Ok(_) => return Ok(root.clone()),
        Err(_) => return Err(PyAttributeError::new_err(format!(
            "'{}' object has no attribute 'is_atom'",
            root.get_type().name()?
        ))),
    };
    let mut stack = vec![Visit::of(root)];
    loop {
        let visit = stack.last_mut().expect("the stack holds the root until the end");
        match visit.next_child() {
            Some(child) => {
                let child_expr = child.cast_exact::<Expr>()?;
                if is_left_alone(child_expr.py(), child_expr.get())? {
                    visit.done.push(child);
                } else {
                    let next = Visit::of(child_expr);
                    stack.push(next);
                }
            }
            None => {
                let done = stack.pop().expect("a visit is on the stack").done;
                let value = finish_node(normaliser, done)?;
                match stack.last_mut() {
                    Some(parent) => parent.done.push(value),
                    None => return Ok(value),
                }
            }
        }
    }
}

fn finish_node<'py>(normaliser: &Bound<'py, Normaliser>, done: Vec<Bound<'py, PyAny>>) -> PyResult<Bound<'py, PyAny>> {
    let mut done = done.into_iter();
    let head = done.next().expect("a visit has a head");
    let args: Vec<Bound<'py, PyAny>> = done.collect();
    let is_associative = match head.cast_exact::<Expr>() {
        Ok(head) => properties_of(head)?.is_some_and(|properties| properties.is_associative),
        Err(_) => head.getattr("properties")?.getattr("is_associative")?.is_truthy()?,
    };
    let args = if is_associative { flattened(&head, args)? } else { args };
    at_node(normaliser, &head, args)
}

fn flattened<'py>(head: &Bound<'py, PyAny>, args: Vec<Bound<'py, PyAny>>) -> PyResult<Vec<Bound<'py, PyAny>>> {
    let py = head.py();
    let mut flat = Vec::with_capacity(args.len());
    for arg in args {
        let Ok(expr) = arg.cast_exact::<Expr>() else {
            if arg.getattr("is_atom")?.is_truthy()? || arg.getattr("head")?.ne(head)? {
                flat.push(arg);
            } else {
                flat.extend(arg.getattr("args")?.try_iter()?.collect::<PyResult<Vec<_>>>()?);
            }
            continue;
        };
        let inner_args = match &expr.get().form {
            Form::Apply { head: inner_head, args: inner_args } => {
                let inner_head = inner_head.bind(py);
                let same_head = match head.cast_exact::<Expr>() {
                    Ok(head) => same_expr(inner_head, head)?,
                    Err(_) => !inner_head.as_any().ne(head)?,
                };
                same_head.then(|| inner_args.bind(py).clone())
            }
            _ => None,
        };
        match inner_args {
            Some(inner_args) => flat.extend(inner_args.iter()),
            None => flat.push(arg),
        }
    }
    Ok(flat)
}

fn holds<'py>(normaliser: &Bound<'py, Normaliser>, condition: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    let py = condition.py();
    if crate::stack::is_nearly_full() {
        return Err(PyRecursionError::new_err("maximum recursion depth exceeded while normalising a condition"));
    }
    if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while normalising a condition".as_ptr()) } != 0 {
        return Err(PyErr::fetch(py));
    }
    let condition = walk(normaliser, condition);
    unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
    let condition = condition?;
    let hooks = hooks()?;
    let true_ = hooks.true_.bind(py);
    let is_true = match condition.cast_exact::<Expr>() {
        Ok(condition) => PyBool::new(py, same_expr(condition, true_)?).to_owned().into_any(),
        Err(_) => condition.rich_compare(true_, CompareOp::Eq)?,
    };
    if is_true.is_truthy()? {
        return Ok(is_true);
    }
    let known_true = match &normaliser.get().known {
        Some(known) => known.bind(py).call1((condition,))?.is(PyBool::new(py, true)),
        None => false,
    };
    Ok(PyBool::new(py, known_true).to_owned().into_any())
}

pub fn has_a_value<'py>(normaliser: &Bound<'py, Normaliser>, e: &Bound<'py, PyAny>) -> PyResult<bool> {
    match e.cast_exact::<Expr>() {
        Ok(e) => expr_has_a_value(normaliser, e),
        Err(_) => {
            let py = e.py();
            let holds = normaliser.getattr("_holds")?;
            hooks()?.has_a_value.bind(py).call1((e, holds))?.is_truthy()
        }
    }
}

enum Start<'py> {
    Known(bool),
    Pending(Bound<'py, PyAny>, Bound<'py, PyTuple>, usize),
}

fn start_deciding<'py>(e: &Bound<'py, Expr>) -> PyResult<Start<'py>> {
    let py = e.py();
    let Form::Apply { head, args } = &e.get().form else { return Ok(Start::Known(true)) };
    if !matches!(head.get().form, Form::Declared { .. }) {
        return Ok(Start::Known(false));
    }
    let args = args.bind(py);
    let head = head.bind(py);
    let Some(domains) = hooks()?.domains_globals.bind(py).get_item(intern!(py, "_domains"))? else {
        return Ok(Start::Known(false));
    };
    let Some(condition) = domains.cast::<PyDict>()?.get_item(head)? else { return Ok(Start::Known(false)) };
    if condition.is_none() {
        return Ok(Start::Known(false));
    }
    let names = match &head.get().form {
        Form::Declared { names: Some(names), .. } => names.bind(py).clone(),
        _ => PyTuple::empty(py),
    };
    let inputs = head.get().kind.signature.as_ref().map_or(&[][..], |signature| &signature.inputs[..]);
    let parameters: Vec<(KindRef, Bound<'py, PyAny>)> =
        inputs.iter().zip(names.iter()).take(args.len()).map(|(kind, name)| (*kind, name)).collect();
    let condition = with_arguments(condition.cast_exact::<Expr>()?, &parameters, args)?;
    Ok(Start::Pending(condition.into_any(), args.clone(), 0))
}

fn with_arguments<'py>(
    e: &Bound<'py, Expr>,
    parameters: &[(KindRef, Bound<'py, PyAny>)],
    args: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, Expr>> {
    let py = e.py();
    match &e.get().form {
        Form::Symbol { name } => {
            for (position, (kind, parameter)) in parameters.iter().enumerate() {
                if same_kind(e.get().kind, *kind) && name.bind(py).as_any().eq(parameter)? {
                    return Ok(args.get_item(position)?.cast_into()?);
                }
            }
            Ok(e.clone())
        }
        Form::Apply { head, args: children } => {
            if crate::stack::is_nearly_full() {
                return Err(PyRecursionError::new_err("maximum recursion depth exceeded while finding a domain"));
            }
            let head = with_arguments(head.bind(py), parameters, args)?;
            let mut replaced = Vec::with_capacity(children.bind(py).len());
            for child in children.bind(py).iter() {
                replaced.push(with_arguments(child.cast_exact::<Expr>()?, parameters, args)?);
            }
            apply(&head, &PyTuple::new(py, replaced)?)
        }
        _ => Ok(e.clone()),
    }
}

pub fn expr_has_a_value<'py>(normaliser: &Bound<'py, Normaliser>, e: &Bound<'py, Expr>) -> PyResult<bool> {
    let mut pending = match start_deciding(e)? {
        Start::Known(has_a_value) => return Ok(has_a_value),
        start => vec![start],
    };
    let py = e.py();
    while let Some(Start::Pending(condition, args, next)) = pending.last_mut() {
        if *next < args.len() {
            let arg = args.get_item(*next)?.cast_into::<Expr>()?;
            *next += 1;
            match start_deciding(&arg).map_err(|error| as_in_a_generator(py, error))? {
                Start::Known(true) => {}
                Start::Known(false) => return Ok(false),
                start => pending.push(start),
            }
        } else {
            let condition = condition.clone();
            pending.pop();
            let condition_holds = match holds(normaliser, &condition) {
                Err(error) if !pending.is_empty() => Err(as_in_a_generator(py, error)),
                result => result,
            };
            if !condition_holds?.is(PyBool::new(py, true)) {
                return Ok(false);
            }
        }
    }
    Ok(true)
}

fn as_in_a_generator(py: Python<'_>, error: PyErr) -> PyErr {
    if !error.is_instance_of::<PyStopIteration>(py) {
        return error;
    }
    let raised = PyRuntimeError::new_err("generator raised StopIteration");
    raised.set_cause(py, Some(error));
    raised
}

fn at_node<'py>(
    normaliser: &Bound<'py, Normaliser>,
    head: &Bound<'py, PyAny>,
    args: Vec<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = head.py();
    if should_evaluate(&args) {
        if let Some(literal) = crate::integers::evaluated(head, &args)? {
            return Ok(literal);
        }
        let literal = hooks()?.evaluate.bind(py).call1((head, PyList::new(py, &args)?))?;
        if !literal.is_none() {
            return Ok(literal);
        }
    }
    match head.cast_exact::<Expr>() {
        Ok(head) => apply_property_steps(normaliser, head, args),
        Err(_) => apply_property_steps_in_python(normaliser, head, &args),
    }
}

fn apply_property_steps_in_python<'py>(
    normaliser: &Bound<'py, Normaliser>,
    head: &Bound<'py, PyAny>,
    args: &[Bound<'py, PyAny>],
) -> PyResult<Bound<'py, PyAny>> {
    let py = head.py();
    let has_a_value = normaliser.getattr("has_a_value")?;
    hooks()?.apply_property_steps.bind(py).call1((head, PyList::new(py, args)?, has_a_value))
}

#[pyfunction(name = "_register_step")]
fn register_step(name: &Bound<'_, PyString>, function: Py<PyAny>, commutative_only: &Bound<'_, PyAny>, per_argument: &Bound<'_, PyAny>) -> PyResult<()> {
    let commutative_only = commutative_only.is_truthy()?;
    let per_argument = per_argument.is_truthy()?;
    let name = property_name(name)?;
    let replaced = STEPS
        .lock()
        .unwrap_or_else(PoisonError::into_inner)
        .insert(name, RegisteredStep { function, commutative_only, per_argument });
    STEPS_VERSION.fetch_add(1, Ordering::Release);
    drop(replaced);
    Ok(())
}

#[pyfunction(name = "_use_built_in_steps")]
fn use_built_in_steps(identity: Py<PyAny>, idempotent: Py<PyAny>, absorbing: Py<PyAny>) {
    let built_in = Some(Arc::new([identity, idempotent, absorbing]));
    let replaced = std::mem::replace(&mut *BUILT_IN_STEPS.lock().unwrap_or_else(PoisonError::into_inner), built_in);
    STEPS_VERSION.fetch_add(1, Ordering::Release);
    drop(replaced);
}

fn declared_function<'a>(function: &'a Bound<'_, Expr>, what: &str) -> PyResult<&'a Behaviour> {
    match &function.get().form {
        Form::Declared { behaviour, .. } => Ok(behaviour),
        _ => Err(PyTypeError::new_err(format!("{what} expects a declared function, got {}", function.repr()?))),
    }
}

fn property_name(name: &Bound<'_, PyString>) -> PyResult<Vec<u8>> {
    match name.to_str() {
        Ok(name) => Ok(name.as_bytes().to_vec()),
        Err(_) => {
            let encoded = name.call_method1(intern!(name.py(), "encode"), ("utf-8", "surrogatepass"))?;
            Ok(encoded.cast_into::<PyBytes>()?.as_bytes().to_vec())
        }
    }
}

#[pyfunction(name = "_declare_properties_in_core")]
fn declare_properties_in_core(function: &Bound<'_, Expr>, declared: Vec<(Bound<'_, PyString>, Py<PyAny>)>) -> PyResult<()> {
    let py = function.py();
    let declared =
        declared.into_iter().map(|(name, value)| Ok((property_name(&name)?, value))).collect::<PyResult<Vec<_>>>()?;
    let behaviour = declared_function(function, "_declare_properties_in_core")?;
    let flag = |name: &[u8]| -> PyResult<bool> {
        match declared.iter().find(|(declared_name, _)| declared_name == name) {
            Some((_, value)) => value.bind(py).is_truthy(),
            None => Ok(false),
        }
    };
    let properties = HeadProperties {
        is_associative: flag(b"is_associative")?,
        is_commutative: flag(b"is_commutative")?,
        identity_element: declared
            .iter()
            .find(|(name, _)| name == b"identity_element")
            .map(|(_, value)| value.clone_ref(py)),
        declared,
        resolved: Mutex::new(None),
    };
    behaviour
        .properties
        .set(py, properties)
        .map_err(|_| PyValueError::new_err(format!("the properties of {} are already declared", function.repr().map(|r| r.to_string()).unwrap_or_default())))
}

#[pyfunction(name = "_mark_lambda")]
fn mark_lambda(function: &Bound<'_, Expr>) -> PyResult<()> {
    declared_function(function, "_mark_lambda")?.is_lambda.store(true, Ordering::Relaxed);
    Ok(())
}

#[pyfunction(name = "_set_normalise_hooks")]
fn set_normalise_hooks(
    evaluate: Py<PyAny>,
    domains_globals: Py<PyDict>,
    functions_globals: Py<PyDict>,
    true_: Py<Expr>,
    has_a_value: Py<PyAny>,
    apply_property_steps: Py<PyAny>,
) {
    let hooks = Some(Arc::new(Hooks { evaluate, domains_globals, functions_globals, true_, has_a_value, apply_property_steps }));
    let replaced = std::mem::replace(&mut *HOOKS.lock().unwrap_or_else(PoisonError::into_inner), hooks);
    drop(replaced);
}

pub fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Normaliser>()?;
    m.add_function(wrap_pyfunction!(register_step, m)?)?;
    m.add_function(wrap_pyfunction!(use_built_in_steps, m)?)?;
    m.add_function(wrap_pyfunction!(declare_properties_in_core, m)?)?;
    m.add_function(wrap_pyfunction!(mark_lambda, m)?)?;
    m.add_function(wrap_pyfunction!(set_normalise_hooks, m)?)?;
    Ok(())
}
