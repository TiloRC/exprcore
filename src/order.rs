//! The order of expressions: literal < constant < ground application < symbol < other application.

use std::cmp::Ordering;

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;

use crate::expr::{expr_repr, same, Expr, Node};
use crate::util::repr_of;

fn category(e: &Expr) -> u8 {
    match &e.node {
        Node::Literal(_) => 0,
        Node::Constant(_) => 1,
        Node::Symbol(..) => 3,
        Node::App(..) => {
            if e.ground {
                2
            } else {
                4
            }
        }
    }
}

pub fn kind_error(py: Python<'_>, a: &Expr, b: &Expr) -> PyResult<PyErr> {
    Ok(PyTypeError::new_err(format!(
        "{} of kind {} and {} of kind {} have different kinds and are not ordered",
        expr_repr(py, a)?,
        a.kind.get().name,
        expr_repr(py, b)?,
        b.kind.get().name
    )))
}

pub fn compare_top(py: Python<'_>, a: &Expr, b: &Expr) -> PyResult<Ordering> {
    if !a.kind.is(&b.kind) {
        return Err(kind_error(py, a, b)?);
    }
    compare(py, a, b)
}

fn lt(a: &Bound<'_, PyAny>, b: &Bound<'_, PyAny>) -> Result<bool, PyErr> {
    a.rich_compare(b, pyo3::basic::CompareOp::Lt)?.is_truthy()
}

fn compare_literals(py: Python<'_>, a: &Expr, b: &Expr, va: &Py<PyAny>, vb: &Py<PyAny>) -> PyResult<Ordering> {
    let kind = a.kind.get();
    let va = va.bind(py);
    let vb = vb.bind(py);
    if a.plain && b.plain && a.kind.is(&b.kind) && kind.literal_sort_key.is_none() {
        // Machine-size ints of one kind: == and < answer the same without asking Python.
        if let (Ok(x), Ok(y)) = (va.cast_exact::<pyo3::types::PyInt>(), vb.cast_exact::<pyo3::types::PyInt>()) {
            if let (Ok(x), Ok(y)) = (x.extract::<i64>(), y.extract::<i64>()) {
                return Ok(x.cmp(&y));
            }
        }
    }
    // Equal literals are equal; the reference asks == whatever the hashes say.
    if a.kind.is(&b.kind) && va.get_type().is(&vb.get_type()) && va.eq(vb)? {
        return Ok(Ordering::Equal);
    }
    if !a.plain || !b.plain {
        crate::util::note_impure();
    }
    if let Some(key) = &kind.literal_sort_key {
        let key = key.bind(py);
        let ka = key.call1((va,))?;
        let kb = key.call1((vb,))?;
        let msg = || -> PyResult<String> {
            Ok(format!(
                "{}: literal_sort_key does not order its literals {} and {}",
                kind.name,
                repr_of(va)?,
                repr_of(vb)?
            ))
        };
        let ab = lt_or_value_error(py, &ka, &kb, &msg)?;
        let ba = lt_or_value_error(py, &kb, &ka, &msg)?;
        return match (ab, ba) {
            (true, false) => Ok(Ordering::Less),
            (false, true) => Ok(Ordering::Greater),
            _ => Err(PyValueError::new_err(msg()?)),
        };
    }
    let msg = || -> PyResult<String> {
        Ok(format!(
            "{}: its literals {} and {} are not ordered by <, so declare literal_sort_key",
            kind.name,
            repr_of(va)?,
            repr_of(vb)?
        ))
    };
    let ab = lt_or_value_error(py, va, vb, &msg)?;
    let ba = lt_or_value_error(py, vb, va, &msg)?;
    match (ab, ba) {
        (true, false) => Ok(Ordering::Less),
        (false, true) => Ok(Ordering::Greater),
        _ => Err(PyValueError::new_err(msg()?)),
    }
}

fn lt_or_value_error(
    py: Python<'_>,
    a: &Bound<'_, PyAny>,
    b: &Bound<'_, PyAny>,
    msg: &dyn Fn() -> PyResult<String>,
) -> PyResult<bool> {
    match lt(a, b) {
        Ok(v) => Ok(v),
        Err(e) => {
            let err = PyValueError::new_err(msg()?);
            err.set_cause(py, Some(e));
            Err(err)
        }
    }
}

