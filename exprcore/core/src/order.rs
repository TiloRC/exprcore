use std::cmp;

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyString;

use crate::expr::{Expr, Form};
use crate::kinds::{same_kind, KindRef};
use crate::literals::declaration_for;
use crate::support::{describe, is_same_value};

pub(crate) fn different_kinds_are_not_ordered(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyErr {
    PyTypeError::new_err(format!(
        "{} of kind {} and {} of kind {} have different kinds and are not ordered",
        describe(a),
        a.get().kind.name,
        describe(b),
        b.get().kind.name
    ))
}

pub(crate) fn compare_names(a: &Bound<'_, PyString>, b: &Bound<'_, PyString>) -> PyResult<cmp::Ordering> {
    Ok(a.to_cow()?.cmp(&b.to_cow()?))
}

pub(crate) fn literal_order_key<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<(Bound<'py, PyAny>, bool)> {
    let declaration = declaration_for(kind, value);
    match declaration.as_ref().and_then(|d| d.get().literal_sort_key.as_ref()) {
        Some(key) => Ok((key.bind(value.py()).call1((value,))?, true)),
        None => Ok((value.clone(), false)),
    }
}

pub(crate) fn compare_literals(
    kind: KindRef,
    x: &Bound<'_, PyAny>,
    y: &Bound<'_, PyAny>,
) -> PyResult<cmp::Ordering> {
    let py = x.py();
    if is_same_value(x, y)? {
        return Ok(cmp::Ordering::Equal);
    }
    let (x_key, x_has_key) = literal_order_key(kind, x)?;
    let (y_key, y_has_key) = literal_order_key(kind, y)?;
    let not_ordered = |cause: Option<PyErr>| {
        let (name, literals) = (&kind.name, format!("its literals {} and {}", describe(x), describe(y)));
        let error = PyValueError::new_err(if x_has_key || y_has_key {
            format!("{name}: literal_sort_key does not order {literals}")
        } else {
            format!("{name}: {literals} are not ordered by <, so declare literal_sort_key")
        });
        error.set_cause(py, cause);
        error
    };
    match (x_key.lt(&y_key), y_key.lt(&x_key)) {
        (Ok(true), Ok(false)) => Ok(cmp::Ordering::Less),
        (Ok(false), Ok(true)) => Ok(cmp::Ordering::Greater),
        (Ok(_), Ok(_)) => Err(not_ordered(None)),
        (Err(error), _) | (_, Err(error)) => Err(not_ordered(Some(error))),
    }
}

pub(crate) fn form_rank(form: &Form) -> u8 {
    match form {
        Form::Literal { .. } => 0,
        Form::Declared { .. } => 1,
        Form::Symbol { .. } => 2,
        Form::Apply { .. } => 3,
    }
}

pub(crate) fn compare_without_checking_depth<'py>(
    a: &Bound<'py, Expr>,
    b: &Bound<'py, Expr>,
) -> PyResult<cmp::Ordering> {
    let py = a.py();
    if a.is(b) {
        return Ok(cmp::Ordering::Equal);
    }
    if a.get().is_ground != b.get().is_ground {
        return Ok(b.get().is_ground.cmp(&a.get().is_ground));
    }
    Ok(match (&a.get().form, &b.get().form) {
        (Form::Literal { value: x }, Form::Literal { value: y }) => {
            compare_literals(a.get().kind, x.bind(py), y.bind(py))?
        }
        (
            Form::Declared { name: x, declared_before: m, .. },
            Form::Declared { name: y, declared_before: n, .. },
        ) => compare_names(x.bind(py), y.bind(py))?.then(m.cmp(n)),
        (Form::Symbol { name: x }, Form::Symbol { name: y }) => {
            let by_name = compare_names(x.bind(py), y.bind(py))?;
            if by_name.is_eq() && !same_kind(a.get().kind, b.get().kind) {
                return Err(different_kinds_are_not_ordered(a, b));
            }
            by_name
        }
        (Form::Apply { head: h1, args: a1 }, Form::Apply { head: h2, args: a2 }) => {
            let (a1, a2) = (a1.bind(py), a2.bind(py));
            let mut ordering = compare_expressions(h1.bind(py), h2.bind(py))?;
            for (x, y) in a1.iter().zip(a2.iter()) {
                if ordering.is_eq() {
                    ordering = compare_expressions(&x.cast_into()?, &y.cast_into()?)?;
                }
            }
            ordering.then(a1.len().cmp(&a2.len()))
        }
        (x, y) => form_rank(x).cmp(&form_rank(y)),
    })
}

pub(crate) fn compare_expressions<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<cmp::Ordering> {
    if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while comparing expressions".as_ptr()) } != 0 {
        return Err(PyErr::fetch(a.py()));
    }
    let ordering = compare_without_checking_depth(a, b);
    unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
    ordering
}

#[pyfunction(name = "_compare_expressions")]
pub(crate) fn compare_expressions_py(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyResult<i8> {
    if !same_kind(a.get().kind, b.get().kind) {
        return Err(different_kinds_are_not_ordered(a, b));
    }
    Ok(compare_expressions(a, b)? as i8)
}
