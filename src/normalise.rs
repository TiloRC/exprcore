use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, LazyLock, Mutex, PoisonError};

use pyo3::exceptions::{PyAttributeError, PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyBool, PyList, PySet, PyTuple};

use crate::{apply, sorted_expressions, structural_eq, Expr, Form, PROPERTIES};

pub struct Behaviour {
    properties: PyOnceLock<HeadProperties>,
    is_lambda: AtomicBool,
}

impl Behaviour {
    pub fn new() -> Self {
        Behaviour { properties: PyOnceLock::new(), is_lambda: AtomicBool::new(false) }
    }
}

struct HeadProperties {
    is_associative: bool,
    is_commutative: bool,
    identity_element: Option<Py<PyAny>>,
    declared: Vec<(String, Py<PyAny>)>,
    resolved: Mutex<Option<(usize, Arc<[ResolvedStep]>)>>,
}

#[derive(Clone, Copy, PartialEq)]
enum Action {
    NoCopiesOfTheIdentity,
    OneCopyOfEach,
    OnlyTheAbsorbingElement,
    PythonPerArgument,
    PythonWhole,
}

struct ResolvedStep {
    action: Action,
    declared_value: Option<Py<PyAny>>,
}

struct RegisteredStep {
    function: Py<PyAny>,
    commutative_only: bool,
    per_argument: bool,
}

static STEPS: LazyLock<Mutex<HashMap<String, RegisteredStep>>> = LazyLock::new(|| Mutex::new(HashMap::new()));
static STEPS_VERSION: AtomicUsize = AtomicUsize::new(0);
static BUILT_IN_STEPS: PyOnceLock<[Py<PyAny>; 3]> = PyOnceLock::new();

struct Hooks {
    evaluate: Py<PyAny>,
    domain_of: Py<PyAny>,
    true_: Py<Expr>,
    has_a_value: Py<PyAny>,
    apply_property_steps: Py<PyAny>,
}

static HOOKS: PyOnceLock<Hooks> = PyOnceLock::new();

fn hooks(py: Python<'_>) -> PyResult<&Hooks> {
    HOOKS.get(py).ok_or_else(|| PyRuntimeError::new_err("exprcore.normalising sets the hooks of normalise"))
}

fn built_in_action(py: Python<'_>, step: &RegisteredStep, has_value: bool) -> Action {
    let python_action = if step.per_argument { Action::PythonPerArgument } else { Action::PythonWhole };
    let Some([identity, idempotent, absorbing]) = BUILT_IN_STEPS.get(py) else { return python_action };
    let function = step.function.bind(py);
    match (step.per_argument, has_value) {
        (true, true) if function.is(identity) => Action::NoCopiesOfTheIdentity,
        (true, false) if function.is(idempotent) => Action::OneCopyOfEach,
        (false, true) if function.is(absorbing) => Action::OnlyTheAbsorbingElement,
        _ => python_action,
    }
}

impl HeadProperties {
    fn steps(&self, py: Python<'_>) -> Arc<[ResolvedStep]> {
        let version = STEPS_VERSION.load(Ordering::Acquire);
        let mut resolved = self.resolved.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some((resolved_version, steps)) = resolved.as_ref() {
            if *resolved_version == version {
                return steps.clone();
            }
        }
        let registered = STEPS.lock().unwrap_or_else(PoisonError::into_inner);
        let mut steps = Vec::new();
        for (name, value) in &self.declared {
            let Some(step) = registered.get(name) else { continue };
            if step.commutative_only && !self.is_commutative {
                continue;
            }
            let has_value = !name.starts_with("is_");
            steps.push(ResolvedStep {
                action: built_in_action(py, step, has_value),
                declared_value: has_value.then(|| value.clone_ref(py)),
            });
        }
        let steps: Arc<[ResolvedStep]> = steps.into();
        *resolved = Some((version, steps.clone()));
        steps
    }
}

fn properties_of<'a>(head: &'a Bound<'_, Expr>) -> PyResult<Option<&'a HeadProperties>> {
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

fn same_list<'py>(a: &[Bound<'py, Expr>], b: &[Bound<'py, Expr>]) -> PyResult<bool> {
    if a.len() != b.len() {
        return Ok(false);
    }
    for (x, y) in a.iter().zip(b) {
        if !same_expr(x, y)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn as_any<'py>(args: &[Bound<'py, Expr>]) -> Vec<Bound<'py, PyAny>> {
    args.iter().map(|arg| arg.clone().into_any()).collect()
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

    fn _holds(slf: &Bound<'_, Self>, condition: &Bound<'_, PyAny>) -> PyResult<bool> {
        holds(slf, condition)
    }
}

