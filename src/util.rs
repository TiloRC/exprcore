//! Small helpers: reprs, type names, hashing.

use pyo3::prelude::*;
use pyo3::types::PyString;

pub fn repr_of(obj: &Bound<'_, PyAny>) -> PyResult<String> {
    Ok(obj.repr()?.to_string())
}

/// The AttributeError the reference gets by reading obj.attr: Python's own, so its message names
/// the type as Python does ('decimal.Decimal', 'exprcore.Kind'). Only if the object does have the
/// attribute is a message made up here.
pub fn missing_attr(obj: &Bound<'_, PyAny>, attr: &str) -> PyErr {
    match obj.getattr(attr) {
        Err(e) => e,
        Ok(_) => {
            let t = obj.get_type().fully_qualified_name().map(|n| n.to_string()).unwrap_or_default();
            pyo3::exceptions::PyAttributeError::new_err(format!("'{}' object has no attribute '{}'", t, attr))
        }
    }
}

pub fn type_name(obj: &Bound<'_, PyAny>) -> PyResult<String> {
    Ok(obj.get_type().name()?.to_string())
}

#[inline]
pub fn mix(h: u64, v: u64) -> u64 {
    let x = (h ^ v).wrapping_mul(0x9E37_79B9_7F4A_7C15);
    x ^ (x >> 29)
}

pub fn hash_str(s: &str) -> u64 {
    // FNV-1a, then a final mix: deterministic across runs.
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for b in s.as_bytes() {
        h ^= *b as u64;
        h = h.wrapping_mul(0x0000_0100_0000_01b3);
    }
    mix(h, 0x51_7cc1_b727_220a)
}

pub fn finish_hash(h: u64) -> isize {
    let v = h as i64 as isize;
    if v == -1 {
        -2
    } else {
        v
    }
}

pub fn py_str_to_string(s: &Bound<'_, PyString>) -> String {
    match s.to_str() {
        Ok(v) => v.to_owned(),
        Err(_) => s.to_string_lossy().into_owned(),
    }
}

// ---------------------------------------------------------------------------------------------
// Stack: deep expressions are handled by recursion. Every recursive function starts with
// `stack_guard!`, which moves the rest of the work to a fresh stack segment of this same thread
// when little stack is left, so depth is limited only by memory. Python is told the bounds of each
// segment (PyUnstable_ThreadState_SetStackProtection), so Python code called from there (steps,
// known, __eq__, sort keys) still gets RecursionError instead of overflowing.

extern "C" {
    fn PyUnstable_ThreadState_SetStackProtection(
        tstate: *mut pyo3::ffi::PyThreadState,
        stack_start_addr: *mut std::ffi::c_void,
        stack_size: usize,
    ) -> std::ffi::c_int;
    fn PyUnstable_ThreadState_ResetStackProtection(tstate: *mut pyo3::ffi::PyThreadState);
}

/// Stack kept free below the point where work moves to a new segment: room for the deepest
/// stretch of Rust between two guards plus Python code called from it.
const RED_ZONE: usize = 1 << 20;
/// The stack a top-level call may use: at least BASE_BUDGET, and STACK_PER_LEVEL bytes per level
/// of the deepest expression it was given (see DepthHint). Endless recursion (a rule that keeps
/// applying to its own growing result) thus ends in RecursionError about where the reference's
/// does, while deep inputs get the room they need.
const BASE_BUDGET: usize = 2 << 20;
const STACK_PER_LEVEL: usize = 8 << 10;
/// Largest segment mapped at once (reserved, committed only as used).
const MAX_SEGMENT: usize = 256 << 20;

#[derive(Clone, Copy)]
struct Budget {
    /// Stack address where the outermost call started; 0 = no call running.
    entry: usize,
    /// Bytes it may use.
    bytes: usize,
    /// Bytes used on the thread's own stack before the first segment.
    before_segments: usize,
}

thread_local! {
    /// Lowest address that may be used before moving on (new segment or RecursionError).
    static LIMIT: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
    /// The limit given by the thread's own stack (0 = not known yet).
    static THREAD_LIMIT: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
    static BUDGET: std::cell::Cell<Budget> = const { std::cell::Cell::new(Budget { entry: 0, bytes: 0, before_segments: 0 }) };
    /// The segments this thread is running on, innermost last: (lowest usable address, size).
    static SEGMENTS: std::cell::RefCell<Vec<(usize, usize)>> = const { std::cell::RefCell::new(Vec::new()) };
}

#[inline(never)]
pub fn stack_addr() -> usize {
    let x = 0u8;
    std::hint::black_box(&x) as *const u8 as usize
}

