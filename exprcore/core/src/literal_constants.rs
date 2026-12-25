use pyo3::exceptions::{PyAttributeError, PyTypeError};
use pyo3::prelude::*;

use crate::expr::{new_literal_constant, Expr, View};
use crate::kinds::{expect_kind, same_kind, KindRef};
use crate::literals::{ambiguous_literal_type, value_if_read, value_read, Literal};
use crate::support::describe;

pub(crate) fn literal_constant_if_read<'py>(
    kind: KindRef,
    value: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, Expr>>> {
    value_if_read(kind, value)?.map(|value| new_literal_constant(kind, &value)).transpose()
}

#[pyfunction]
#[pyo3(signature = (value, kind=None))]
fn literal_constant<'py>(value: &Bound<'py, PyAny>, kind: Option<&Bound<'py, PyAny>>) -> PyResult<Bound<'py, Expr>> {
    let py = value.py();
    let kind = kind.map(expect_kind).transpose()?;
    match (value.cast_exact::<Literal>(), kind) {
        (Ok(literal), Some(kind)) if !same_kind(literal.get().kind_data(), kind) => {
            Err(PyTypeError::new_err(format!(
                "literal_constant expects a literal of {}, got {}",
                kind.name(),
                describe(value)
            )))
        }
        (Ok(literal), _) => new_literal_constant(literal.get().kind_data(), literal.get().bound_value(py)),
        (Err(_), Some(kind)) => new_literal_constant(kind, &value_read(kind, value)?),
        (Err(_), None) if ambiguous_literal_type(value) => Err(PyTypeError::new_err(format!(
            "literal_constant: ambiguous kind for {}. Use literal_constant(value, kind)",
            describe(value)
        ))),
        (Err(_), None) => Err(PyTypeError::new_err(format!(
            "literal_constant expects a literal, or a value and a kind, got {}",
            describe(value)
        ))),
    }
}

#[pymethods]
impl Expr {
    #[getter]
    fn head(&self, py: Python<'_>) -> PyResult<Option<Py<PyAny>>> {
        Ok(match self.view(py) {
            View::Apply { head, .. } => Some(head.clone().into_any().unbind()),
            View::Literal { value } => {
                Some(Py::new(py, Literal::new(self.kind_data(), value.clone().unbind()))?.into_any())
            }
            _ => None,
        })
    }

    #[getter]
    fn literal(&self, py: Python<'_>) -> PyResult<Literal> {
        match self.view(py) {
            View::Literal { value } => Ok(Literal::new(self.kind_data(), value.clone().unbind())),
            _ => Err(PyAttributeError::new_err("only a literal constant has a literal")),
        }
    }
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(literal_constant, m)?)
}