fn is_lambda(e: &Expr) -> bool {
    let Form::Apply { head, .. } = &e.form else { return false };
    matches!(&head.get().form, Form::Declared { behaviour, .. } if behaviour.is_lambda.load(Ordering::Relaxed))
}

fn is_left_alone(e: &Expr) -> bool {
    !matches!(e.form, Form::Apply { .. }) || is_lambda(e)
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
        Ok(root) if !is_left_alone(root.get()) => root,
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
                if is_left_alone(child_expr.get()) {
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

fn holds<'py>(normaliser: &Bound<'py, Normaliser>, condition: &Bound<'py, PyAny>) -> PyResult<bool> {
    let py = condition.py();
    if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while normalising a condition".as_ptr()) } != 0 {
        return Err(PyErr::fetch(py));
    }
    let condition = walk(normaliser, condition);
    unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
    let condition = condition?;
    let true_ = hooks(py)?.true_.bind(py);
    let is_true = match condition.cast_exact::<Expr>() {
        Ok(condition) => same_expr(condition, true_)?,
        Err(_) => condition.eq(true_)?,
    };
    if is_true {
        return Ok(true);
    }
    match &normaliser.get().known {
        Some(known) => Ok(known.bind(py).call1((condition,))?.is(PyBool::new(py, true))),
        None => Ok(false),
    }
}

fn has_a_value<'py>(normaliser: &Bound<'py, Normaliser>, e: &Bound<'py, PyAny>) -> PyResult<bool> {
    match e.cast_exact::<Expr>() {
        Ok(e) => expr_has_a_value(normaliser, e),
        Err(_) => {
            let py = e.py();
            let holds = normaliser.getattr("_holds")?;
            hooks(py)?.has_a_value.bind(py).call1((e, holds))?.is_truthy()
        }
    }
}

fn expr_has_a_value<'py>(normaliser: &Bound<'py, Normaliser>, e: &Bound<'py, Expr>) -> PyResult<bool> {
    let py = e.py();
    let Form::Apply { head, args } = &e.get().form else { return Ok(true) };
    if !matches!(head.get().form, Form::Declared { .. }) {
        return Ok(false);
    }
    let condition = hooks(py)?.domain_of.bind(py).call1((e,))?;
    if condition.is_none() {
        return Ok(false);
    }
    if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while deciding whether an expression has a value".as_ptr()) } != 0 {
        return Err(PyErr::fetch(py));
    }
    let args_have_values = (|| -> PyResult<bool> {
        for arg in args.bind(py).iter() {
            if !expr_has_a_value(normaliser, &arg.cast_into()?)? {
                return Ok(false);
            }
        }
        Ok(true)
    })();
    unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
    Ok(args_have_values? && holds(normaliser, &condition)?)
}

fn at_node<'py>(
    normaliser: &Bound<'py, Normaliser>,
    head: &Bound<'py, PyAny>,
    args: Vec<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = head.py();
    if should_evaluate(&args) {
        let literal = hooks(py)?.evaluate.bind(py).call1((head, PyList::new(py, &args)?))?;
        if !literal.is_none() {
            return Ok(literal);
        }
    }
    apply_property_steps(normaliser, head, args)
}

fn apply_property_steps_in_python<'py>(
    normaliser: &Bound<'py, Normaliser>,
    head: &Bound<'py, PyAny>,
    args: &[Bound<'py, PyAny>],
) -> PyResult<Bound<'py, PyAny>> {
    let py = head.py();
    let has_a_value = normaliser.getattr("has_a_value")?;
    hooks(py)?.apply_property_steps.bind(py).call1((head, PyList::new(py, args)?, has_a_value))
}

