use std::collections::HashSet;

use pyo3::prelude::*;

pub(crate) fn describe(obj: &Bound<'_, PyAny>) -> String {
    match obj.repr() {
        Ok(text) => text.to_string(),
        Err(_) => "an object whose repr failed".to_string(),
    }
}

pub(crate) fn count(n: usize, what: &str) -> String {
    if n == 1 {
        format!("1 {what}")
    } else {
        format!("{n} {what}s")
    }
}

pub(crate) fn is_same_value(x: &Bound<'_, PyAny>, y: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(x.is(y) || (x.get_type().is(&y.get_type()) && x.eq(y)?))
}

pub(crate) fn mix(hash: u64, part: usize) -> u64 {
    const MULTIPLIER: u64 = 0x9E37_79B9_7F4A_7C15;
    let hash = (hash ^ part as u64).wrapping_mul(MULTIPLIER);
    hash ^ (hash >> 32)
}

pub(crate) fn block_and_offset(id: usize) -> (usize, usize) {
    let place = id + 1;
    let block = place.ilog2() as usize;
    (block, place - (1 << block))
}

#[derive(Default)]
pub(crate) struct ComparedPairs {
    compared: usize,
    remembered: HashSet<(usize, usize)>,
}

impl ComparedPairs {
    const COMPARED_BEFORE_REMEMBERING: usize = 64;

    pub(crate) fn is_repeated<T>(&mut self, a: &Bound<'_, T>, b: &Bound<'_, T>) -> bool {
        self.compared += 1;
        self.compared > Self::COMPARED_BEFORE_REMEMBERING
            && !self.remembered.insert((a.as_ptr() as usize, b.as_ptr() as usize))
    }
}
