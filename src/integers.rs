use std::sync::{Arc, Mutex, PoisonError};

use pyo3::prelude::*;
use pyo3::types::PyInt;

use crate::{literal, same_kind, Expr, Form, Kind, KindRef};

struct Integers {
    kind: KindRef,
    add: Py<Expr>,
    mul: Py<Expr>,
    max_bits: u64,
}

static INTEGERS: Mutex<Option<Arc<Integers>>> = Mutex::new(None);

#[pyfunction(name = "_set_integer_arithmetic")]
fn set_integer_arithmetic(kind: &Bound<'_, Kind>, add: Py<Expr>, mul: Py<Expr>, max_bits: u64) {
    let integers = Some(Arc::new(Integers { kind: kind.get().data, add, mul, max_bits }));
    let replaced = std::mem::replace(&mut *INTEGERS.lock().unwrap_or_else(PoisonError::into_inner), integers);
    drop(replaced);
}

fn bits(n: i128) -> u64 {
    if n == 0 {
        0
    } else {
        128 - u64::from((n.unsigned_abs() - 1).leading_zeros())
    }
}

fn integers_of<'py>(kind: KindRef, args: &[Bound<'py, PyAny>]) -> Option<Vec<i128>> {
    let mut values = Vec::with_capacity(args.len());
    for arg in args {
        let arg = arg.cast_exact::<Expr>().ok()?;
        let Form::Literal { value } = &arg.get().form else { return None };
        let value = value.bind(arg.py());
        if !same_kind(arg.get().kind, kind) || !value.is_exact_instance_of::<PyInt>() {
            return None;
        }
        values.push(i128::from(value.extract::<i64>().ok()?));
    }
    Some(values)
}

pub fn evaluated<'py>(head: &Bound<'py, PyAny>, args: &[Bound<'py, PyAny>]) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = head.py();
    let Some(integers) = INTEGERS.lock().unwrap_or_else(PoisonError::into_inner).clone() else { return Ok(None) };
    let (is_add, is_mul) = (head.is(integers.add.bind(py)), head.is(integers.mul.bind(py)));
    if !is_add && !is_mul {
        return Ok(None);
    }
    let Some(values) = integers_of(integers.kind, args) else { return Ok(None) };
    let result = if is_add {
        let largest = values.iter().map(|value| bits(*value)).max().unwrap_or(0);
        if bits(values.len() as i128) + largest > integers.max_bits {
            return Ok(None);
        }
        values.iter().try_fold(0i128, |sum, value| sum.checked_add(*value))
    } else {
        if values.iter().map(|value| bits(*value)).sum::<u64>() > integers.max_bits {
            return Ok(None);
        }
        values.iter().try_fold(1i128, |product, value| product.checked_mul(*value))
    };
    let Some(result) = result else { return Ok(None) };
    Ok(Some(literal(integers.kind, &result.into_pyobject(py)?.into_any())?.into_any()))
}

pub fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(set_integer_arithmetic, m)?)
}
