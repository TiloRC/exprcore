use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::OnceLock;

use pyo3::prelude::*;

use crate::expr::Expr;
use crate::kinds::{expect_kind, KindRef};
use crate::literal_constants::literal_constant_if_read;
use crate::literals::Literal;

const KIND_ID_BLOCKS: usize = usize::BITS as usize;

static PLAIN_VALUES_ACCEPTED: [OnceLock<Box<[AtomicBool]>>; KIND_ID_BLOCKS] =
    [const { OnceLock::new() }; KIND_ID_BLOCKS];

fn block_and_offset(kind: KindRef) -> (usize, usize) {
    let place = kind.id() + 1;
    let block = place.ilog2() as usize;
    (block, place - (1 << block))
}

pub(crate) fn plain_values_accepted(kind: KindRef) -> bool {
    let (block, offset) = block_and_offset(kind);
    PLAIN_VALUES_ACCEPTED[block].get().is_some_and(|accepted| accepted[offset].load(Ordering::Relaxed))
}

#[pyfunction]
fn accept_plain_values(kind: &Bound<'_, PyAny>) -> PyResult<()> {
    let (block, offset) = block_and_offset(expect_kind(kind)?);
    let accepted = PLAIN_VALUES_ACCEPTED[block]
        .get_or_init(|| (0..1usize << block).map(|_| AtomicBool::new(false)).collect());
    accepted[offset].store(true, Ordering::Relaxed);
    Ok(())
}

#[pyfunction]
fn accepts_plain_values(kind: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(plain_values_accepted(expect_kind(kind)?))
}

pub(crate) fn literal_constant_for_plain_value<'py>(
    kind: KindRef,
    value: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, Expr>>> {
    if !plain_values_accepted(kind) || value.cast_exact::<Literal>().is_ok() {
        return Ok(None);
    }
    literal_constant_if_read(kind, value)
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("_accept_plain_values", wrap_pyfunction!(accept_plain_values, m)?)?;
    m.add("_accepts_plain_values", wrap_pyfunction!(accepts_plain_values, m)?)
}
