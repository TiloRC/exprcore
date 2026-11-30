//! Declared functions and constants, domains, Lambda, set_operator.

use std::collections::HashMap;
use std::sync::atomic::AtomicBool;
use std::sync::{Mutex, OnceLock, RwLock};

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyString, PyTuple};

use crate::expr::{apply_checked, new_constant, Expr, FuncInfo, Node, Param};
use crate::globals::g;
use crate::kinds::{expect_kind, function_kind, op_index, Kind, Operator, SymbolMarker};
use crate::util::repr_of;

enum ParsedParam {
    Kind(Py<Kind>),
    Marker(Py<Kind>, Py<SymbolMarker>),
    Symbol(Py<Expr>),
}

/// Declare a function; `domain` None means the function has no domain.
pub fn make_function(
    py: Python<'_>,
    name: &Bound<'_, PyString>,
    params: &Bound<'_, PyTuple>,
    returns: &Bound<'_, PyAny>,
    domain: Option<&Bound<'_, PyAny>>,
    domain_required: bool,
    is_lambda: bool,
) -> PyResult<Py<Expr>> {
    let fname = name.to_string();
    let mut parsed = Vec::with_capacity(params.len());
    for p in params.iter() {
        if let Ok(e) = p.cast::<Expr>() {
            if e.get().is_symbol() {
                parsed.push(ParsedParam::Symbol(e.clone().unbind()));
                continue;
            }
            return Err(PyTypeError::new_err(format!("expected a kind, got {}", repr_of(&p)?)));
        }
        if let Ok(k) = p.cast::<Kind>() {
            parsed.push(ParsedParam::Kind(k.clone().unbind()));
            continue;
        }
        if let Ok(m) = p.cast::<SymbolMarker>() {
            let k = m.get().kind.clone_ref(py);
            if k.get().is_run {
                return Err(PyTypeError::new_err(format!(
                    "{}: a run cannot be marked {}",
                    fname,
                    repr_of(&p)?
                )));
            }
            parsed.push(ParsedParam::Marker(k, m.clone().unbind()));
            continue;
        }
        return Err(PyTypeError::new_err(format!("expected a kind, got {}", repr_of(&p)?)));
    }
    let nsym = parsed.iter().filter(|p| matches!(p, ParsedParam::Symbol(_))).count();
    if nsym > 0 && nsym < parsed.len() {
        return Err(PyTypeError::new_err(format!(
            "either every parameter of {} is a symbol or none is, got {}",
            fname,
            repr_of(params.as_any())?
        )));
    }
    let mut names: Vec<String> = Vec::new();
    let mut pynames: Vec<Py<PyString>> = Vec::new();
    let mut symbols: Vec<Py<Expr>> = Vec::new();
    for p in &parsed {
        if let ParsedParam::Symbol(s) = p {
            let (n, pn) = match &s.get().node {
                Node::Symbol(n, pn) => (n.to_string(), pn.clone_ref(py)),
                _ => unreachable!(),
            };
            if names.contains(&n) {
                let msg = PyString::new(py, "{} has two parameters named {}").call_method1("format", (name, pn.bind(py)))?;
                return Err(PyValueError::new_err(msg.unbind()));
            }
            names.push(n);
            pynames.push(pn);
            symbols.push(s.clone_ref(py));
        }
    }
    let returns = match returns.cast::<Kind>() {
        Ok(k) => k.clone().unbind(),
        Err(_) => {
            return Err(PyValueError::new_err(format!(
                "returns must be a kind, got {}",
                repr_of(returns)?
            )))
        }
    };
    let mut kinds: Vec<Py<Kind>> = Vec::with_capacity(parsed.len());
    let mut fparams: Vec<Param> = Vec::with_capacity(parsed.len());
    let mut visible: Vec<Py<PyAny>> = Vec::with_capacity(parsed.len());
    for p in &parsed {
        match p {
            ParsedParam::Kind(k) => {
                kinds.push(k.clone_ref(py));
                fparams.push(Param { kind: k.clone_ref(py), symbol_only: false });
                visible.push(k.clone_ref(py).into_any());
            }
            ParsedParam::Marker(k, m) => {
                kinds.push(k.clone_ref(py));
                fparams.push(Param { kind: k.clone_ref(py), symbol_only: true });
                visible.push(m.clone_ref(py).into_any());
            }
            ParsedParam::Symbol(s) => {
                let k = s.get().kind.clone_ref(py);
                kinds.push(k.clone_ref(py));
                fparams.push(Param { kind: k.clone_ref(py), symbol_only: false });
                visible.push(k.into_any());
            }
        }
    }
    let kind = function_kind(py, kinds, returns)?;
    let domain_expr: Option<Py<Expr>> = match domain {
        None => None,
        Some(d) if d.is_none() && domain_required => {
            // The reference reads the module global at each call (it may be rebound or deleted).
            let module = py.import("exprcore.domains")?;
            let awaiting = match module.dict().get_item("names_awaiting_a_domain")? {
                Some(a) => a,
                None => {
                    return Err(pyo3::exceptions::PyNameError::new_err(
                        "name 'names_awaiting_a_domain' is not defined",
                    ))
                }
            };
            if awaiting.contains(name)? {
                None
            } else {
                return Err(PyTypeError::new_err(format!(
                    "the domain of {} must be a BoolKind expression, got None",
                    fname
                )));
            }
        }
        Some(d) => {
            let e = match d.cast::<Expr>() {
                Ok(e) if e.get().kind.is(&g().bool_kind) => e.clone().unbind(),
                _ => {
                    return Err(PyTypeError::new_err(format!(
                        "the domain of {} must be a BoolKind expression, got {}",
                        fname,
                        repr_of(d)?
                    )))
                }
            };
            let _hint = crate::util::DepthHint::new(e.get().depth as usize);
            check_domain_symbols(py, &fname, e.get(), &symbols)?;
            Some(e)
        }
    };
    let names_tuple = PyTuple::new(py, pynames.iter().map(|n| n.bind(py)))?.unbind();
    let params_tuple = PyTuple::new(py, visible.iter().map(|v| v.bind(py)))?.unbind();
    let info = FuncInfo {
        params: fparams,
        params_tuple,
        names,
        names_tuple,
        symbols,
        domain: domain_expr,
        is_lambda,
        props: RwLock::new(None),
        flat: AtomicBool::new(false),
        unordered: AtomicBool::new(false),
        plan: arc_swap::ArcSwapOption::const_empty(),
        props_obj: std::sync::OnceLock::new(),
    };
    new_constant(py, kind, name, Some(info))
}