/// The order without the check that the two have one kind.
pub fn compare(py: Python<'_>, a: &Expr, b: &Expr) -> PyResult<Ordering> {
    if same(a, b) {
        return Ok(Ordering::Equal);
    }
    let (ca, cb) = (category(a), category(b));
    if ca != cb {
        return Ok(ca.cmp(&cb));
    }
    match (&a.node, &b.node) {
        (Node::Literal(va), Node::Literal(vb)) => compare_literals(py, a, b, va, vb),
        (Node::Constant(x), Node::Constant(y)) => {
            let (xn, yn) = (x.pyname.bind(py).to_str()?, y.pyname.bind(py).to_str()?);
            Ok(xn.cmp(yn).then(x.serial.cmp(&y.serial)))
        }
        (Node::Symbol(xn, xp), Node::Symbol(yn, yp)) => {
            // UTF-8 order is code point order. A stored name starting with U+FFFD may be an
            // escaped one (see symbol_name): then the Python strings decide, failing as the
            // reference does on lone surrogates.
            let o = if xn.starts_with('\u{FFFD}') || yn.starts_with('\u{FFFD}') {
                xp.bind(py).to_str()?.cmp(yp.bind(py).to_str()?)
            } else {
                xn.as_bytes().cmp(yn.as_bytes())
            };
            if o == Ordering::Equal && !a.kind.is(&b.kind) {
                return Err(kind_error(py, a, b)?);
            }
            Ok(o)
        }
        (Node::App(ha, aa), Node::App(hb, ab)) => {
            // Only applications recurse, so only they need the stack check.
            crate::stack_guard!(compare(py, a, b));
            let o = compare(py, ha.get(), hb.get())?;
            if o != Ordering::Equal {
                return Ok(o);
            }
            for (x, y) in aa.iter().zip(ab.iter()) {
                let o = compare(py, x.get(), y.get())?;
                if o != Ordering::Equal {
                    return Ok(o);
                }
            }
            Ok(aa.len().cmp(&ab.len()))
        }
        _ => unreachable!(),
    }
}

/// Sort as Python's list.sort with cmp_to_key(_compare_expressions) does. Where every
/// comparison is side-effect free and cannot fail, any stable sort gives the same result, so a
/// Rust sort is used; otherwise (or on an error) the list is sorted by Python itself so that the
/// same comparisons happen in the same order.
pub fn sort_exprs(py: Python<'_>, v: &mut Vec<Py<Expr>>) -> PyResult<()> {
    if v.len() < 2 {
        return Ok(());
    }
    if v.iter().all(|e| e.get().plain) {
        let mut err = false;
        let mut w: Vec<Py<Expr>> = v.iter().map(|e| e.clone_ref(py)).collect();
        w.sort_by(|a, b| {
            if err {
                return Ordering::Equal;
            }
            match compare_top(py, a.get(), b.get()) {
                Ok(o) => o,
                Err(_) => {
                    err = true;
                    Ordering::Equal
                }
            }
        });
        if !err {
            *v = w;
            return Ok(());
        }
    }
    let list = pyo3::types::PyList::new(py, v.iter().map(|e| e.bind(py)))?;
    let key = crate::globals::cmp_key(py)?;
    let kw = pyo3::types::PyDict::new(py);
    kw.set_item("key", key)?;
    list.call_method("sort", (), Some(&kw))?;
    *v = list.iter().map(|e| e.cast_into::<Expr>().unwrap().unbind()).collect();
    Ok(())
}

#[pyfunction]
pub fn _compare_expressions(a: &Bound<'_, PyAny>, b: &Bound<'_, PyAny>) -> PyResult<i32> {
    let a = a.cast::<Expr>()?;
    let b = b.cast::<Expr>()?;
    let py = a.py();
    let _hint = crate::util::DepthHint::new(a.get().depth.max(b.get().depth) as usize);
    let o = compare_top(py, a.get(), b.get())?;
    Ok(match o {
        Ordering::Less => -1,
        Ordering::Equal => 0,
        Ordering::Greater => 1,
    })
}
