use std::cell::{Cell, RefCell};
use std::sync::OnceLock;

use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::pyclass::CompareOp;
use pyo3::types::{PyBool, PyInt, PyString, PyTuple};
use pyo3::{PyTraverseError, PyVisit};

use crate::kinds::{expect_kind, kind_object, same_kind, Kind, KindRef};
use crate::support::{describe, is_same_value, mix, ComparedPairs};

#[pyclass(frozen, module = "exprcore")]
pub(crate) struct Expr {
    kind: KindRef,
    hash: Option<isize>,
    is_ground: bool,
    can_hold_expressions: bool,
    form: Form,
}

enum Form {
    Symbol { name: Py<PyString> },
    Literal { value: Py<PyAny> },
    Declared {
        name: Py<PyString>,
        declared_before: usize,
        names: Option<Py<PyTuple>>,
        symbols: Option<Box<[bool]>>,
    },
    Apply { head: Py<Expr>, args: Py<PyTuple> },
}

type Inequality = for<'py> fn(&Bound<'py, Expr>, &Bound<'py, PyAny>, CompareOp) -> PyResult<Bound<'py, PyAny>>;

static INEQUALITY: OnceLock<Inequality> = OnceLock::new();

pub(crate) fn set_inequality(inequality: Inequality) {
    INEQUALITY.get_or_init(|| inequality);
}

thread_local! {
    static DROPPING: Cell<bool> = const { Cell::new(false) };
    static DEFERRED: RefCell<Vec<Form>> = const { RefCell::new(Vec::new()) };
}

impl Drop for Expr {
    fn drop(&mut self) {
        if !self.can_hold_expressions {
            return;
        }
        let form = Python::attach(|py| {
            std::mem::replace(&mut self.form, Form::Literal { value: py.None() })
        });
        if DROPPING.get() {
            DEFERRED.with_borrow_mut(|deferred| deferred.push(form));
            return;
        }
        DROPPING.set(true);
        drop(form);
        while let Some(form) = DEFERRED.with_borrow_mut(Vec::pop) {
            drop(form);
        }
        DROPPING.set(false);
    }
}

pub(crate) enum View<'a, 'py> {
    Symbol { name: &'a Bound<'py, PyString> },
    Literal { value: &'a Bound<'py, PyAny> },
    Declared {
        name: &'a Bound<'py, PyString>,
        declared_before: usize,
        names: Option<&'a Bound<'py, PyTuple>>,
        symbols: Option<&'a [bool]>,
    },
    Apply { head: &'a Bound<'py, Expr>, args: &'a Bound<'py, PyTuple> },
}

impl Expr {
    #[inline]
    pub(crate) fn kind_data(&self) -> KindRef {
        self.kind
    }

    #[inline]
    pub(crate) fn view<'a, 'py>(&'a self, py: Python<'py>) -> View<'a, 'py> {
        match &self.form {
            Form::Symbol { name } => View::Symbol { name: name.bind(py) },
            Form::Literal { value } => View::Literal { value: value.bind(py) },
            Form::Declared { name, declared_before, names, symbols } => View::Declared {
                name: name.bind(py),
                declared_before: *declared_before,
                names: names.as_ref().map(|names| names.bind(py)),
                symbols: symbols.as_deref(),
            },
            Form::Apply { head, args } => View::Apply { head: head.bind(py), args: args.bind(py) },
        }
    }

    #[inline]
    pub(crate) fn plain_name(&self) -> Option<&Py<PyString>> {
        match &self.form {
            Form::Symbol { name } | Form::Declared { name, .. } => Some(name),
            _ => None,
        }
    }
}

pub(crate) fn label(e: &Bound<'_, Expr>) -> PyResult<String> {
    match e.get().plain_name() {
        Some(name) => Ok(name.bind(e.py()).to_string()),
        None => Ok(e.repr()?.to_string()),
    }
}

