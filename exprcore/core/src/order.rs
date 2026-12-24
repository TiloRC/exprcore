use std::cmp;

use pyo3::exceptions::{PyException, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyString;

use crate::expr::{Expr, View};
use crate::kinds::{same_kind, KindRef};
use crate::literals::sort_key_for;
use crate::support::{describe, is_same_value, ComparedPairs};

fn different_kinds_are_not_ordered(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyErr {
    PyTypeError::new_err(format!(
        "{} of kind {} and {} of kind {} have different kinds and are not ordered",
        describe(a),
        a.get().kind_data().name(),
        describe(b),
        b.get().kind_data().name()
    ))
}

fn compare_names(a: &Bound<'_, PyString>, b: &Bound<'_, PyString>) -> PyResult<cmp::Ordering> {
    Ok(a.to_cow()?.cmp(&b.to_cow()?))
}

fn literal_order_key<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<(Bound<'py, PyAny>, bool)> {
    match sort_key_for(kind, value) {
        Some(key) => Ok((key.bind(value.py()).call1((value,))?, true)),
        None => Ok((value.clone(), false)),
    }
}

fn compare_literals(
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
        let (name, literals) = (kind.name(), format!("its literals {} and {}", describe(x), describe(y)));
        let error = PyValueError::new_err(if x_has_key || y_has_key {
            format!("{name}: literal_sort_key does not order {literals}")
        } else {
            format!("{name}: {literals} are not ordered by <, so declare literal_sort_key")
        });
        error.set_cause(py, cause);
        error
    };
    let less = |x: &Bound<'_, PyAny>, y: &Bound<'_, PyAny>| {
        x.lt(y).map_err(|error| if error.is_instance_of::<PyException>(py) { not_ordered(Some(error)) } else { error })
    };
    match (less(&x_key, &y_key)?, less(&y_key, &x_key)?) {
        (true, false) => Ok(cmp::Ordering::Less),
        (false, true) => Ok(cmp::Ordering::Greater),
        _ => Err(not_ordered(None)),
    }
}

fn form_rank(view: &View<'_, '_>) -> u8 {
    match view {
        View::Literal { .. } => 0,
        View::Declared { .. } => 1,
        View::Symbol { .. } => 2,
        View::Apply { .. } => 3,
    }
}

enum Step<'a, 'py> {
    Compare(Borrowed<'a, 'py, Expr>, Borrowed<'a, 'py, Expr>),
    IfEqualSoFar(cmp::Ordering),
}

fn compare_expressions<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<cmp::Ordering> {
    let py = a.py();
    let mut pairs = ComparedPairs::default();
    let mut pending = vec![Step::Compare(a.as_borrowed(), b.as_borrowed())];
    while let Some(step) = pending.pop() {
        let ordering = match step {
            Step::IfEqualSoFar(ordering) => ordering,
            Step::Compare(a, b) if a.is(&*b) => cmp::Ordering::Equal,
            Step::Compare(a, b) if a.get().is_ground() != b.get().is_ground() => {
                b.get().is_ground().cmp(&a.get().is_ground())
            }
            Step::Compare(a, b) => match (a.get().view(py), b.get().view(py)) {
                (View::Literal { value: x }, View::Literal { value: y }) => {
                    compare_literals(a.get().kind_data(), x, y)?
                }
                (
                    View::Declared { name: x, declared_before: m, .. },
                    View::Declared { name: y, declared_before: n, .. },
                ) => compare_names(x, y)?.then(m.cmp(&n)),
                (View::Symbol { name: x }, View::Symbol { name: y }) => {
                    let by_name = compare_names(x, y)?;
                    if by_name.is_eq() && !same_kind(a.get().kind_data(), b.get().kind_data()) {
                        return Err(different_kinds_are_not_ordered(&a, &b));
                    }
                    by_name
                }
                (View::Apply { head: h1, args: a1 }, View::Apply { head: h2, args: a2 }) => {
                    if !pairs.is_repeated(&a, &b) {
                        pending.push(Step::IfEqualSoFar(a1.len().cmp(&a2.len())));
                        for (x, y) in a1.iter_borrowed().zip(a2.iter_borrowed()).rev() {
                            pending.push(Step::Compare(x.cast()?, y.cast()?));
                        }
                        pending.push(Step::Compare(h1.as_borrowed(), h2.as_borrowed()));
                    }
                    cmp::Ordering::Equal
                }
                (x, y) => form_rank(&x).cmp(&form_rank(&y)),
            },
        };
        if ordering.is_ne() {
            return Ok(ordering);
        }
    }
    Ok(cmp::Ordering::Equal)
}

#[pyfunction(name = "_compare_expressions")]
fn compare_expressions_py(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyResult<i8> {
    if !same_kind(a.get().kind_data(), b.get().kind_data()) {
        return Err(different_kinds_are_not_ordered(a, b));
    }
    Ok(compare_expressions(a, b)? as i8)
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(compare_expressions_py, m)?)
}
