//! Properties of declared functions, the step registry, flat and unordered records.

use std::sync::atomic::{AtomicU64, Ordering as AtOrd};
use std::sync::{Arc, OnceLock, RwLock};

use pyo3::exceptions::{PyAttributeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyString};

use crate::expr::{apply_checked, expr_repr, Expr, FuncInfo};
use crate::kinds::call_kind;
use crate::util::repr_of;

pub static EPOCH: AtomicU64 = AtomicU64::new(1);

pub fn bump_epoch() {
    EPOCH.fetch_add(1, AtOrd::SeqCst);
}

pub const IS_ASSOCIATIVE: usize = 0;
pub const IS_COMMUTATIVE: usize = 1;
pub const IDENTITY: usize = 2;
pub const ABSORBING: usize = 3;
pub const IDEMPOTENT: usize = 4;

pub enum StepImpl {
    Identity,
    Absorbing,
    Idempotent,
    User { func: Py<PyAny>, per_argument: bool, commutative_only: bool },
}

pub struct PropDecl {
    pub name: String,
    pub element: bool,
    pub flag: bool,
    pub step: Option<Arc<StepImpl>>,
}

fn registry() -> &'static RwLock<Vec<PropDecl>> {
    static R: OnceLock<RwLock<Vec<PropDecl>>> = OnceLock::new();
    R.get_or_init(|| {
        let mk = |name: &str, element: bool, step: Option<StepImpl>| PropDecl {
            name: name.to_string(),
            element,
            flag: name.starts_with("is_"),
            step: step.map(Arc::new),
        };
        RwLock::new(vec![
            mk("is_associative", false, None),
            mk("is_commutative", false, None),
            mk("identity_element", true, Some(StepImpl::Identity)),
            mk("absorbing_element", true, Some(StepImpl::Absorbing)),
            mk("is_idempotent", false, Some(StepImpl::Idempotent)),
        ])
    })
}

pub fn prop_index(name: &str) -> Option<usize> {
    registry().read().unwrap().iter().position(|p| p.name == name)
}

/// One step of a head, in the order its properties were declared.
pub enum PlanStep {
    Identity(Py<Expr>),
    Absorbing(Py<Expr>),
    Idempotent,
    User { func: Py<PyAny>, per_argument: bool, value: Option<Py<PyAny>> },
}

pub struct Plan {
    pub flat: bool,
    pub unordered: bool,
    pub identity: Option<Py<Expr>>,
    /// Some step is the user's (Python code that may see the state's list).
    pub has_user: bool,
    /// The EPOCH this plan was made in; a newer epoch means it may be out of date.
    pub epoch: u64,
    /// One entry per declared property, in the order declared; None where it has no step.
    pub steps: Vec<Option<PlanStep>>,
}

pub fn plan_of(py: Python<'_>, f: &FuncInfo) -> Arc<Plan> {
    let epoch = EPOCH.load(AtOrd::SeqCst);
    if let Some(p) = &*f.plan.load() {
        if p.epoch == epoch {
            return p.clone();
        }
    }
    let mut steps = Vec::new();
    let mut identity = None;
    let declared: Vec<(usize, Py<PyAny>)> = match f.props.read().unwrap().as_ref() {
        Some(v) => v.iter().map(|(i, v)| (*i, v.clone_ref(py))).collect(),
        None => vec![],
    };
    // normalise follows the declared properties, not the flat and unordered records.
    let flat = declared.iter().any(|(i, _)| *i == IS_ASSOCIATIVE);
    let unordered = declared.iter().any(|(i, _)| *i == IS_COMMUTATIVE);
    let reg = registry().read().unwrap();
    for (idx, value) in declared {
        let decl = &reg[idx];
        if idx == IDENTITY {
            identity = Some(value.bind(py).cast::<Expr>().unwrap().clone().unbind());
        }
        let step = match &decl.step {
            Some(s) => s,
            None => {
                steps.push(None);
                continue;
            }
        };
        match &**step {
            StepImpl::Identity => steps.push(Some(PlanStep::Identity(value.bind(py).cast::<Expr>().unwrap().clone().unbind()))),
            StepImpl::Absorbing => steps.push(Some(PlanStep::Absorbing(value.bind(py).cast::<Expr>().unwrap().clone().unbind()))),
            StepImpl::Idempotent => steps.push(Some(PlanStep::Idempotent)),
            StepImpl::User { func, per_argument, commutative_only } => {
                if *commutative_only && !unordered {
                    steps.push(None);
                    continue;
                }
                steps.push(Some(PlanStep::User {
                    func: func.clone_ref(py),
                    per_argument: *per_argument,
                    value: if decl.flag { None } else { Some(value) },
                }));
            }
        }
    }
    drop(reg);
    let has_user = steps.iter().any(|s| matches!(s, Some(PlanStep::User { .. })));
    let plan = Arc::new(Plan { flat, unordered, identity, has_user, epoch, steps });
    f.plan.store(Some(plan.clone()));
    plan
}