/// The lowest usable address of this thread's own stack.
fn thread_stack_low() -> usize {
    unsafe {
        let mut attr: libc::pthread_attr_t = std::mem::zeroed();
        if libc::pthread_getattr_np(libc::pthread_self(), &mut attr) != 0 {
            return stack_addr().saturating_sub(256 << 10);
        }
        let mut addr: *mut libc::c_void = std::ptr::null_mut();
        let mut size: libc::size_t = 0;
        let ok = libc::pthread_attr_getstack(&attr, &mut addr, &mut size) == 0;
        let mut guard: libc::size_t = 0;
        libc::pthread_attr_getguardsize(&attr, &mut guard);
        libc::pthread_attr_destroy(&mut attr);
        let here = stack_addr();
        if !ok || here < addr as usize + guard || here > addr as usize + size {
            // Not on the reported stack: assume 256 KB from here.
            return here.saturating_sub(256 << 10);
        }
        addr as usize + guard
    }
}

fn thread_limit() -> usize {
    let t = THREAD_LIMIT.with(|l| l.get());
    if t != 0 {
        return t;
    }
    let low = thread_stack_low();
    // A small stack: keep half of what is left as the red zone.
    let zone = RED_ZONE.min(stack_addr().saturating_sub(low) / 2);
    let t = low + zone;
    THREAD_LIMIT.with(|l| l.set(t));
    t
}

/// True when the caller should move on (to a new segment, or fail).
#[inline(always)]
pub fn stack_low() -> bool {
    let mut limit = LIMIT.with(|l| l.get());
    if limit == 0 {
        limit = thread_limit();
        LIMIT.with(|l| l.set(limit));
    }
    stack_addr() < limit
}

/// Held by an entry point while it works on an expression of the given depth.
pub struct DepthHint(Option<(Budget, usize)>);
impl DepthHint {
    pub fn new(depth: usize) -> DepthHint {
        let want = BASE_BUDGET.max(depth.saturating_mul(STACK_PER_LEVEL));
        let b = BUDGET.with(|b| b.get());
        if b.entry != 0 {
            // A call inside a running one (from Python code it called): the outer budget grows.
            if want > b.bytes {
                BUDGET.with(|x| x.set(Budget { bytes: want, ..b }));
                return DepthHint(Some((b, 0)));
            }
            return DepthHint(None);
        }
        let here = stack_addr();
        let old_limit = LIMIT.with(|l| l.get());
        BUDGET.with(|x| x.set(Budget { entry: here, bytes: want, before_segments: 0 }));
        LIMIT.with(|l| l.set(thread_limit().max(here.saturating_sub(want))));
        DepthHint(Some((b, old_limit)))
    }
}
impl Drop for DepthHint {
    fn drop(&mut self) {
        if let Some((b, old_limit)) = self.0 {
            let outermost = b.entry == 0;
            if outermost {
                LIMIT.with(|l| l.set(old_limit));
                BUDGET.with(|x| x.set(b));
            } else {
                BUDGET.with(|x| x.set(Budget { bytes: b.bytes, ..x.get() }));
            }
        }
    }
}

struct Mapping(*mut libc::c_void, usize);
impl Drop for Mapping {
    fn drop(&mut self) {
        unsafe {
            libc::munmap(self.0, self.1);
        }
    }
}

fn set_python_bounds(seg: Option<(usize, usize)>) {
    unsafe {
        let ts = pyo3::ffi::PyThreadState_GetUnchecked();
        if ts.is_null() {
            return;
        }
        match seg {
            Some((low, size)) => {
                PyUnstable_ThreadState_SetStackProtection(ts, low as *mut std::ffi::c_void, size);
            }
            None => PyUnstable_ThreadState_ResetStackProtection(ts),
        }
    }
}

