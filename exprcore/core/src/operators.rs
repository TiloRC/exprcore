use std::collections::HashMap;
use std::hash::{BuildHasherDefault, Hasher};
use std::sync::{LazyLock, Mutex, PoisonError};

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::pyclass::CompareOp;
use pyo3::sync::MutexExt;
use pyo3::types::PyTuple;

use crate::application::{apply, has_a_handler};
use crate::expr::{label, Expr};
use crate::kinds::{same_kind, KindRef};
use crate::literals::{is_literal_type_of, Literal};
use crate::macros::{expand, FunctionMacro};
use crate::plain_values::plain_values_accepted;
use crate::support::{count, describe, mix};

#[derive(Clone, Copy)]
enum Operator {
    Add,
    Sub,
    Mul,
    Div,
    Pow,
    Neg,
    Lt,
    Gt,
    Le,
    Ge,
}

impl Operator {
    const COUNT: usize = 10;
    const ALL: [Operator; Operator::COUNT] = [
        Operator::Add,
        Operator::Sub,
        Operator::Mul,
        Operator::Div,
        Operator::Pow,
        Operator::Neg,
        Operator::Lt,
        Operator::Gt,
        Operator::Le,
        Operator::Ge,
    ];

    fn symbol(self) -> &'static str {
        match self {
            Operator::Add => "+",
            Operator::Sub => "-",
            Operator::Mul => "*",
            Operator::Div => "/",
            Operator::Pow => "**",
            Operator::Neg => "neg",
            Operator::Lt => "<",
            Operator::Gt => ">",
            Operator::Le => "<=",
            Operator::Ge => ">=",
        }
    }
}

const NO_RIGHT_OPERAND: usize = usize::MAX;

#[derive(Default)]
struct KindIdsHasher(u64);

impl Hasher for KindIdsHasher {
    fn finish(&self) -> u64 {
        self.0
    }

    fn write(&mut self, bytes: &[u8]) {
        for &byte in bytes {
            self.0 = mix(self.0, byte as usize);
        }
    }

    fn write_usize(&mut self, part: usize) {
        self.0 = mix(self.0, part);
    }
}

type ByKindIds<T> = HashMap<(usize, usize, usize), T, BuildHasherDefault<KindIdsHasher>>;

#[derive(Default)]
struct Operators {
    by_operands: ByKindIds<Py<PyAny>>,
    by_one_operand: ByKindIds<Vec<(KindRef, Py<PyAny>)>>,
}

impl Operators {
    fn insert(&mut self, py: Python<'_>, operator: Operator, kinds: &[KindRef], function: &Py<PyAny>) {
        let right = kinds.get(1).map_or(NO_RIGHT_OPERAND, |kind| kind.id());
        self.by_operands.insert((operator as usize, kinds[0].id(), right), function.clone_ref(py));
        if let [left, right] = *kinds {
            for (missing, known, position) in [(left, right, 0), (right, left, 1)] {
                let functions = self.by_one_operand.entry((operator as usize, known.id(), position)).or_default();
                functions.push((missing, function.clone_ref(py)));
            }
        }
    }
}

static OPERATORS: LazyLock<Mutex<Operators>> = LazyLock::new(|| Mutex::new(Operators::default()));

fn operator_for(py: Python<'_>, operator: Operator, left: KindRef, right: usize) -> Option<Py<PyAny>> {
    let table = OPERATORS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    table.by_operands.get(&(operator as usize, left.id(), right)).map(|function| function.clone_ref(py))
}

fn operate<'py, const N: usize>(
    py: Python<'py>,
    function: &Py<PyAny>,
    operands: [Bound<'py, PyAny>; N],
) -> PyResult<Bound<'py, PyAny>> {
    let function = function.bind(py);
    let built = match function.cast_exact::<Expr>() {
        Ok(head) => apply(head, &PyTuple::new(py, operands)?)?,
        Err(_) => expand(function.cast_exact::<FunctionMacro>()?, operands.into_iter())?,
    };
    Ok(built.into_any())
}

fn operator_beside_a_value(
    py: Python<'_>,
    operator: Operator,
    kind: KindRef,
    value: &Bound<'_, PyAny>,
    position: usize,
) -> PyResult<Option<Py<PyAny>>> {
    if value.cast_exact::<Literal>().is_ok() || value.cast_exact::<Expr>().is_ok() {
        return Ok(None);
    }
    let (function, name, others) = {
        let table = OPERATORS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
        let functions = table.by_one_operand.get(&(operator as usize, kind.id(), position));
        let mut matching = functions.into_iter().flatten().filter(|(expected, _)| {
            plain_values_accepted(expected) && is_literal_type_of(expected, value)
        });
        let Some((expected, function)) = matching.next() else {
            return Ok(None);
        };
        let others: Vec<&str> = matching.map(|(expected, _)| expected.name()).collect();
        (function.clone_ref(py), expected.name(), others)
    };
    if others.is_empty() {
        return Ok(Some(function));
    }
    let mut names = others;
    names.push(name);
    names.sort_unstable();
    Err(PyTypeError::new_err(format!(
        "ambiguous {} operand {}: expected one of {}. Use literal_constant(value, kind)",
        operator.symbol(), describe(value), names.join(", ")
    )))
}

