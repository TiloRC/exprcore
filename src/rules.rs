//! Rules: pattern, replacement, condition, name, variables, erased.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyList, PyString, PyTuple};

use crate::expr::{apply_checked, expr_eq, expr_repr, to_expr_of_kind, Expr, Node};
use crate::globals::g;
use crate::kinds::call_kind;
use crate::props::{declared_value, ABSORBING, IDEMPOTENT, IDENTITY};
use crate::util::{repr_of, type_name};

/// The fields of a rule. Rule itself is a Python class with slots (exprcore/rules.py), as the
/// reference's behaves like one (attributes can be deleted, it can be subclassed and copied the
/// way a class with __slots__ is); its fields are checked and worked out here.
pub struct Rule {
    pub pattern: Py<Expr>,
    pub replacement: Py<Expr>,
    pub condition: Option<Py<Expr>>,
    pub name: Option<Py<PyString>>,
    pub variables: Vec<Py<Expr>>,
    pub erased: Vec<Py<Expr>>,
}

fn collect_symbols(py: Python<'_>, e: &Py<Expr>, out: &mut Vec<Py<Expr>>) -> PyResult<()> {
    crate::stack_guard!(collect_symbols(py, e, out));
    match &e.get().node {
        Node::Symbol(..) => {
            for s in out.iter() {
                if expr_eq(py, s.get(), e.get())? {
                    return Ok(());
                }
            }
            out.push(e.clone_ref(py));
        }
        Node::App(h, args) => {
            collect_symbols(py, h, out)?;
            for a in args.iter() {
                collect_symbols(py, a, out)?;
            }
        }
        _ => {}
    }
    Ok(())
}

fn find_lambda<'a>(e: &'a Py<Expr>) -> Option<&'a Py<Expr>> {
    crate::stack_guard_plain!(find_lambda(e));
    let x = e.get();
    if x.is_lambda() {
        return Some(e);
    }
    if let Node::App(h, args) = &x.node {
        if let Some(l) = find_lambda(h) {
            return Some(l);
        }
        for a in args.iter() {
            if let Some(l) = find_lambda(a) {
                return Some(l);
            }
        }
    }
    None
}

fn contains(py: Python<'_>, list: &[Py<Expr>], e: &Py<Expr>) -> PyResult<bool> {
    for s in list {
        if expr_eq(py, s.get(), e.get())? {
            return Ok(true);
        }
    }
    Ok(false)
}

