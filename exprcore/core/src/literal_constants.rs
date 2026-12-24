use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;

use crate::expr::{new_expr, Expr, Form};
use crate::kinds::{expect_kind, same_kind, KindRef};
use crate::literals::{ambiguous_literal_type, value_read, Literal};
use crate::support::describe;

pub(crate) fn literal_constant_of<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, Expr>> {
    new_expr(value.py(), kind, Form::Literal { value: value.clone().unbind() })
}

#[pyfunction]
#[pyo3(signature = (value, kind=None))]
pub(crate) fn literal_constant<'py>(value: &Bound<'py, PyAny>, kind: Option<&Bound<'py, PyAny>>) -> PyResult<Bound<'py, Expr>> {
    let py = value.py();
    let kind = kind.map(expect_kind).transpose()?;
    match (value.cast_exact::<Literal>(), kind) {
        (Ok(literal), Some(kind)) if !same_kind(literal.get().kind, kind) => Err(PyTypeError::new_err(format!(
            "literal_constant expects a literal of {}, got {}",
            kind.name,
            describe(value)
        ))),
        (Ok(literal), _) => literal_constant_of(literal.get().kind, literal.get().value.bind(py)),
        (Err(_), Some(kind)) => literal_constant_of(kind, &value_read(kind, value)?),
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
