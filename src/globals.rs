//! Objects made once: BoolKind, true, false, Many, And, Or, Not, the Fraction type.

use std::sync::atomic::{AtomicU64, Ordering as AtOrd};
use std::sync::OnceLock;

use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PySet, PyString, PyType};

use crate::expr::Expr;
use crate::kinds::{Kind, KindFamily};

pub struct Globals {
    pub bool_kind: Py<Kind>,
    pub true_: Py<Expr>,
    pub false_: Py<Expr>,
    pub many: Py<KindFamily>,
    pub and_: Py<Expr>,
    pub or_: Py<Expr>,
    pub not_: Py<Expr>,
    pub awaiting: Py<PySet>,
}

pub static GLOBALS: OnceLock<Globals> = OnceLock::new();
pub static MANY_SERIAL: AtomicU64 = AtomicU64::new(0);

pub fn g() -> &'static Globals {
    GLOBALS.get().expect("exprcore._core is initialised")
}

pub fn is_many(fam: &Bound<'_, KindFamily>) -> bool {
    fam.get().serial == MANY_SERIAL.load(AtOrd::Relaxed)
}

static FRACTION: PyOnceLock<Py<PyType>> = PyOnceLock::new();

pub fn fraction_type<'py>(py: Python<'py>) -> &'py Bound<'py, PyType> {
    FRACTION
        .get_or_init(py, || {
            py.import("fractions")
                .and_then(|m| m.getattr("Fraction"))
                .and_then(|t| Ok(t.cast_into::<PyType>()?.unbind()))
                .expect("fractions.Fraction")
        })
        .bind(py)
}

static EVALUATE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();

/// exprcore_numbers._numbers.evaluate, imported when first needed.
/// exprcore.normalising hands over exprcore_numbers' evaluate when it is imported; the reference
/// keeps the function it had then, whatever the module attribute becomes later (C3-22).
#[pyfunction]
pub fn _set_evaluate(py: Python<'_>, f: Py<PyAny>) {
    let _ = EVALUATE.set(py, f);
}

pub fn evaluate_fn(py: Python<'_>) -> PyResult<&Bound<'_, PyAny>> {
    let f = EVALUATE.get_or_try_init(py, || -> PyResult<Py<PyAny>> {
        Ok(py.import("exprcore_numbers._numbers")?.getattr("evaluate")?.unbind())
    })?;
    Ok(f.bind(py))
}

pub fn pystr<'py>(py: Python<'py>, s: &str) -> Bound<'py, PyString> {
    PyString::new(py, s)
}

static CMP_KEY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();

/// functools.cmp_to_key(exprcore._core._compare_expressions)
pub fn cmp_key(py: Python<'_>) -> PyResult<&Bound<'_, PyAny>> {
    let k = CMP_KEY.get_or_try_init(py, || -> PyResult<Py<PyAny>> {
        let cmp = py.import("exprcore._core")?.getattr("_compare_expressions")?;
        Ok(py.import("functools")?.getattr("cmp_to_key")?.call1((cmp,))?.unbind())
    })?;
    Ok(k.bind(py))
}