fn check_domain_symbols(py: Python<'_>, fname: &str, e: &Expr, symbols: &[Py<Expr>]) -> PyResult<()> {
    crate::stack_guard!(check_domain_symbols(py, fname, e, symbols));
    match &e.node {
        Node::Symbol(n, _) => {
            for s in symbols {
                if crate::expr::expr_eq(py, s.get(), e)? {
                    return Ok(());
                }
            }
            Err(PyValueError::new_err(format!(
                "the domain of {} mentions {}, which is not one of its parameters",
                fname, n
            )))
        }
        Node::App(h, args) => {
            check_domain_symbols(py, fname, h.get(), symbols)?;
            for a in args.iter() {
                check_domain_symbols(py, fname, a.get(), symbols)?;
            }
            Ok(())
        }
        _ => Ok(()),
    }
}

#[pyfunction]
#[pyo3(signature = (name, *params, **keywords))]
pub fn declare_function(
    py: Python<'_>,
    name: &Bound<'_, PyAny>,
    params: &Bound<'_, PyTuple>,
    keywords: Option<&Bound<'_, pyo3::types::PyDict>>,
) -> PyResult<Py<Expr>> {
    // Keyword-only returns and domain, with Python's own messages.
    let mut returns = None;
    let mut domain = None;
    if let Some(kw) = keywords {
        for (k, v) in kw.iter() {
            let k: String = k.extract()?;
            match k.as_str() {
                "returns" => returns = Some(v),
                "domain" => domain = Some(v),
                _ => {
                    return Err(PyTypeError::new_err(format!(
                        "declare_function() got an unexpected keyword argument '{}'",
                        k
                    )))
                }
            }
        }
    }
    let missing: Vec<&str> = [("returns", returns.is_none()), ("domain", domain.is_none())]
        .iter()
        .filter(|(_, m)| *m)
        .map(|(n, _)| *n)
        .collect();
    match missing.len() {
        1 => {
            return Err(PyTypeError::new_err(format!(
                "declare_function() missing 1 required keyword-only argument: '{}'",
                missing[0]
            )))
        }
        2 => {
            return Err(PyTypeError::new_err(
                "declare_function() missing 2 required keyword-only arguments: 'returns' and 'domain'",
            ))
        }
        _ => {}
    }
    let (returns, domain) = (returns.unwrap(), domain.unwrap());
    let (returns, domain) = (&returns, &domain);
    let name = name.cast::<PyString>()?;
    make_function(py, name, params, returns, Some(domain), true, false)
}