fn structural_eq<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<bool> {
    let py = a.py();
    let mut pairs = ComparedPairs::default();
    let mut pending = Vec::new();
    let mut next = Some((a.as_borrowed(), b.as_borrowed()));
    while let Some((a, b)) = next {
        if !a.is(&*b) {
            let (x, y) = (a.get(), b.get());
            if !same_kind(x.kind, y.kind) || matches!((x.hash, y.hash), (Some(x), Some(y)) if x != y) {
                return Ok(false);
            }
            let may_be_equal = match (&x.form, &y.form) {
                (Form::Symbol { name: x }, Form::Symbol { name: y }) => x.bind(py).as_any().eq(y.bind(py))?,
                (Form::Literal { value: x }, Form::Literal { value: y }) => {
                    let (x, y) = (x.bind(py), y.bind(py));
                    match (x.cast_exact::<Expr>(), y.cast_exact::<Expr>()) {
                        (Ok(x), Ok(y)) => {
                            pending.push((x.as_borrowed(), y.as_borrowed()));
                            true
                        }
                        _ => is_same_value(x, y)?,
                    }
                }
                (Form::Apply { head: h1, args: a1 }, Form::Apply { head: h2, args: a2 }) => {
                    let (a1, a2) = (a1.bind(py), a2.bind(py));
                    let same_length = a1.len() == a2.len();
                    if same_length && !pairs.is_repeated(&a, &b) {
                        for (x, y) in a1.iter_borrowed().zip(a2.iter_borrowed()).rev() {
                            if !x.is(&*y) {
                                pending.push((x.cast()?, y.cast()?));
                            }
                        }
                        pending.push((h1.bind(py).as_borrowed(), h2.bind(py).as_borrowed()));
                    }
                    same_length
                }
                _ => false,
            };
            if !may_be_equal {
                return Ok(false);
            }
        }
        next = pending.pop();
    }
    Ok(true)
}

fn leaf_hash(tag: usize, kind: KindRef, part: usize) -> isize {
    [tag, kind.id(), part].into_iter().fold(0, mix) as isize
}

fn hash_unless_unhashable(value: &Bound<'_, PyAny>) -> PyResult<Option<isize>> {
    match value.hash() {
        Ok(hash) => Ok(Some(hash)),
        Err(error) if error.is_instance_of::<PyTypeError>(value.py()) => Ok(None),
        Err(error) => Err(error),
    }
}

fn new_symbol<'py>(kind: KindRef, name: &Bound<'py, PyString>) -> PyResult<Bound<'py, Expr>> {
    let hash = hash_unless_unhashable(name)?.map(|part| leaf_hash(0, kind, part as usize));
    let form = Form::Symbol { name: name.clone().unbind() };
    Bound::new(name.py(), Expr { kind, hash, is_ground: false, can_hold_expressions: false, form })
}

pub(crate) fn new_declared(
    py: Python<'_>,
    kind: KindRef,
    name: Py<PyString>,
    declared_before: usize,
    names: Option<Py<PyTuple>>,
    symbols: Option<Box<[bool]>>,
) -> PyResult<Bound<'_, Expr>> {
    let hash = Some(leaf_hash(1, kind, declared_before));
    let form = Form::Declared { name, declared_before, names, symbols };
    Bound::new(py, Expr { kind, hash, is_ground: true, can_hold_expressions: false, form })
}

pub(crate) fn new_literal_constant<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, Expr>> {
    let hash = hash_unless_unhashable(value)?.map(|part| leaf_hash(3, kind, part as usize));
    let can_hold_expressions = !value.is_exact_instance_of::<PyInt>();
    let form = Form::Literal { value: value.clone().unbind() };
    Bound::new(value.py(), Expr { kind, hash, is_ground: true, can_hold_expressions, form })
}

pub(crate) struct ApplicationDigest {
    hash: Option<u64>,
    is_ground: bool,
}

impl ApplicationDigest {
    #[inline]
    pub(crate) fn of_head(head: &Expr) -> Self {
        ApplicationDigest {
            hash: head.hash.map(|head_hash| mix(mix(0, 2), head_hash as usize)),
            is_ground: head.is_ground,
        }
    }

    #[inline]
    pub(crate) fn add_argument(&mut self, arg: &Expr) {
        self.hash = self.hash.zip(arg.hash).map(|(hash, part)| mix(hash, part as usize));
        self.is_ground &= arg.is_ground;
    }
}

