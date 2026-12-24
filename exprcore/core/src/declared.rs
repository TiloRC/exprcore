use std::sync::atomic::{AtomicUsize, Ordering};

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PySet, PyString, PyTuple};

use crate::expr::{new_declared, Expr, View};
use crate::kinds::{expect_kind, function_kind, kind_object, run_element, Kind, KindRef};
use crate::support::describe;

#[pyclass(frozen, module = "exprcore", name = "Symbol")]
pub(crate) struct SymbolMarker {
    kind: KindRef,
}

impl SymbolMarker {
    pub(crate) fn new_for(kind: KindRef) -> Self {
        SymbolMarker { kind }
    }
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

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<SymbolMarker>()?;
    m.add_function(wrap_pyfunction!(declare_function, m)?)?;
    m.add_function(wrap_pyfunction!(declare_constant, m)?)?;
    m.add_function(wrap_pyfunction!(_is_function_declaration, m)?)
}