#[pyfunction]
pub fn declare_constant(
    py: Python<'_>,
    name: &Bound<'_, PyAny>,
    kind: &Bound<'_, PyAny>,
) -> PyResult<Py<Expr>> {
    let name = name.cast::<PyString>()?;
    let kind = expect_kind(kind)?;
    let func = match &kind.get().inputs {
        Some(inputs) => {
            let params: Vec<Param> =
                inputs.iter().map(|k| Param { kind: k.clone_ref(py), symbol_only: false }).collect();
            let params_tuple = PyTuple::new(py, inputs.iter().map(|k| k.bind(py)))?.unbind();
            Some(FuncInfo {
                params,
                params_tuple,
                names: vec![],
                names_tuple: PyTuple::empty(py).unbind(),
                symbols: vec![],
                domain: None,
                is_lambda: false,
                props: RwLock::new(None),
                flat: AtomicBool::new(false),
                unordered: AtomicBool::new(false),
                plan: arc_swap::ArcSwapOption::const_empty(),
        props_obj: std::sync::OnceLock::new(),
            })
        }
        None => None,
    };
    new_constant(py, kind, name, func)
}

/// Every expression of a function kind other than a declared function's has default properties
/// and no domain; a declared function is a constant with function information.
pub fn declared_function<'a>(e: &'a Expr) -> Option<&'a FuncInfo> {
    e.func()
}

#[pyfunction]
pub fn domain(py: Python<'_>, f: &Bound<'_, PyAny>) -> PyResult<Option<Py<Expr>>> {
    if let Ok(e) = f.cast::<Expr>() {
        if let Some(info) = e.get().func() {
            return Ok(info.domain.as_ref().map(|d| d.clone_ref(py)));
        }
    }
    Err(PyTypeError::new_err(format!(
        "domain expects a declared function, got {}",
        repr_of(f)?
    )))
}

/// Substitute the arguments for the parameter symbols of the domain, all at once.
pub fn substitute(py: Python<'_>, e: &Py<Expr>, map: &[(&Expr, &Py<Expr>)]) -> PyResult<Py<Expr>> {
    crate::stack_guard!(substitute(py, e, map));
    let ee = e.get();
    match &ee.node {
        Node::Symbol(..) => {
            for (s, v) in map {
                if crate::expr::expr_eq(py, s, ee)? {
                    return Ok((*v).clone_ref(py));
                }
            }
            Ok(e.clone_ref(py))
        }
        Node::App(h, args) => {
            let nh = substitute(py, h, map)?;
            let mut changed = !nh.is(h);
            let mut nargs = Vec::with_capacity(args.len());
            for a in args.iter() {
                let na = substitute(py, a, map)?;
                changed |= !na.is(a);
                nargs.push(na);
            }
            if !changed {
                return Ok(e.clone_ref(py));
            }
            crate::expr::app_kinds_checked(py, nh, nargs)
        }
        _ => Ok(e.clone_ref(py)),
    }
}

