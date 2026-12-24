use std::sync::atomic::{AtomicUsize, Ordering};

use pyo3::exceptions::{PyAttributeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PySet, PyString, PyTuple};

use crate::expr::{new_declared, Expr, View};
use crate::kinds::{expect_kind, function_kind, kind_object, run_element, Kind, KindRef};
use crate::support::describe;

#[pyclass(frozen, module = "exprcore", name = "Symbol")]
struct SymbolMarker {
    kind: KindRef,
}

#[pymethods]
impl SymbolMarker {
    #[new]
    fn new(kind: &Bound<'_, PyAny>) -> PyResult<Self> {
        Ok(SymbolMarker { kind: expect_kind(kind)? })
    }

    #[getter]
    fn kind(&self, py: Python<'_>) -> PyResult<Py<Kind>> {
        kind_object(py, self.kind)
    }

    fn __repr__(&self) -> String {
        format!("Symbol({})", self.kind.name())
    }
}

static DECLARED_COUNT: AtomicUsize = AtomicUsize::new(0);

#[pyfunction]
#[pyo3(signature = (name, *parameters, returns, names=None))]
fn declare_function<'py>(
    py: Python<'py>,
    name: Py<PyString>,
    parameters: &Bound<'py, PyTuple>,
    returns: &Bound<'py, PyAny>,
    names: Option<Py<PyTuple>>,
) -> PyResult<Bound<'py, Expr>> {
    let returns = match returns.cast_exact::<Kind>() {
        Ok(kind) => kind.get().data(),
        Err(_) => {
            return Err(PyValueError::new_err(format!(
                "returns must be a kind, got {}",
                describe(returns)
            )));
        }
    };
    let mut kinds = Vec::with_capacity(parameters.len());
    let mut symbols = Vec::with_capacity(parameters.len());
    let mut parameter_names = Vec::new();
    for param in parameters.iter() {
        if let Ok(expr) = param.cast_exact::<Expr>() {
            if let View::Symbol { name } = expr.get().view(py) {
                parameter_names.push(name.clone());
                kinds.push(expr.get().kind_data());
                symbols.push(false);
                continue;
            }
        }
        match param.cast_exact::<SymbolMarker>() {
            Ok(marker) => {
                let kind = marker.get().kind;
                if run_element(py, kind).is_some() {
                    return Err(PyTypeError::new_err(format!(
                        "{}: a run cannot be marked {}",
                        name.bind(py),
                        describe(marker.as_any())
                    )));
                }
                kinds.push(kind);
                symbols.push(true);
            }
            Err(_) => {
                kinds.push(expect_kind(&param)?);
                symbols.push(false);
            }
        }
    }
    let symbols = symbols.contains(&true).then(|| symbols.into_boxed_slice());
    let names = if parameter_names.is_empty() {
        names
    } else {
        if parameter_names.len() != parameters.len() {
            return Err(PyTypeError::new_err(format!(
                "either every parameter of {} is a symbol or none is, got {}",
                name.bind(py),
                describe(parameters.as_any())
            )));
        }
        if names.is_some() {
            return Err(PyTypeError::new_err("names cannot be given with symbol parameters"));
        }
        Some(PyTuple::new(py, parameter_names)?.unbind())
    };
    let names = match names {
        Some(names) if names.bind(py).len() > kinds.len() => {
            return Err(PyValueError::new_err(format!(
                "{}: more names than declared arguments",
                name.bind(py)
            )));
        }
        Some(names) if names.bind(py).is_empty() => None,
        Some(names) => {
            let seen = PySet::empty(py)?;
            for parameter in names.bind(py).iter() {
                let parameter = parameter.cast::<PyString>()?;
                if seen.contains(parameter)? {
                    return Err(PyValueError::new_err(format!(
                        "{} has two parameters named {parameter}",
                        name.bind(py)
                    )));
                }
                seen.add(parameter)?;
            }
            Some(names)
        }
        None => None,
    };
    let kind = function_kind(py, &kinds, returns)?;
    let declared_before = DECLARED_COUNT.fetch_add(1, Ordering::Relaxed);
    new_declared(py, kind, name, declared_before, names, symbols)
}

#[pyfunction]
fn declare_constant<'py>(
    py: Python<'py>,
    name: Py<PyString>,
    kind: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, Expr>> {
    let kind = expect_kind(kind)?;
    let declared_before = DECLARED_COUNT.fetch_add(1, Ordering::Relaxed);
    new_declared(py, kind, name, declared_before, None, None)
}

#[pyfunction]
fn _is_function_declaration(e: &Expr) -> bool {
    e.is_declared_constant() && e.kind_data().signature().is_some()
}