pub fn make_rule(
    py: Python<'_>,
    pattern: &Bound<'_, PyAny>,
    replacement: &Bound<'_, PyAny>,
    when: Option<&Bound<'_, PyAny>>,
    name: Option<&Bound<'_, PyAny>>,
) -> PyResult<Rule> {
    let pattern = match pattern.cast::<Expr>() {
        Ok(p) => p.clone(),
        Err(_) => {
            return Err(PyTypeError::new_err(format!(
                "the pattern of a rule must be an expression, got {}",
                repr_of(pattern)?
            )))
        }
    };
    if pattern.get().is_symbol() {
        return Err(PyValueError::new_err(format!(
            "the pattern of a rule cannot be a bare symbol, got {}: it would match every expression of its kind",
            expr_repr(py, pattern.get())?
        )));
    }
    let pkind = pattern.get().kind.bind(py).clone();
    let replacement = match to_expr_of_kind(&pkind, replacement)? {
        Some(r) => r,
        None => {
            return Err(PyTypeError::new_err(format!(
                "the replacement must be an expression or a literal of {}, got {}: {}",
                pkind.get().name,
                type_name(replacement)?,
                repr_of(replacement)?
            )))
        }
    };
    if !replacement.get().kind.is(&pkind) {
        return Err(PyTypeError::new_err(format!(
            "the replacement must be of the pattern's kind {}, got {}: {}",
            pkind.get().name,
            replacement.get().kind.get().name,
            expr_repr(py, replacement.get())?
        )));
    }
    let condition = match when {
        None => None,
        Some(c) if c.is_none() => None,
        Some(c) => match c.cast::<Expr>() {
            Ok(e) if e.get().kind.is(&g().bool_kind) => Some(e.clone().unbind()),
            _ => {
                return Err(PyTypeError::new_err(format!(
                    "the condition of a rule must be a BoolKind expression, got {}",
                    repr_of(c)?
                )))
            }
        },
    };
    let name = match name {
        None => None,
        Some(n) if n.is_none() => None,
        Some(n) => match n.cast::<PyString>() {
            Ok(s) => Some(s.clone().unbind()),
            Err(_) => {
                return Err(PyTypeError::new_err(format!(
                    "the name of a rule must be a str or None, got {}",
                    repr_of(n)?
                )))
            }
        },
    };
    let pattern = pattern.unbind();
    let mut parts = vec![&pattern, &replacement];
    if let Some(c) = &condition {
        parts.push(c);
    }
    for p in &parts {
        if let Some(l) = find_lambda(p) {
            return Err(PyValueError::new_err(format!(
                "a rule cannot contain a Lambda yet, got {}: variables bound by a lambda need a design that does not exist yet",
                expr_repr(py, l.get())?
            )));
        }
    }
    let mut variables = Vec::new();
    collect_symbols(py, &pattern, &mut variables)?;
    let mut in_replacement = Vec::new();
    collect_symbols(py, &replacement, &mut in_replacement)?;
    let mut in_condition = Vec::new();
    if let Some(c) = &condition {
        collect_symbols(py, c, &mut in_condition)?;
    }
    // Two symbols with one name and different kinds.
    let mut all: Vec<&Py<Expr>> = variables.iter().collect();
    all.extend(in_replacement.iter());
    all.extend(in_condition.iter());
    for (i, a) in all.iter().enumerate() {
        for b in all[..i].iter() {
            if let (Node::Symbol(na, _), Node::Symbol(nb, _)) = (&a.get().node, &b.get().node) {
                if na == nb && !a.get().kind.is(&b.get().kind) {
                    return Err(PyValueError::new_err(format!(
                        "a rule cannot have two symbols named {} of different kinds, got {} and {}",
                        na,
                        b.get().kind.get().name,
                        a.get().kind.get().name
                    )));
                }
            }
        }
    }
    for s in &in_replacement {
        if !contains(py, &variables, s)? {
            return Err(PyValueError::new_err(format!(
                "every symbol of a rule must appear in its pattern, but {} is in the replacement only",
                expr_repr(py, s.get())?
            )));
        }
    }
    for s in &in_condition {
        if !contains(py, &variables, s)? {
            return Err(PyValueError::new_err(format!(
                "every symbol of a rule must appear in its pattern, but {} is in the condition only",
                expr_repr(py, s.get())?
            )));
        }
    }
    let mut erased = Vec::new();
    for v in &variables {
        if !contains(py, &in_replacement, v)? {
            erased.push(v.clone_ref(py));
        }
    }
    Ok(Rule { pattern, replacement, condition, name, variables, erased })
}

static RULE_CLASS: pyo3::sync::PyOnceLock<Py<PyAny>> = pyo3::sync::PyOnceLock::new();

/// exprcore.rules.Rule.
pub fn rule_class(py: Python<'_>) -> PyResult<&Bound<'_, PyAny>> {
    RULE_CLASS.get_or_try_init(py, || Ok::<_, PyErr>(py.import("exprcore.rules")?.getattr("Rule")?.unbind())).map(|c| c.bind(py))
}

const SLOTS: [&str; 6] = ["pattern", "replacement", "condition", "name", "variables", "erased"];

fn fields_tuple<'py>(py: Python<'py>, r: Rule) -> PyResult<Bound<'py, PyTuple>> {
    let cond: Py<PyAny> = match r.condition {
        Some(c) => c.into_any(),
        None => py.None(),
    };
    let name: Py<PyAny> = match r.name {
        Some(n) => n.into_any(),
        None => py.None(),
    };
    PyTuple::new(
        py,
        [
            r.pattern.into_any().into_bound(py),
            r.replacement.into_any().into_bound(py),
            cond.into_bound(py),
            name.into_bound(py),
            PyTuple::new(py, r.variables.iter().map(|v| v.bind(py)))?.into_any(),
            PyTuple::new(py, r.erased.iter().map(|v| v.bind(py)))?.into_any(),
        ],
    )
}

