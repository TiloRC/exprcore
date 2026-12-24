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
    pub(crate) kind: KindRef,
    pub(crate) hash: Option<isize>,
    pub(crate) is_ground: bool,
    pub(crate) form: Form,
}

pub(crate) enum Form {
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

impl Expr {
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

pub(crate) fn structural_eq<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<bool> {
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

pub(crate) fn compare(slf: &Bound<'_, Expr>, other: &Bound<'_, PyAny>, op: CompareOp) -> PyResult<Py<PyAny>> {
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

pub(crate) fn form_hash(py: Python<'_>, kind: KindRef, form: &Form) -> Option<isize> {
    let parts = match form {
        Form::Symbol { name } => [0, kind.id, name.bind(py).hash().ok()? as usize],
        Form::Declared { declared_before, .. } => [1, kind.id, *declared_before],
        Form::Literal { value } => [3, kind.id, value.bind(py).hash().ok()? as usize],
        Form::Apply { .. } => unreachable!("apply computes the hash of an application"),
    };
    Some(parts.into_iter().fold(0, mix) as isize)
}

pub(crate) fn new_expr(py: Python<'_>, kind: KindRef, form: Form) -> PyResult<Bound<'_, Expr>> {
    let hash = form_hash(py, kind, &form);
    let is_ground = !matches!(form, Form::Symbol { .. });
    Bound::new(py, Expr { kind, hash, is_ground, form })
}

#[pymethods]
impl Expr {
    #[pyo3(signature = (*args))]
    fn __call__<'py>(slf: &Bound<'py, Self>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
        apply(slf, args)
    }

    #[getter]
    fn kind(&self, py: Python<'_>) -> Option<Py<Kind>> {
        self.kind.object.get(py).map(|kind| kind.clone_ref(py))
    }

    #[getter]
    fn head(&self, py: Python<'_>) -> PyResult<Option<Py<PyAny>>> {
        Ok(match &self.form {
            Form::Apply { head, .. } => Some(head.clone_ref(py).into_any()),
            Form::Literal { value } => {
                Some(Py::new(py, Literal { kind: self.kind, value: value.clone_ref(py) })?.into_any())
            }
            _ => None,
        })
    }

    #[getter]
    fn literal(&self, py: Python<'_>) -> PyResult<Literal> {
        match &self.form {
            Form::Literal { value } => Ok(Literal { kind: self.kind, value: value.clone_ref(py) }),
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
        match &self.form {
            Form::Declared { names: Some(names), .. } => names.bind(py).clone(),
            _ => PyTuple::empty(py),
        }
    }

    #[getter]
    fn params<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyTuple>>> {
        let (Form::Declared { symbols, .. }, Some(sig)) = (&self.form, &self.kind.signature) else {
            return Ok(None);
        };
        let mut params = Vec::with_capacity(sig.inputs.len());
        for (position, &kind) in sig.inputs.iter().enumerate() {
            let only_symbol = symbols.as_ref().is_some_and(|symbols| symbols[position]);
            params.push(if only_symbol {
                Bound::new(py, SymbolMarker { kind })?.into_any()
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
    fn is_ground(&self) -> bool {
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
        let kind = slf.get().kind;
        match operator_for(py, Operator::Neg, kind, NO_RIGHT_OPERAND) {
            Some(function) => operate(py, &function, [slf.clone().into_any()]),
            None => Err(PyTypeError::new_err(format!(
                "bad operand type for unary -: an expression of kind {}",
                kind.name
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
        let this = slf.get();
        if let Form::Apply { head, args } = &this.form {
            let head = head.get();
            if let (Form::Declared { names: Some(names), .. }, Some(sig)) =
                (&head.form, &head.kind.signature)
            {
                let args = args.bind(py);
                for (index, declared) in names.bind(py).iter().enumerate() {
                    if !declared.eq(name)? {
                        continue;
                    }
                    if sig.run_element.is_some() && index == sig.fixed() {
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
pub(crate) fn symbol<'py>(name: &Bound<'py, PyAny>, kind: &Bound<'py, PyAny>) -> PyResult<Bound<'py, Expr>> {
    let Ok(name) = name.cast::<PyString>() else {
        return Err(PyTypeError::new_err(format!(
            "symbol expects a name (a str) and a kind, got {}",
            describe(name)
        )));
    };
    new_expr(name.py(), expect_kind(kind)?, Form::Symbol { name: name.clone().unbind() })
}

#[pyfunction]
pub(crate) fn symbols<'py>(names: &Bound<'py, PyAny>, kind: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyTuple>> {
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
        made.push(new_expr(py, kind, Form::Symbol { name: PyString::new(py, name).unbind() })?);
    }
    PyTuple::new(py, made)
}
