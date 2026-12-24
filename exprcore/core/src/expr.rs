use std::cell::{Cell, RefCell};

use pyo3::exceptions::{PyAttributeError, PyTypeError};
use pyo3::prelude::*;
use pyo3::pyclass::CompareOp;
use pyo3::types::{PyString, PyTuple};

use crate::application::apply;
use crate::declared::SymbolMarker;
use crate::kinds::{expect_kind, kind_object, same_kind, Kind, KindRef};
use crate::literals::Literal;
use crate::operators::{binary, check_no_modulus, operate, operator_for, reflected, Operator, NO_RIGHT_OPERAND};
use crate::repr::expr_repr;
use crate::support::{describe, is_same_value, mix};

#[pyclass(frozen, module = "exprcore")]
pub(crate) struct Expr {
    kind: KindRef,
    hash: Option<isize>,
    is_ground: bool,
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

thread_local! {
    static DROPPING: Cell<bool> = const { Cell::new(false) };
    static DEFERRED: RefCell<Vec<Form>> = const { RefCell::new(Vec::new()) };
}

impl Drop for Expr {
    fn drop(&mut self) {
        if !matches!(self.form, Form::Apply { .. }) {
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

    pub(crate) fn label(&self, py: Python<'_>) -> PyResult<String> {
        match self.plain_name() {
            Some(name) => Ok(name.bind(py).to_string()),
            None => expr_repr(py, self),
        }
    }
}

fn structural_eq<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<bool> {
    let py = a.py();
    let mut pending = vec![(a.clone(), b.clone())];
    while let Some((a, b)) = pending.pop() {
        if a.is(&b) {
            continue;
        }
        let (a, b) = (a.get(), b.get());
        if !same_kind(a.kind, b.kind) || matches!((a.hash, b.hash), (Some(x), Some(y)) if x != y) {
            return Ok(false);
        }
        let equal = match (&a.form, &b.form) {
            (Form::Symbol { name: x }, Form::Symbol { name: y }) => {
                x.bind(py).as_any().eq(y.bind(py))?
            }
            (Form::Literal { value: x }, Form::Literal { value: y }) => {
                is_same_value(x.bind(py), y.bind(py))?
            }
            (Form::Apply { head: h1, args: a1 }, Form::Apply { head: h2, args: a2 }) => {
                let (a1, a2) = (a1.bind(py), a2.bind(py));
                if a1.len() != a2.len() {
                    return Ok(false);
                }
                for (x, y) in a1.iter().zip(a2.iter()).rev() {
                    pending.push((x.cast_into()?, y.cast_into()?));
                }
                pending.push((h1.bind(py).clone(), h2.bind(py).clone()));
                true
            }
            _ => false,
        };
        if !equal {
            return Ok(false);
        }
    }
    Ok(true)
}

fn compare(slf: &Bound<'_, Expr>, other: &Bound<'_, PyAny>, op: CompareOp) -> PyResult<Py<PyAny>> {
    let py = other.py();
    let equal = match other.cast_exact::<Expr>() {
        Ok(other) => structural_eq(slf, other)?,
        Err(_) => return Ok(py.NotImplemented()),
    };
    Ok(match op {
        CompareOp::Eq => equal.into_pyobject(py)?.to_owned().into_any().unbind(),
        CompareOp::Ne => (!equal).into_pyobject(py)?.to_owned().into_any().unbind(),
        _ => py.NotImplemented(),
    })
}

fn leaf_hash(tag: usize, kind: KindRef, part: usize) -> isize {
    [tag, kind.id(), part].into_iter().fold(0, mix) as isize
}

fn new_symbol<'py>(kind: KindRef, name: &Bound<'py, PyString>) -> PyResult<Bound<'py, Expr>> {
    let hash = name.hash().ok().map(|part| leaf_hash(0, kind, part as usize));
    let form = Form::Symbol { name: name.clone().unbind() };
    Bound::new(name.py(), Expr { kind, hash, is_ground: false, form })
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
    Bound::new(py, Expr { kind, hash, is_ground: true, form })
}

pub(crate) fn new_literal_constant<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, Expr>> {
    let hash = value.hash().ok().map(|part| leaf_hash(3, kind, part as usize));
    let form = Form::Literal { value: value.clone().unbind() };
    Bound::new(value.py(), Expr { kind, hash, is_ground: true, form })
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
            form: Form::Apply { head: head.clone().unbind(), args: args.unbind() },
        },
    )
}