fn apply_property_steps<'py>(
    normaliser: &Bound<'py, Normaliser>,
    head: &Bound<'py, PyAny>,
    args: Vec<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = head.py();
    let Ok(head) = head.cast_exact::<Expr>() else {
        return apply_property_steps_in_python(normaliser, head, &args);
    };
    let properties = properties_of(head)?;
    let steps = properties.map(|properties| properties.steps(py));
    let steps: &[ResolvedStep] = steps.as_deref().unwrap_or(&[]);
    let all_native = steps.iter().all(|step| !matches!(step.action, Action::PythonPerArgument | Action::PythonWhole));
    let exprs: Option<Vec<Bound<'py, Expr>>> = args.iter().map(|arg| arg.cast_exact::<Expr>().ok().cloned()).collect();
    let (true, Some(mut args)) = (all_native, exprs) else {
        return apply_property_steps_in_python(normaliser, head.as_any(), &args);
    };
    let is_associative = properties.is_some_and(|properties| properties.is_associative);
    let is_commutative = properties.is_some_and(|properties| properties.is_commutative);
    if is_associative || args.len() == 2 {
        args = apply_steps_until_unchanged(normaliser, head, args, is_commutative, steps)?;
        if args.len() == 1 {
            return Ok(args.pop().expect("one argument").into_any());
        }
        if let (true, Some(identity)) = (args.is_empty(), properties.and_then(|p| p.identity_element.as_ref())) {
            return Ok(identity.bind(py).clone());
        }
    }
    if is_commutative {
        args = sorted_exprs(&args)?;
    }
    Ok(apply(head, &PyTuple::new(py, &args)?)?.into_any())
}

fn sorted_exprs<'py>(args: &[Bound<'py, Expr>]) -> PyResult<Vec<Bound<'py, Expr>>> {
    let sorted = sorted_expressions(&as_any(args))?;
    Ok(sorted.into_iter().map(|arg| arg.cast_into().expect("sorting keeps expressions")).collect())
}

fn apply_steps_until_unchanged<'py>(
    normaliser: &Bound<'py, Normaliser>,
    head: &Bound<'py, Expr>,
    mut args: Vec<Bound<'py, Expr>>,
    is_commutative: bool,
    steps: &[ResolvedStep],
) -> PyResult<Vec<Bound<'py, Expr>>> {
    let py = head.py();
    let mut seen_before: Vec<Vec<Bound<'py, Expr>>> = Vec::new();
    loop {
        if is_commutative {
            args = sorted_exprs(&args)?;
        }
        if args.iter().any(|arg| arg.get().hash.is_none()) {
            let tuple = PyTuple::new(py, &args)?;
            return Err(error_of(PySet::empty(py)?.contains(tuple).map(drop)));
        }
        for earlier in &seen_before {
            if same_hashes(earlier, &args) && same_list(earlier, &args)? {
                return Err(PyRuntimeError::new_err(format!(
                    "the steps for {} never stop changing {}",
                    head.repr()?,
                    PyList::new(py, &args)?.repr()?
                )));
            }
        }
        seen_before.push(args.clone());
        let mut after_steps = args.clone();
        for step in steps {
            after_steps = apply_native_step(normaliser, step, after_steps)?;
        }
        if same_list(&after_steps, &args)? {
            return Ok(args);
        }
        args = after_steps;
    }
}

fn same_hashes(a: &[Bound<'_, Expr>], b: &[Bound<'_, Expr>]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(x, y)| x.get().hash == y.get().hash)
}

fn apply_native_step<'py>(
    normaliser: &Bound<'py, Normaliser>,
    step: &ResolvedStep,
    args: Vec<Bound<'py, Expr>>,
) -> PyResult<Vec<Bound<'py, Expr>>> {
    let py = normaliser.py();
    let value = step.declared_value.as_ref().map(|value| value.bind(py));
    match step.action {
        Action::NoCopiesOfTheIdentity => {
            let identity = value.expect("identity_element has a value").cast_exact::<Expr>()?;
            keep_copies(normaliser, args, |arg, copies| Ok(if same_expr(arg, identity)? { 0 } else { copies }))
        }
        Action::OneCopyOfEach => keep_copies(normaliser, args, |_, copies| Ok(copies.min(1))),
        Action::OnlyTheAbsorbingElement => {
            let absorbing = value.expect("absorbing_element has a value").cast_exact::<Expr>()?;
            only_the_absorbing_element(normaliser, args, absorbing)
        }
        Action::PythonPerArgument | Action::PythonWhole => unreachable!("Python steps are applied in Python"),
    }
}

fn keep_copies<'py>(
    normaliser: &Bound<'py, Normaliser>,
    args: Vec<Bound<'py, Expr>>,
    mut copies_to_keep: impl FnMut(&Bound<'py, Expr>, isize) -> PyResult<isize>,
) -> PyResult<Vec<Bound<'py, Expr>>> {
    let mut kept = Vec::with_capacity(args.len());
    let mut start = 0;
    while start < args.len() {
        let arg = &args[start];
        let mut end = start + 1;
        while end < args.len() && same_expr(arg, &args[end])? {
            end += 1;
        }
        let copies = (end - start) as isize;
        let mut keep = copies_to_keep(arg, copies)?;
        if keep == 0 && !expr_has_a_value(normaliser, arg)? {
            keep = copies;
        }
        for _ in 0..keep.max(0) {
            kept.push(arg.clone());
        }
        start = end;
    }
    Ok(kept)
}