pub enum DomainOf {
    True,
    NoDomain,
    Expr(Py<Expr>),
}

/// The domain of an application of a declared function, with the arguments substituted.
pub fn domain_of_app(py: Python<'_>, e: &Expr) -> PyResult<Option<DomainOf>> {
    let (h, args) = match &e.node {
        Node::App(h, a) => (h, a),
        _ => return Ok(None),
    };
    let info = match h.get().func() {
        Some(f) => f,
        None => return Ok(None),
    };
    let d = match &info.domain {
        None => return Ok(Some(DomainOf::NoDomain)),
        Some(d) => d,
    };
    if d.is(&g().true_) {
        return Ok(Some(DomainOf::True));
    }
    let map: Vec<(&Expr, &Py<Expr>)> = info.symbols.iter().map(|s| s.get()).zip(args.iter()).collect();
    Ok(Some(DomainOf::Expr(substitute(py, d, &map)?)))
}

#[pyfunction]
pub fn domain_of(py: Python<'_>, e: &Bound<'_, PyAny>) -> PyResult<Option<Py<Expr>>> {
    if let Ok(x) = e.cast::<Expr>() {
        if let Some(d) = domain_of_app(py, x.get())? {
            return Ok(match d {
                DomainOf::True => Some(g().true_.clone_ref(py)),
                DomainOf::NoDomain => None,
                DomainOf::Expr(d) => Some(d),
            });
        }
    }
    Err(PyTypeError::new_err(format!(
        "domain_of expects an application of a declared function, got {}",
        repr_of(e)?
    )))
}

type LambdaKey = (Vec<u64>, u64);
fn lambda_heads() -> &'static Mutex<HashMap<LambdaKey, Py<Expr>>> {
    static M: OnceLock<Mutex<HashMap<LambdaKey, Py<Expr>>>> = OnceLock::new();
    M.get_or_init(|| Mutex::new(HashMap::new()))
}

fn lambda_head(py: Python<'_>, var_kinds: &[Py<Kind>], body: &Py<Kind>) -> PyResult<Py<Expr>> {
    let key: LambdaKey = (var_kinds.iter().map(|k| k.get().serial).collect(), body.get().serial);
    if let Some(h) = lambda_heads().lock().unwrap().get(&key) {
        return Ok(h.clone_ref(py));
    }
    let mut params: Vec<Py<PyAny>> = Vec::new();
    for k in var_kinds {
        params.push(Py::new(py, SymbolMarker { kind: k.clone_ref(py) })?.into_any());
    }
    params.push(body.clone_ref(py).into_any());
    let returns = function_kind(py, var_kinds.iter().map(|k| k.clone_ref(py)).collect(), body.clone_ref(py))?;
    let ptuple = PyTuple::new(py, params.iter().map(|p| p.bind(py)))?;
    let true_ = g().true_.bind(py).clone();
    let head = make_function(
        py,
        &PyString::new(py, "Lambda"),
        &ptuple,
        returns.bind(py).as_any(),
        Some(true_.as_any()),
        true,
        true,
    )?;
    let mut m = lambda_heads().lock().unwrap();
    let entry = m.entry(key).or_insert(head);
    Ok(entry.clone_ref(py))
}