#[inline]
pub(crate) fn new_application<'py>(
    kind: KindRef,
    head: &Bound<'py, Expr>,
    args: Bound<'py, PyTuple>,
    digest: ApplicationDigest,
) -> PyResult<Bound<'py, Expr>> {
    Bound::new(
        head.py(),
        Expr {
            kind,
            hash: digest.hash.map(|hash| hash as isize),
            is_ground: digest.is_ground,
            can_hold_expressions: true,
            form: Form::Apply { head: head.clone().unbind(), args: args.unbind() },
        },
    )
}

#[pymethods]
impl Expr {
    fn __traverse__(&self, visit: PyVisit<'_>) -> Result<(), PyTraverseError> {
        match &self.form {
            Form::Literal { value } => visit.call(value),
            Form::Apply { head, args } => {
                visit.call(head)?;
                visit.call(args)
            }
            Form::Symbol { name } => visit.call(name),
            Form::Declared { name, names, .. } => {
                visit.call(name)?;
                visit.call(names)
            }
        }
    }

    #[getter]
    fn kind(&self, py: Python<'_>) -> PyResult<Py<Kind>> {
        kind_object(py, self.kind)
    }

    #[getter]
    fn args<'py>(&self, py: Python<'py>) -> Bound<'py, PyTuple> {
        match &self.form {
            Form::Apply { args, .. } => args.bind(py).clone(),
            _ => PyTuple::empty(py),
        }
    }

    #[getter]
    fn name(&self, py: Python<'_>) -> Option<Py<PyString>> {
        self.plain_name().map(|name| name.clone_ref(py))
    }

    #[getter]
    pub(crate) fn is_symbol(&self) -> bool {
        matches!(self.form, Form::Symbol { .. })
    }

    #[getter]
    fn is_literal_constant(&self) -> bool {
        matches!(self.form, Form::Literal { .. })
    }

    #[getter]
    pub(crate) fn is_declared_constant(&self) -> bool {
        matches!(self.form, Form::Declared { .. })
    }

    #[getter]
    fn is_constant(&self) -> bool {
        matches!(self.form, Form::Declared { .. } | Form::Literal { .. })
    }

    #[getter]
    fn is_atom(&self) -> bool {
        !matches!(self.form, Form::Apply { .. })
    }

    #[getter]
    pub(crate) fn is_ground(&self) -> bool {
        self.is_ground
    }

    fn __richcmp__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
        op: CompareOp,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = slf.py();
        let equal = |wanted: bool| match other.cast_exact::<Expr>() {
            Ok(other) => Ok(Some(PyBool::new(py, structural_eq(slf, other)? == wanted).to_owned().into_any())),
            Err(_) => Ok(None),
        };
        let compared = match op {
            CompareOp::Eq => equal(true),
            CompareOp::Ne => equal(false),
            _ => INEQUALITY.get().map(|inequality| inequality(slf, other, op)).transpose(),
        };
        Ok(compared?.unwrap_or_else(|| py.NotImplemented().into_bound(py)))
    }

    fn __hash__(&self) -> PyResult<isize> {
        self.hash.ok_or_else(|| PyTypeError::new_err("unhashable literal in expression"))
    }
}

#[pyfunction]
fn symbol<'py>(name: &Bound<'py, PyAny>, kind: &Bound<'py, PyAny>) -> PyResult<Bound<'py, Expr>> {
    let Ok(name) = name.cast::<PyString>() else {
        return Err(PyTypeError::new_err(format!(
            "symbol expects a name (a str) and a kind, got {}",
            describe(name)
        )));
    };
    new_symbol(expect_kind(kind)?, name)
}

#[pyfunction]
fn symbols<'py>(names: &Bound<'py, PyAny>, kind: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyTuple>> {
    let py = names.py();
    let Ok(names) = names.cast::<PyString>() else {
        return Err(PyTypeError::new_err(format!(
            "symbols expects names separated by spaces (a str) and a kind, got {}",
            describe(names)
        )));
    };
    let kind = expect_kind(kind)?;
    let mut made = Vec::new();
    for name in names.to_cow()?.split_whitespace() {
        made.push(new_symbol(kind, &PyString::new(py, name))?);
    }
    PyTuple::new(py, made)
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Expr>()?;
    m.add_function(wrap_pyfunction!(symbol, m)?)?;
    m.add_function(wrap_pyfunction!(symbols, m)?)
}