fn only_the_absorbing_element<'py>(
    normaliser: &Bound<'py, Normaliser>,
    args: Vec<Bound<'py, Expr>>,
    absorbing: &Bound<'py, Expr>,
) -> PyResult<Vec<Bound<'py, Expr>>> {
    let mut found = false;
    for arg in &args {
        if same_expr(arg, absorbing)? {
            found = true;
            break;
        }
    }
    if !found {
        return Ok(args);
    }
    if absorbing.get().hash.is_none() {
        return Err(error_of(PySet::new(absorbing.py(), [absorbing]).map(drop)));
    }
    let mut removed_applications: Vec<&Bound<'py, Expr>> = Vec::new();
    for arg in &args {
        if matches!(arg.get().form, Form::Apply { .. }) && !same_expr(arg, absorbing)? {
            removed_applications.push(arg);
        }
    }
    let all_have_values = match removed_applications.as_slice() {
        [] => true,
        [first, rest @ ..] if all_equal(first, rest)? => expr_has_a_value(normaliser, first)?,
        _ => removed_have_values_in_set_order(normaliser, &as_any(&args), &[absorbing.clone().into_any()])?,
    };
    Ok(if all_have_values { vec![absorbing.clone()] } else { args })
}

fn all_equal<'py>(first: &Bound<'py, Expr>, rest: &[&Bound<'py, Expr>]) -> PyResult<bool> {
    for other in rest {
        if !same_expr(first, other)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn removed_have_values_in_set_order<'py>(
    normaliser: &Bound<'py, Normaliser>,
    args: &[Bound<'py, PyAny>],
    new_args: &[Bound<'py, PyAny>],
) -> PyResult<bool> {
    let py = normaliser.py();
    let removed = PySet::new(py, args)?.as_any().sub(PySet::new(py, new_args)?)?;
    for arg in removed.try_iter()? {
        if !has_a_value(normaliser, &arg?)? {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction(name = "_register_step")]
fn register_step(name: String, function: Py<PyAny>, commutative_only: bool, per_argument: bool) {
    let mut steps = STEPS.lock().unwrap_or_else(PoisonError::into_inner);
    steps.insert(name, RegisteredStep { function, commutative_only, per_argument });
    STEPS_VERSION.fetch_add(1, Ordering::Release);
}

#[pyfunction(name = "_use_built_in_steps")]
fn use_built_in_steps(py: Python<'_>, identity: Py<PyAny>, idempotent: Py<PyAny>, absorbing: Py<PyAny>) -> PyResult<()> {
    BUILT_IN_STEPS
        .set(py, [identity, idempotent, absorbing])
        .map_err(|_| PyValueError::new_err("the built-in steps are already set"))?;
    STEPS_VERSION.fetch_add(1, Ordering::Release);
    Ok(())
}

fn declared_function<'a>(function: &'a Bound<'_, Expr>, what: &str) -> PyResult<&'a Behaviour> {
    match &function.get().form {
        Form::Declared { behaviour, .. } => Ok(behaviour),
        _ => Err(PyTypeError::new_err(format!("{what} expects a declared function, got {}", function.repr()?))),
    }
}

#[pyfunction(name = "_declare_properties_in_core")]
fn declare_properties_in_core(function: &Bound<'_, Expr>, declared: Vec<(String, Py<PyAny>)>) -> PyResult<()> {
    let py = function.py();
    let behaviour = declared_function(function, "_declare_properties_in_core")?;
    let flag = |name: &str| -> PyResult<bool> {
        match declared.iter().find(|(declared_name, _)| declared_name == name) {
            Some((_, value)) => value.bind(py).is_truthy(),
            None => Ok(false),
        }
    };
    let properties = HeadProperties {
        is_associative: flag("is_associative")?,
        is_commutative: flag("is_commutative")?,
        identity_element: declared
            .iter()
            .find(|(name, _)| name == "identity_element")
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
    py: Python<'_>,
    evaluate: Py<PyAny>,
    domain_of: Py<PyAny>,
    true_: Py<Expr>,
    has_a_value: Py<PyAny>,
    apply_property_steps: Py<PyAny>,
) -> PyResult<()> {
    HOOKS
        .set(py, Hooks { evaluate, domain_of, true_, has_a_value, apply_property_steps })
        .map_err(|_| PyValueError::new_err("the hooks of normalise are already set"))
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