/// Run f on a new stack segment of this thread; None when the budget is used up or no segment
/// can be had.
#[cold]
#[inline(never)]
pub fn on_new_segment<R>(f: impl FnOnce() -> R) -> Option<R> {
    let here = stack_addr();
    let mut budget = BUDGET.with(|b| b.get());
    let first = SEGMENTS.with(|s| s.borrow().is_empty());
    if budget.entry == 0 {
        // Recursion outside any entry point: the base budget from here.
        budget = Budget { entry: here, bytes: BASE_BUDGET, before_segments: 0 };
    }
    if first {
        budget.before_segments = budget.entry.saturating_sub(here);
        BUDGET.with(|b| b.set(Budget { before_segments: budget.before_segments, ..b.get() }));
    }
    let in_segments: usize = SEGMENTS.with(|s| s.borrow().iter().map(|x| x.1).sum());
    let used = budget.before_segments + in_segments;
    if used + RED_ZONE / 2 >= budget.bytes {
        return None;
    }
    let size = (budget.bytes - used + RED_ZONE).clamp(4 << 20, MAX_SEGMENT);
    let page = 4096usize;
    let total = size + page;
    let ptr = unsafe {
        libc::mmap(
            std::ptr::null_mut(),
            total,
            libc::PROT_READ | libc::PROT_WRITE,
            libc::MAP_PRIVATE | libc::MAP_ANONYMOUS | libc::MAP_NORESERVE | libc::MAP_STACK,
            -1,
            0,
        )
    };
    if ptr == libc::MAP_FAILED {
        return None;
    }
    let mapping = Mapping(ptr, total);
    unsafe {
        // A guard page at the bottom.
        libc::mprotect(ptr, page, libc::PROT_NONE);
    }
    let low = ptr as usize + page;
    let old_limit = LIMIT.with(|l| l.get());
    LIMIT.with(|l| l.set(low + RED_ZONE));
    SEGMENTS.with(|s| s.borrow_mut().push((low, size)));
    set_python_bounds(Some((low, size)));
    let mut f = Some(f);
    let mut out: Option<std::thread::Result<R>> = None;
    unsafe {
        psm::on_stack(low as *mut u8, size, || {
            let f = f.take().unwrap();
            out = Some(std::panic::catch_unwind(std::panic::AssertUnwindSafe(f)));
        });
    }
    let outer = SEGMENTS.with(|s| {
        let mut s = s.borrow_mut();
        s.pop();
        s.last().copied()
    });
    set_python_bounds(outer);
    LIMIT.with(|l| l.set(old_limit));
    drop(mapping);
    match out.unwrap() {
        Ok(r) => Some(r),
        Err(p) => std::panic::resume_unwind(p),
    }
}

/// At the start of a recursive function returning PyResult: when little stack is left, evaluate
/// `$call` (the same call again) on a new segment and return its result.
#[macro_export]
macro_rules! stack_guard {
    ($call:expr) => {
        if $crate::util::stack_low() {
            return match $crate::util::on_new_segment(|| $call) {
                Some(r) => r,
                None => Err(pyo3::exceptions::PyRecursionError::new_err("maximum recursion depth exceeded")),
            };
        }
    };
}

/// The same for a function that cannot fail: without a new segment it carries on where it is.
#[macro_export]
macro_rules! stack_guard_plain {
    ($call:expr) => {
        if $crate::util::stack_low() {
            if let Some(r) = $crate::util::on_new_segment(|| $call) {
                return r;
            }
        }
    };
}

thread_local! {
    static IMPURE: std::cell::Cell<u64> = const { std::cell::Cell::new(0) };
}

/// Count a call into code that may observe how often it is called.
pub fn note_impure() {
    IMPURE.with(|c| c.set(c.get() + 1));
}

pub fn impure_count() -> u64 {
    IMPURE.with(|c| c.get())
}


/// A hasher for keys that are already well-mixed u64 hashes.
#[derive(Default, Clone, Copy)]
pub struct PassHasher(u64);
impl std::hash::Hasher for PassHasher {
    fn finish(&self) -> u64 {
        self.0
    }
    fn write(&mut self, bytes: &[u8]) {
        for b in bytes {
            self.0 = mix(self.0, *b as u64);
        }
    }
    fn write_u64(&mut self, v: u64) {
        self.0 = v;
    }
}
pub type PassBuild = std::hash::BuildHasherDefault<PassHasher>;
pub type HashIndex = std::collections::HashMap<u64, (usize, usize), PassBuild>;

/// Groups with equal hashes are chained: `index[h] = (first, last)`, `next[g]` the group after g.
pub fn chain_push(index: &mut HashIndex, next: &mut Vec<usize>, h: u64, g: usize) {
    next.push(usize::MAX);
    match index.get_mut(&h) {
        Some((_, last)) => {
            next[*last] = g;
            *last = g;
        }
        None => {
            index.insert(h, (g, g));
        }
    }
}

/// A hasher for pointer keys (addresses are aligned, so the low bits are mixed in).
#[derive(Default, Clone, Copy)]
pub struct PtrHasher(u64);
impl std::hash::Hasher for PtrHasher {
    fn finish(&self) -> u64 {
        self.0
    }
    fn write(&mut self, bytes: &[u8]) {
        for b in bytes {
            self.0 = mix(self.0, *b as u64);
        }
    }
    fn write_usize(&mut self, v: usize) {
        self.0 = mix(v as u64, 0x2545_F491_4F6C_DD1D);
    }
}
pub type PtrMap<V> = std::collections::HashMap<usize, V, std::hash::BuildHasherDefault<PtrHasher>>;