fn binary<'py>(
    left: &Bound<'py, Expr>,
    right: &Bound<'py, PyAny>,
    operator: Operator,
) -> PyResult<Bound<'py, PyAny>> {
    let py = left.py();
    let kind = left.get().kind_data();
    let function = match right.cast_exact::<Expr>() {
        Ok(right) => operator_for(py, operator, kind, right.get().kind_data().id()),
        Err(_) if has_a_handler(right) => return Ok(py.NotImplemented().into_bound(py)),
        Err(_) => operator_beside_a_value(py, operator, kind, right, 1)?,
    };
    match function.or_else(|| operator_for(py, operator, kind, kind.id())) {
        Some(function) => operate(py, &function, [left.clone().into_any(), right.clone()]),
        None => Ok(py.NotImplemented().into_bound(py)),
    }
}

fn reflected<'py>(
    right: &Bound<'py, Expr>,
    left: &Bound<'py, PyAny>,
    operator: Operator,
) -> PyResult<Bound<'py, PyAny>> {
    let py = right.py();
    if has_a_handler(left) {
        return Ok(py.NotImplemented().into_bound(py));
    }
    match operator_beside_a_value(py, operator, right.get().kind_data(), left, 0)? {
        Some(function) => operate(py, &function, [left.clone(), right.clone().into_any()]),
        None => Ok(py.NotImplemented().into_bound(py)),
    }
}

fn check_no_modulus(modulo: &Bound<'_, PyAny>, other: &Bound<'_, PyAny>) -> PyResult<()> {
    if modulo.is_none() || has_a_handler(other) {
        Ok(())
    } else {
        Err(PyTypeError::new_err("pow() with a modulus is not supported"))
    }
}

pub(crate) fn inequality<'py>(
    left: &Bound<'py, Expr>,
    right: &Bound<'py, PyAny>,
    op: CompareOp,
) -> PyResult<Bound<'py, PyAny>> {
    let operator = match op {
        CompareOp::Lt => Operator::Lt,
        CompareOp::Gt => Operator::Gt,
        CompareOp::Le => Operator::Le,
        CompareOp::Ge => Operator::Ge,
        CompareOp::Eq | CompareOp::Ne => return Ok(left.py().NotImplemented().into_bound(left.py())),
    };
    binary(left, right, operator)
}

fn takes_arguments(fixed: usize, more: bool) -> String {
    if more {
        format!("at least {fixed} arguments")
    } else {
        count(fixed, "argument")
    }
}

fn operand_kinds(py: Python<'_>, function: &Bound<'_, PyAny>, operands: usize, symbol: &str) -> PyResult<Vec<KindRef>> {
    let refused = |label: String, takes: String| {
        PyTypeError::new_err(format!(
            "{label} cannot be the {symbol} operator, which takes {}: it takes {takes}",
            count(operands, "operand")
        ))
    };
    if let Ok(function) = function.cast_exact::<FunctionMacro>() {
        let kinds = function.get().kinds();
        if kinds.len() != operands {
            return Err(refused(function.get().label(py), takes_arguments(kinds.len(), false)));
        }
        return Ok(kinds.to_vec());
    }
    let signature = function.cast_exact::<Expr>().ok().and_then(|expr| {
        expr.get().kind_data().signature().map(|signature| (expr, signature))
    });
    let Some((expr, signature)) = signature else {
        return Err(PyTypeError::new_err(format!(
            "set_operator expects an expression of a function kind or a function macro, got {}",
            describe(function)
        )));
    };
    let fixed = signature.fixed();
    if fixed > operands || (fixed < operands && !signature.has_run()) {
        let takes = takes_arguments(fixed, signature.has_run());
        return Err(refused(label(expr)?, takes));
    }
    Ok((0..operands).map(|position| signature.input_at(position)).collect())
}

#[pyfunction]
fn set_operator(py: Python<'_>, function: &Bound<'_, PyAny>, symbol: &str) -> PyResult<()> {
    let name = symbol;
    let Some(operator) = Operator::ALL.into_iter().find(|op| op.symbol() == symbol) else {
        return Err(PyValueError::new_err(format!("unknown operator {symbol:?}")));
    };
    let operands = if matches!(operator, Operator::Neg) { 1 } else { 2 };
    let kinds = operand_kinds(py, function, operands, name)?;
    let right = kinds.get(1).map_or(NO_RIGHT_OPERAND, |kind| kind.id());
    let mut table = OPERATORS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    if table.by_operands.contains_key(&(operator as usize, kinds[0].id(), right)) {
        let mut names = vec![kinds[0].name()];
        names.extend(kinds.get(1).filter(|kind| !same_kind(kind, kinds[0])).map(|kind| kind.name()));
        return Err(PyValueError::new_err(format!(
            "the {name} operator is already set for {}",
            names.join(" and ")
        )));
    }
    table.insert(py, operator, &kinds, function.as_unbound());
    Ok(())
}

#[pymethods]
impl Expr {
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
        check_no_modulus(modulo, other)?;
        binary(slf, other, Operator::Pow)
    }

    fn __rpow__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
        modulo: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        check_no_modulus(modulo, other)?;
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
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("_set_operator", wrap_pyfunction!(set_operator, m)?)
}