fn argument_named<'py>(e: &Bound<'py, Expr>, name: &Bound<'py, PyString>) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = e.py();
    let View::Apply { head, args } = e.get().view(py) else {
        return Ok(None);
    };
    let head = head.get();
    let (View::Declared { names: Some(names), .. }, Some(sig)) = (head.view(py), head.kind_data().signature()) else {
        return Ok(None);
    };
    for (index, declared) in names.iter().enumerate() {
        if declared.eq(name)? {
            return Ok(Some(if sig.has_run() && index == sig.fixed() {
                args.get_slice(index, args.len()).into_any()
            } else {
                args.get_item(index)?
            }));
        }
    }
    Ok(None)
}

#[pyclass(frozen, module = "exprcore")]
struct FunctionAttribute {
    name: Py<PyString>,
    getter: Py<PyAny>,
    declared_only: bool,
}

impl FunctionAttribute {
    fn applies_to(&self, e: &Expr) -> bool {
        if self.declared_only {
            _is_function_declaration(e)
        } else {
            e.kind_data().signature().is_some()
        }
    }
}

#[pymethods]
impl FunctionAttribute {
    fn __get__<'py>(
        slf: &Bound<'py, Self>,
        e: Option<&Bound<'py, Expr>>,
        _owner: Option<&Bound<'py, PyAny>>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = slf.py();
        let Some(e) = e else {
            return Ok(slf.clone().into_any());
        };
        let this = slf.get();
        if let Some(argument) = argument_named(e, this.name.bind(py))? {
            return Ok(argument);
        }
        if this.applies_to(e.get()) {
            return this.getter.bind(py).call1((e,));
        }
        Err(PyAttributeError::new_err(this.name.clone_ref(py)))
    }
}

#[pyfunction]
#[pyo3(signature = (name, getter, *, declared_only))]
fn _set_function_attribute(py: Python<'_>, name: Py<PyString>, getter: Py<PyAny>, declared_only: bool) -> PyResult<()> {
    let expr = py.get_type::<Expr>();
    if expr.dir()?.contains(&name)? {
        return Err(PyValueError::new_err(format!(
            "expressions already have an attribute {}",
            name.bind(py).repr()?
        )));
    }
    if !getter.bind(py).is_callable() {
        return Err(PyTypeError::new_err(format!(
            "the getter of {} must be callable, got {}",
            name.bind(py).repr()?,
            describe(getter.bind(py))
        )));
    }
    let attribute = FunctionAttribute { name: name.clone_ref(py), getter, declared_only };
    expr.setattr(name, Py::new(py, attribute)?)
}

#[pymethods]
impl Expr {
    #[getter]
    fn names<'py>(&self, py: Python<'py>) -> Bound<'py, PyTuple> {
        match self.view(py) {
            View::Declared { names: Some(names), .. } => names.clone(),
            _ => PyTuple::empty(py),
        }
    }

    #[getter]
    fn params<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyTuple>>> {
        let (View::Declared { symbols, .. }, Some(sig)) = (self.view(py), self.kind_data().signature()) else {
            return Ok(None);
        };
        let mut params = Vec::with_capacity(sig.inputs().len());
        for (position, &kind) in sig.inputs().iter().enumerate() {
            let only_symbol = symbols.is_some_and(|symbols| symbols[position]);
            params.push(if only_symbol {
                Bound::new(py, SymbolMarker { kind })?.into_any()
            } else {
                kind_object(py, kind)?.into_bound(py).into_any()
            });
        }
        PyTuple::new(py, params).map(Some)
    }

    fn __getattr__<'py>(slf: &Bound<'py, Self>, name: &Bound<'py, PyString>) -> PyResult<Bound<'py, PyAny>> {
        argument_named(slf, name)?.ok_or_else(|| {
            PyAttributeError::new_err(format!("'Expr' object has no attribute '{name}'"))
        })
    }

    fn __dir__<'py>(slf: &Bound<'py, Self>) -> PyResult<Vec<Bound<'py, PyAny>>> {
        let py = slf.py();
        let mut shown = Vec::new();
        for name in py.get_type::<PyAny>().getattr("__dir__")?.call1((slf,))?.try_iter()? {
            let name = name?;
            let attribute = slf.get_type().getattr(name.cast::<PyString>()?).ok();
            let is_shown = match attribute.as_ref().and_then(|found| found.cast_exact::<FunctionAttribute>().ok()) {
                Some(attribute) => {
                    attribute.get().applies_to(slf.get()) || argument_named(slf, name.cast()?)?.is_some()
                }
                None => true,
            };
            if is_shown {
                shown.push(name);
            }
        }
        Ok(shown)
    }
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<SymbolMarker>()?;
    m.add_function(wrap_pyfunction!(declare_function, m)?)?;
    m.add_function(wrap_pyfunction!(declare_constant, m)?)?;
    m.add_function(wrap_pyfunction!(_set_function_attribute, m)?)?;
    m.add_function(wrap_pyfunction!(_is_function_declaration, m)?)
}