#[pyfunction(name = "Lambda")]
pub fn lambda_py(
    py: Python<'_>,
    variables: &Bound<'_, PyAny>,
    body: &Bound<'_, PyAny>,
) -> PyResult<Py<Expr>> {
    let vars: Vec<Bound<'_, PyAny>> = if variables.cast::<Expr>().is_ok() {
        vec![variables.clone()]
    } else if let Ok(t) = variables.cast::<PyTuple>() {
        if t.is_empty() {
            return Err(PyTypeError::new_err(format!(
                "Lambda takes at least one variable, got {}",
                repr_of(variables)?
            )));
        }
        let items: Vec<Bound<'_, PyAny>> = t.iter().collect();
        if let Some(bad) = items.iter().find(|v| v.cast::<Expr>().is_err()) {
            return Err(PyTypeError::new_err(format!(
                "Lambda variables must be symbols, got {}",
                repr_of(bad)?
            )));
        }
        items
    } else {
        return Err(PyTypeError::new_err(format!(
            "Lambda variables must be symbols, got {}",
            repr_of(variables)?
        )));
    };
    let body = match body.cast::<Expr>() {
        Ok(b) => b.clone(),
        Err(_) => {
            return Err(PyTypeError::new_err(format!(
                "the body of a Lambda must be an expression, got {}",
                repr_of(body)?
            )))
        }
    };
    {
        let mut seen: Vec<String> = Vec::new();
        for v in &vars {
            if let Node::Symbol(n, _) = &v.cast::<Expr>().unwrap().get().node {
                if seen.iter().any(|s| s == &**n) {
                    return Err(PyValueError::new_err(format!(
                        "Lambda variables must have different names, got {} more than once",
                        n
                    )));
                }
                seen.push(n.to_string());
            }
        }
    }
    let var_kinds: Vec<Py<Kind>> =
        vars.iter().map(|v| v.cast::<Expr>().unwrap().get().kind.clone_ref(py)).collect();
    let head = lambda_head(py, &var_kinds, &body.get().kind)?;
    let mut all = vars.clone();
    all.push(body.as_any().clone());
    let n = all.len();
    let e = apply_checked(head.bind(py), all, n)?;
    let mut seen: Vec<&str> = Vec::new();
    for v in &vars {
        let v = v.cast::<Expr>().unwrap();
        if let Node::Symbol(n, _) = &v.get().node {
            let n: &str = n;
            // SAFETY of lifetimes: the names live as long as `vars`.
            let n: &str = unsafe { &*(n as *const str) };
            if seen.contains(&n) {
                return Err(PyValueError::new_err(format!(
                    "Lambda variables must have different names, got {} more than once",
                    n
                )));
            }
            seen.push(n);
        }
    }
    Ok(e)
}

#[pyfunction]
pub fn is_lambda(e: &Bound<'_, PyAny>) -> bool {
    match e.cast::<Expr>() {
        Ok(x) => x.get().is_lambda(),
        Err(_) => false,
    }
}

#[pyfunction]
pub fn set_operator(
    kind: &Bound<'_, PyAny>,
    op: &Bound<'_, PyAny>,
    function: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let py = kind.py();
    let kind = expect_kind(kind)?;
    let op = op.cast::<PyString>()?.to_string();
    let idx = match op_index(&op) {
        Some(i) => i,
        None => return Err(PyValueError::new_err(format!("unknown operator \"{}\"", op))),
    };
    let oper = if let Ok(e) = function.cast::<Expr>() {
        if !e.get().kind.get().is_function() {
            return Err(PyTypeError::new_err(format!(
                "set_operator expects an expression of a function kind, got {}",
                repr_of(function)?
            )));
        }
        Operator::Head(e.clone().unbind())
    } else if function.is_callable() {
        Operator::Callable(function.clone().unbind())
    } else {
        return Err(PyTypeError::new_err(format!(
            "set_operator expects a callable, got {}",
            repr_of(function)?
        )));
    };
    let k = kind.get();
    if k.ops[idx].set(oper).is_err() {
        return Err(PyValueError::new_err(format!(
            "the {} operator is already set for {}",
            op, k.name
        )));
    }
    let _ = py;
    Ok(())
}