/// A Rule object with the given fields, without calling __init__.
pub fn new_rule(py: Python<'_>, r: Rule) -> PyResult<Py<PyAny>> {
    let cls = rule_class(py)?;
    let object = py.get_type::<pyo3::types::PyAny>();
    let obj = object.call_method1("__new__", (cls,))?;
    let setattr = object.getattr("__setattr__")?;
    for (slot, v) in SLOTS.iter().zip(fields_tuple(py, r)?.iter()) {
        setattr.call1((&obj, *slot, v))?;
    }
    Ok(obj.unbind())
}

/// The checked fields of Rule(pattern, replacement, when, name), in the order of SLOTS.
#[pyfunction]
#[pyo3(signature = (pattern, replacement, when = None, name = None))]
pub fn _rule_fields<'py>(
    py: Python<'py>,
    pattern: &Bound<'py, PyAny>,
    replacement: &Bound<'py, PyAny>,
    when: Option<&Bound<'py, PyAny>>,
    name: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyTuple>> {
    let depth = [Some(pattern), Some(replacement), when]
        .into_iter()
        .flatten()
        .filter_map(|x| x.cast::<Expr>().ok().map(|e| e.get().depth as usize))
        .max()
        .unwrap_or(0);
    let _hint = crate::util::DepthHint::new(depth);
    let r = make_rule(py, pattern, replacement, when, name)?;
    fields_tuple(py, r)
}

#[pyfunction]
#[pyo3(signature = (pattern, replacement, when = None, name = None))]
pub fn rule(
    py: Python<'_>,
    pattern: &Bound<'_, PyAny>,
    replacement: &Bound<'_, PyAny>,
    when: Option<&Bound<'_, PyAny>>,
    name: Option<&Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    let none = py.None().into_bound(py);
    Ok(rule_class(py)?.call1((pattern, replacement, when.unwrap_or(&none), name.unwrap_or(&none)))?.unbind())
}

#[pyfunction]
pub fn property_rules<'py>(py: Python<'py>, f: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyList>> {
    let e = match f.cast::<Expr>() {
        Ok(e) if e.get().kind.get().is_function() => e.clone(),
        Ok(_) => return Err(PyTypeError::new_err("'NoneType' object is not callable")),
        Err(_) => return Err(crate::util::missing_attr(f, "kind")),
    };
    let out = PyList::empty(py);
    if matches!(&e.get().node, Node::App(..)) {
        return Err(pyo3::exceptions::PyAttributeError::new_err("'NoneType' object has no attribute 'lower'"));
    }
    let info = match e.get().func() {
        Some(i) => i,
        None => return Ok(out),
    };
    // The reference lowers the head's name; an application or a Lambda has none.
    let fname = match &e.get().node {
        Node::Constant(c) => c.pyname.bind(py).call_method0("lower")?,
        _ => return Err(pyo3::exceptions::PyAttributeError::new_err("'NoneType' object has no attribute 'lower'")),
    };
    let okind = e.get().kind.get().output.as_ref().unwrap().bind(py).clone();
    let a = call_kind(&okind, PyString::new(py, "a").as_any())?;
    let ab = a.bind(py).clone().into_any();
    if let Some(v) = declared_value(py, info, IDENTITY) {
        let pat = apply_checked(&e, [ab.clone(), v.bind(py).clone()], 2)?;
        let r = make_rule(py, pat.bind(py).as_any(), &ab, None, Some(&fname.add("_identity")?))?;
        out.append(new_rule(py, r)?)?;
    }
    if let Some(v) = declared_value(py, info, ABSORBING) {
        let pat = apply_checked(&e, [ab.clone(), v.bind(py).clone()], 2)?;
        let r = make_rule(py, pat.bind(py).as_any(), v.bind(py), None, Some(&fname.add("_absorbing")?))?;
        out.append(new_rule(py, r)?)?;
    }
    if declared_value(py, info, IDEMPOTENT).is_some() {
        let pat = apply_checked(&e, [ab.clone(), ab.clone()], 2)?;
        let r = make_rule(py, pat.bind(py).as_any(), &ab, None, Some(&fname.add("_idempotent")?))?;
        out.append(new_rule(py, r)?)?;
    }
    Ok(out)
}