#[pymethods]
impl Expr {
    #[pyo3(signature = (*args))]
    fn __call__<'py>(slf: &Bound<'py, Self>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
        apply(slf, args)
    }

    #[getter]
    fn kind(&self, py: Python<'_>) -> PyResult<Py<Kind>> {
        kind_object(py, self.kind)
    }

    #[getter]
    fn head(&self, py: Python<'_>) -> PyResult<Option<Py<PyAny>>> {
        Ok(match self.view(py) {
            View::Apply { head, .. } => Some(head.clone().into_any().unbind()),
            View::Literal { value } => {
                Some(Py::new(py, Literal::new(self.kind_data(), value.clone().unbind()))?.into_any())
            }
            _ => None,
        })
    }

    #[getter]
    fn literal(&self, py: Python<'_>) -> PyResult<Literal> {
        match self.view(py) {
            View::Literal { value } => Ok(Literal::new(self.kind_data(), value.clone().unbind())),
            _ => Err(PyAttributeError::new_err("only a literal constant has a literal")),
        }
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
    fn names<'py>(&self, py: Python<'py>) -> Bound<'py, PyTuple> {
        match self.view(py) {
            View::Declared { names: Some(names), .. } => names.clone(),
            _ => PyTuple::empty(py),
        }
    }

    #[getter]
    fn params<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyTuple>>> {
        let (View::Declared { symbols, .. }, Some(sig)) = (self.view(py), self.kind_data().signature()) else {
            return Ok(None);
        };
        let mut params = Vec::with_capacity(sig.inputs().len());
        for (position, &kind) in sig.inputs().iter().enumerate() {
            let only_symbol = symbols.is_some_and(|symbols| symbols[position]);
            params.push(if only_symbol {
                Bound::new(py, SymbolMarker::new_for(kind))?.into_any()
            } else {
                kind_object(py, kind)?.into_bound(py).into_any()
            });
        }
        PyTuple::new(py, params).map(Some)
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

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        expr_repr(py, self)
    }

    fn __add__<'py>(slf: &Bound<'py, Self>, other: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        binary(slf, other, Operator::Add)
    }

    fn __radd__<'py>(slf: &Bound<'py, Self>, other: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        reflected(slf, other, Operator::Add)
    }

    fn __sub__<'py>(slf: &Bound<'py, Self>, other: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        binary(slf, other, Operator::Sub)
    }

    fn __rsub__<'py>(slf: &Bound<'py, Self>, other: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        reflected(slf, other, Operator::Sub)
    }

    fn __mul__<'py>(slf: &Bound<'py, Self>, other: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        binary(slf, other, Operator::Mul)
    }

    fn __rmul__<'py>(slf: &Bound<'py, Self>, other: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        reflected(slf, other, Operator::Mul)
    }

    fn __truediv__<'py>(slf: &Bound<'py, Self>, other: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        binary(slf, other, Operator::Div)
    }

    fn __rtruediv__<'py>(slf: &Bound<'py, Self>, other: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        reflected(slf, other, Operator::Div)
    }

    fn __pow__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
        modulo: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        check_no_modulus(modulo)?;
        binary(slf, other, Operator::Pow)
    }

    fn __rpow__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
        modulo: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        check_no_modulus(modulo)?;
        reflected(slf, other, Operator::Pow)
    }

    fn __neg__<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        let py = slf.py();
        let kind = slf.get().kind_data();
        match operator_for(py, Operator::Neg, kind, NO_RIGHT_OPERAND) {
            Some(function) => operate(py, &function, [slf.clone().into_any()]),
            None => Err(PyTypeError::new_err(format!(
                "bad operand type for unary -: an expression of kind {}",
                kind.name()
            ))),
        }
    }

    fn __richcmp__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
        op: CompareOp,
    ) -> PyResult<Py<PyAny>> {
        let operator = match op {
            CompareOp::Lt => Operator::Lt,
            CompareOp::Gt => Operator::Gt,
            CompareOp::Le => Operator::Le,
            CompareOp::Ge => Operator::Ge,
            CompareOp::Eq | CompareOp::Ne => return compare(slf, other, op),
        };
        Ok(binary(slf, other, operator)?.unbind())
    }

    fn __hash__(&self) -> PyResult<isize> {
        self.hash.ok_or_else(|| PyTypeError::new_err("unhashable literal in expression"))
    }

    fn __getattr__(slf: &Bound<'_, Self>, name: &Bound<'_, PyString>) -> PyResult<Py<PyAny>> {
        let py = slf.py();
        if let View::Apply { head, args } = slf.get().view(py) {
            let head = head.get();
            if let (View::Declared { names: Some(names), .. }, Some(sig)) =
                (head.view(py), head.kind_data().signature())
            {
                for (index, declared) in names.iter().enumerate() {
                    if !declared.eq(name)? {
                        continue;
                    }
                    if sig.has_run() && index == sig.fixed() {
                        return Ok(args.get_slice(index, args.len()).into_any().unbind());
                    }
                    return Ok(args.get_item(index)?.unbind());
                }
            }
        }
        Err(PyAttributeError::new_err(format!(
            "'Expr' object has no attribute '{name}'"
        )))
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