/// The properties of a function: an exprcore.properties.Properties object (a Python class with one
/// slot, as the reference's behaves like one) wrapping the dict of declared values. Equality and
/// hashing are those of the object (probe p58): every function without declared properties shares
/// one empty instance, and a function's own instance is made once.
static EMPTY_PROPERTIES: pyo3::sync::PyOnceLock<Py<PyAny>> = pyo3::sync::PyOnceLock::new();
static PROPERTIES_CLASS: pyo3::sync::PyOnceLock<Py<PyAny>> = pyo3::sync::PyOnceLock::new();

pub fn properties_class(py: Python<'_>) -> PyResult<&Bound<'_, PyAny>> {
    PROPERTIES_CLASS
        .get_or_try_init(py, || Ok::<_, PyErr>(py.import("exprcore.properties")?.getattr("Properties")?.unbind()))
        .map(|c| c.bind(py))
}

/// f.properties for an expression of function kind.
pub fn properties_of(py: Python<'_>, e: &Expr) -> PyResult<Py<PyAny>> {
    if let Some(info) = e.func() {
        if let Some(p) = info.props_obj.get() {
            return Ok(p.clone_ref(py));
        }
        let declared = info.props.read().unwrap().as_ref().map(|v| v.iter().map(|(i, v)| (*i, v.clone_ref(py))).collect::<Vec<_>>());
        if let Some(declared) = declared {
            let d = PyDict::new(py);
            {
                let reg = registry().read().unwrap();
                for (i, v) in declared {
                    d.set_item(&reg[i].name, v)?;
                }
            }
            let obj = properties_class(py)?.call1((d,))?.unbind();
            let _ = info.props_obj.set(obj);
            return Ok(info.props_obj.get().unwrap().clone_ref(py));
        }
    }
    let p = EMPTY_PROPERTIES.get_or_try_init(py, || Ok::<_, PyErr>(properties_class(py)?.call1((PyDict::new(py),))?.unbind()))?;
    Ok(p.clone_ref(py))
}

/// For Properties.__getattr__: whether a declared property is a flag (is_...); AttributeError
/// "NAME is not a property" for anything else.
#[pyfunction]
pub fn _property_flag(py: Python<'_>, name: &Bound<'_, PyAny>) -> PyResult<bool> {
    let idx = name.cast::<PyString>().ok().and_then(|n| n.to_str().ok().and_then(prop_index));
    match idx {
        Some(i) => Ok(registry().read().unwrap()[i].flag),
        None => {
            let msg = PyString::new(py, "{} is not a property").call_method1("format", (name,))?;
            Err(PyAttributeError::new_err(msg.unbind()))
        }
    }
}

#[pyfunction]
#[pyo3(signature = (name, element = None))]
pub fn declare_property(py: Python<'_>, name: &Bound<'_, PyAny>, element: Option<&Bound<'_, PyAny>>) -> PyResult<()> {
    let element = match element {
        Some(e) => e.is_truthy()?,
        None => false,
    };
    let ty = properties_class(py)?;
    let has = py.import("builtins")?.getattr("hasattr")?.call1((ty, name))?.is_truthy()?;
    let name = name.cast::<PyString>()?.to_string();
    if has || ["_declared", "__slots__", "__getattr__", "__firstlineno__", "__static_attributes__"].contains(&name.as_str()) {
        return Err(PyValueError::new_err(format!(
            "{} is already an attribute of Properties",
            name
        )));
    }
    let mut reg = registry().write().unwrap();
    if reg.iter().any(|p| p.name == name) {
        return Err(PyValueError::new_err(format!("{} is already a property", name)));
    }
    let flag = name.starts_with("is_");
    if flag && element {
        return Err(PyValueError::new_err(format!(
            "{} is True or False, so it cannot be an element",
            name
        )));
    }
    reg.push(PropDecl { name, element, flag, step: None });
    drop(reg);
    bump_epoch();
    Ok(())
}

pub fn declared_function_or_err<'py>(
    what: &str,
    f: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, Expr>> {
    if let Ok(e) = f.cast::<Expr>() {
        if e.get().func().is_some() {
            return Ok(e.clone());
        }
    }
    Err(PyTypeError::new_err(format!(
        "{} expects a declared function, got {}",
        what,
        repr_of(f)?
    )))
}

fn flat_check(py: Python<'_>, f: &Bound<'_, Expr>) -> PyResult<()> {
    let e = f.get();
    let info = e.func().unwrap();
    if info.flat.load(AtOrd::SeqCst) {
        return Err(PyValueError::new_err(format!(
            "{} is already recorded as flat",
            expr_repr(py, e)?
        )));
    }
    let k = e.kind.get();
    let inputs = k.inputs.as_ref().unwrap();
    let out = k.output.as_ref().unwrap();
    let ok = inputs.len() == 1 && inputs[0].get().is_run && inputs[0].get().params[0].is(out);
    if !ok {
        return Err(PyValueError::new_err(format!(
            "flat needs a function taking any number of arguments of the kind it returns, and no others, got {} of kind {}",
            expr_repr(py, e)?,
            k.name
        )));
    }
    Ok(())
}

fn unordered_check(py: Python<'_>, f: &Bound<'_, Expr>) -> PyResult<()> {
    let e = f.get();
    let info = e.func().unwrap();
    if info.unordered.load(AtOrd::SeqCst) {
        return Err(PyValueError::new_err(format!(
            "{} is already recorded as unordered",
            expr_repr(py, e)?
        )));
    }
    let k = e.kind.get();
    let inputs = k.inputs.as_ref().unwrap();
    if inputs.is_empty() || info.params.iter().any(|p| p.symbol_only) {
        return Err(PyValueError::new_err(format!(
            "unordered needs a function whose arguments can be reordered, got {} declared with {}",
            expr_repr(py, e)?,
            repr_of(info.params_tuple.bind(py).as_any())?
        )));
    }
    let mut first: Option<u64> = None;
    let mut ok = true;
    for i in inputs {
        let ik = i.get();
        let s = if ik.is_run { ik.params[0].get().serial } else { ik.serial };
        match first {
            None => first = Some(s),
            Some(f) if f != s => ok = false,
            _ => {}
        }
    }
    if !ok {
        return Err(PyValueError::new_err(format!(
            "unordered needs a function whose arguments all have one kind, got {} of kind {}",
            expr_repr(py, e)?,
            k.name
        )));
    }
    Ok(())
}

#[pyfunction]
pub fn flat(f: &Bound<'_, PyAny>) -> PyResult<()> {
    let e = declared_function_or_err("flat", f)?;
    flat_check(f.py(), &e)?;
    e.get().func().unwrap().flat.store(true, AtOrd::SeqCst);
    bump_epoch();
    Ok(())
}

#[pyfunction]
pub fn unordered(f: &Bound<'_, PyAny>) -> PyResult<()> {
    let e = declared_function_or_err("unordered", f)?;
    unordered_check(f.py(), &e)?;
    e.get().func().unwrap().unordered.store(true, AtOrd::SeqCst);
    bump_epoch();
    Ok(())
}

#[pyfunction]
pub fn is_flat(f: &Bound<'_, PyAny>) -> PyResult<bool> {
    let e = declared_function_or_err("is_flat", f)?;
    Ok(e.get().func().unwrap().flat.load(AtOrd::SeqCst))
}

#[pyfunction]
pub fn is_unordered(f: &Bound<'_, PyAny>) -> PyResult<bool> {
    let e = declared_function_or_err("is_unordered", f)?;
    Ok(e.get().func().unwrap().unordered.load(AtOrd::SeqCst))
}

/// head(a, value) with a = output_kind("a"): binds an element to the head's kind.
pub fn bind_element(py: Python<'_>, f: &Bound<'_, Expr>, value: &Bound<'_, PyAny>) -> PyResult<Py<Expr>> {
    let out = f.get().kind.get().output.as_ref().unwrap().bind(py).clone();
    let a = call_kind(&out, PyString::new(py, "a").as_any())?;
    let app = apply_checked(f, [a.bind(py).clone().into_any(), value.clone()], 2)?;
    Ok(app.get().args()[1].clone_ref(py))
}

#[pyfunction]
#[pyo3(signature = (f, **properties))]
pub fn declare_properties(
    py: Python<'_>,
    f: &Bound<'_, PyAny>,
    properties: Option<&Bound<'_, PyDict>>,
) -> PyResult<()> {
    let e = declared_function_or_err("declare_properties", f)?;
    let info = e.get().func().unwrap();
    if info.props.read().unwrap().is_some() {
        return Err(PyValueError::new_err(format!(
            "the properties of {} are already declared",
            expr_repr(py, e.get())?
        )));
    }
    let mut validated: Vec<(usize, Py<PyAny>)> = Vec::new();
    let mut want_flat = false;
    let mut want_unordered = false;
    if let Some(kw) = properties {
        for (k, v) in kw.iter() {
            let name = k.cast::<PyString>()?.to_string();
            let idx = match prop_index(&name) {
                Some(i) => i,
                None => return Err(PyTypeError::new_err(format!("{} is not a property", name))),
            };
            let (flag, element) = {
                let reg = registry().read().unwrap();
                (reg[idx].flag, reg[idx].element)
            };
            if flag {
                if !v.is_instance_of::<PyBool>() {
                    return Err(PyTypeError::new_err(format!(
                        "{} must be True or False, got {}",
                        name,
                        repr_of(&v)?
                    )));
                }
                if !v.is_truthy()? {
                    continue;
                }
                if idx == IS_ASSOCIATIVE {
                    want_flat = true;
                }
                if idx == IS_COMMUTATIVE {
                    want_unordered = true;
                }
                validated.push((idx, v.unbind()));
            } else if element {
                let bound = bind_element(py, &e, &v)?;
                validated.push((idx, bound.into_any()));
            } else {
                if v.is_none() || (v.is_instance_of::<PyBool>() && !v.is_truthy()?) {
                    continue;
                }
                validated.push((idx, v.unbind()));
            }
        }
    }
    // As in the reference, flat is recorded before unordered is checked.
    if want_flat {
        flat_check(py, &e)?;
        info.flat.store(true, AtOrd::SeqCst);
        bump_epoch();
    }
    if want_unordered {
        unordered_check(py, &e)?;
    }
    {
        let mut p = info.props.write().unwrap();
        if p.is_some() {
            return Err(PyValueError::new_err(format!(
                "the properties of {} are already declared",
                expr_repr(py, e.get())?
            )));
        }
        *p = Some(validated);
    }
    if want_flat {
        info.flat.store(true, AtOrd::SeqCst);
    }
    if want_unordered {
        info.unordered.store(true, AtOrd::SeqCst);
    }
    bump_epoch();
    Ok(())
}

#[pyclass(frozen, module = "exprcore.property_steps", name = "register")]
pub struct StepRegister {
    name: String,
    per_argument: bool,
    commutative_only: bool,
}

#[pymethods]
impl StepRegister {
    fn __call__(&self, function: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        let mut reg = registry().write().unwrap();
        let decl = reg.iter_mut().find(|p| p.name == self.name).unwrap();
        decl.step = Some(Arc::new(StepImpl::User {
            func: function.clone().unbind(),
            per_argument: self.per_argument,
            commutative_only: self.commutative_only,
        }));
        drop(reg);
        bump_epoch();
        Ok(function.clone().unbind())
    }
}

#[pyfunction]
#[pyo3(signature = (name, per_argument = None, commutative_only = None))]
pub fn step(
    name: &Bound<'_, PyAny>,
    per_argument: Option<&Bound<'_, PyAny>>,
    commutative_only: Option<&Bound<'_, PyAny>>,
) -> PyResult<StepRegister> {
    let name = match name.cast::<PyString>() {
        Ok(s) => s.to_string(),
        Err(_) => return Err(PyValueError::new_err(format!("{} is not a property", name.str()?))),
    };
    let reg = registry().read().unwrap();
    let decl = match reg.iter().find(|p| p.name == name) {
        Some(d) => d,
        None => return Err(PyValueError::new_err(format!("{} is not a property", name))),
    };
    if decl.step.is_some() {
        return Err(PyValueError::new_err(format!("{} already has a step", name)));
    }
    drop(reg);
    Ok(StepRegister {
        name,
        per_argument: match per_argument { Some(v) => v.is_truthy()?, None => false },
        commutative_only: match commutative_only { Some(v) => v.is_truthy()?, None => false },
    })
}

/// The declared value of a property of a function, if declared.
pub fn declared_value(py: Python<'_>, info: &FuncInfo, idx: usize) -> Option<Py<PyAny>> {
    info.props
        .read()
        .unwrap()
        .as_ref()
        .and_then(|v| v.iter().find(|(i, _)| *i == idx).map(|(_, v)| v.clone_ref(py)))
}

#[pyfunction]
pub fn is_property(name: &Bound<'_, PyAny>) -> PyResult<bool> {
    match name.cast::<PyString>() {
        Ok(s) => Ok(s.to_str().ok().and_then(prop_index).is_some()),
        // A dict lookup in the reference: an unhashable name fails.
        Err(_) => {
            PyDict::new(name.py()).contains(name)?;
            Ok(false)
        }
    }
}

pub static PROPERTIES_ON: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// exprcore.properties gives expressions their properties attribute when it is imported.
#[pyfunction]
pub fn _enable_properties() {
    PROPERTIES_ON.store(true, AtOrd::SeqCst);
}

/// Whether a step could still be registered for a property declared without one (always: steps
/// may be registered at any time, even while normalise runs).
pub fn no_steps_can_appear() -> bool {
    true
}
