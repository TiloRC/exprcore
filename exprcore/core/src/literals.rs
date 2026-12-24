use std::collections::HashMap;
use std::sync::{LazyLock, Mutex, PoisonError};

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::pyclass::CompareOp;
use pyo3::sync::MutexExt;
use pyo3::types::{PyTuple, PyType};

use crate::kinds::{expect_kind, kind_object, same_kind, Kind, KindRef};
use crate::support::{describe, is_same_value, mix};

#[pyclass(frozen, get_all, module = "exprcore")]
struct LiteralDeclaration {
    kind: Py<Kind>,
    value_type: Py<PyType>,
    convert: Option<Py<PyAny>>,
    print_literal: Option<Py<PyAny>>,
    literal_sort_key: Option<Py<PyAny>>,
    input_only: bool,
}

type LiteralDeclarations = HashMap<usize, Vec<Py<LiteralDeclaration>>>;

static LITERALS: LazyLock<Mutex<LiteralDeclarations>> = LazyLock::new(|| Mutex::new(HashMap::new()));

fn declaration_for(kind: KindRef, value: &Bound<'_, PyAny>) -> Option<Py<LiteralDeclaration>> {
    let py = value.py();
    let value_type = value.get_type();
    let table = LITERALS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    table.get(&kind.id())?.iter()
        .find(|d| d.get().value_type.is(&value_type))
        .map(|d| d.clone_ref(py))
}

pub(crate) fn ambiguous_literal_type(value: &Bound<'_, PyAny>) -> bool {
    let value_type = value.get_type();
    let table = LITERALS.lock_py_attached(value.py()).unwrap_or_else(PoisonError::into_inner);
    table.values().flatten().filter(|d| d.get().value_type.is(&value_type)).nth(1).is_some()
}

fn declarations_for(py: Python<'_>, kind: KindRef) -> Vec<Py<LiteralDeclaration>> {
    let table = LITERALS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    table.get(&kind.id()).into_iter().flatten().map(|d| d.clone_ref(py)).collect()
}

#[pyfunction]
fn literal_declarations<'py>(kind: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyTuple>> {
    let py = kind.py();
    PyTuple::new(py, declarations_for(py, expect_kind(kind)?))
}

#[pyfunction]
#[pyo3(signature = (value_type, *, kind, convert=None, print_literal=None, literal_sort_key=None, input_only=false))]
fn declare_literal(
    value_type: &Bound<'_, PyAny>,
    kind: &Bound<'_, PyAny>,
    convert: Option<Py<PyAny>>,
    print_literal: Option<Py<PyAny>>,
    literal_sort_key: Option<Py<PyAny>>,
    input_only: bool,
) -> PyResult<()> {
    let py = kind.py();
    let kind = expect_kind(kind)?;
    let name = kind.name();
    let Ok(value_type) = value_type.cast::<PyType>() else {
        return Err(PyTypeError::new_err(format!(
            "{name}: expected a literal type, got {}", describe(value_type)
        )));
    };
    for (hook, expected) in [
        (&convert, "convert must be a function from the input to the value of a literal"),
        (&print_literal, "print_literal must be a function from the value of a literal to a str"),
        (&literal_sort_key, "literal_sort_key must be a function of the value of a literal"),
    ] {
        if let Some(function) = hook {
            if !function.bind(py).is_callable() {
                return Err(PyTypeError::new_err(format!(
                    "{name}: {expected}, got {}", describe(function.bind(py))
                )));
            }
        }
    }
    if input_only && (convert.is_none() || print_literal.is_some() || literal_sort_key.is_some()) {
        return Err(PyValueError::new_err(format!(
            "{name}: input_only requires convert and takes neither print_literal nor literal_sort_key"
        )));
    }
    let declaration = Py::new(py, LiteralDeclaration {
        kind: kind_object(py, kind)?,
        value_type: value_type.clone().unbind(),
        convert,
        print_literal,
        literal_sort_key,
        input_only,
    })?;
    let mut table = LITERALS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    let declarations = table.entry(kind.id()).or_default();
    if declarations.iter().any(|d| d.get().value_type.is(value_type)) {
        drop(table);
        return Err(PyValueError::new_err(format!(
            "{name}: a literal declaration for {} already exists", value_type.name()?
        )));
    }
    declarations.push(declaration);
    Ok(())
}

pub(crate) fn is_literal_type_of(kind: KindRef, value: &Bound<'_, PyAny>) -> bool {
    declaration_for(kind, value).is_some()
}

pub(crate) fn literal_constant_arguments(kind: KindRef, value: &Bound<'_, PyAny>) -> Option<String> {
    match value.cast_exact::<Literal>() {
        Ok(literal) => same_kind(literal.get().kind, kind).then(|| describe(value)),
        Err(_) => is_literal_type_of(kind, value).then(|| format!("{}, {}", describe(value), kind.name())),
    }
}

pub(crate) fn printer_for(kind: KindRef, value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
    let py = value.py();
    declaration_for(kind, value)?.get().print_literal.as_ref().map(|function| function.clone_ref(py))
}

pub(crate) fn sort_key_for(kind: KindRef, value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
    let py = value.py();
    declaration_for(kind, value)?.get().literal_sort_key.as_ref().map(|function| function.clone_ref(py))
}

fn literal_type_names(py: Python<'_>, kind: KindRef, input_only: bool) -> PyResult<Vec<String>> {
    declarations_for(py, kind).iter()
        .filter(|d| d.get().input_only == input_only)
        .map(|d| Ok(d.get().value_type.bind(py).name()?.to_string()))
        .collect()
}

pub(crate) fn value_if_read<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = value.py();
    let Some(declaration) = declaration_for(kind, value) else {
        return Ok(None);
    };
    let Some(convert) = &declaration.get().convert else {
        return Ok(Some(value.clone()));
    };
    let converted = convert.bind(py).call1((value,))?;
    if declaration_for(kind, &converted).is_some_and(|d| !d.get().input_only) {
        return if declaration.get().input_only { value_if_read(kind, &converted) } else { Ok(Some(converted)) };
    }
    Err(PyTypeError::new_err(format!(
        "{}: convert turned {} into {}, which is not a declared literal of {}",
        kind.name(), describe(value), describe(&converted), kind.name()
    )))
}

pub(crate) fn value_read<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    if let Some(value) = value_if_read(kind, value)? {
        return Ok(value);
    }
    let py = value.py();
    let types = literal_type_names(py, kind, false)?;
    let mut accepted = Vec::new();
    if !types.is_empty() {
        accepted.push(format!("a literal of type {}", types.join(" or ")));
    }
    let converted_types = literal_type_names(py, kind, true)?;
    if !converted_types.is_empty() {
        accepted.push(format!("a value of type {} to convert", converted_types.join(" or ")));
    }
    let takes = if accepted.is_empty() { "no literals".to_string() } else { accepted.join(" or ") };
    Err(PyTypeError::new_err(format!(
        "{} takes {}, got {}: {}",
        kind.name(),
        takes,
        value.get_type().name()?,
        describe(value)
    )))
}

#[pyclass(frozen, module = "exprcore")]
pub(crate) struct Literal {
    kind: KindRef,
    value: Py<PyAny>,
}

impl Literal {
    #[inline]
    pub(crate) fn new(kind: KindRef, value: Py<PyAny>) -> Self {
        Literal { kind, value }
    }

    #[inline]
    pub(crate) fn kind_data(&self) -> KindRef {
        self.kind
    }

    #[inline]
    pub(crate) fn bound_value<'a, 'py>(&'a self, py: Python<'py>) -> &'a Bound<'py, PyAny> {
        self.value.bind(py)
    }
}

#[pymethods]
impl Literal {
    #[getter]
    fn kind(&self, py: Python<'_>) -> PyResult<Py<Kind>> {
        kind_object(py, self.kind)
    }

    #[getter]
    fn value(&self, py: Python<'_>) -> Py<PyAny> {
        self.value.clone_ref(py)
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        Ok(format!("{}({})", self.kind.name(), self.value.bind(py).repr()?))
    }

    fn __richcmp__(&self, other: &Bound<'_, PyAny>, op: CompareOp) -> PyResult<Py<PyAny>> {
        let py = other.py();
        let Ok(other) = other.cast_exact::<Literal>() else { return Ok(py.NotImplemented()) };
        let other = other.get();
        let equal = same_kind(self.kind, other.kind) && is_same_value(self.value.bind(py), other.value.bind(py))?;
        Ok(match op {
            CompareOp::Eq => equal.into_pyobject(py)?.to_owned().into_any().unbind(),
            CompareOp::Ne => (!equal).into_pyobject(py)?.to_owned().into_any().unbind(),
            _ => py.NotImplemented(),
        })
    }

    fn __hash__(&self, py: Python<'_>) -> PyResult<isize> {
        Ok([4, self.kind.id(), self.value.bind(py).hash()? as usize].into_iter().fold(0, mix) as isize)
    }
}

#[pymethods]
impl Kind {
    #[pyo3(signature = (value, *extra))]
    fn __call__<'py>(
        &self,
        value: &Bound<'py, PyAny>,
        extra: &Bound<'py, PyTuple>,
    ) -> PyResult<Literal> {
        if !extra.is_empty() {
            return Err(PyTypeError::new_err(format!(
                "{} takes 1 argument, the value of a literal, got {}",
                self.data().name(),
                extra.len() + 1
            )));
        }
        Ok(Literal::new(self.data(), value_read(self.data(), value)?.unbind()))
    }

    #[getter]
    fn literals<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        let types: Vec<_> = declarations_for(py, self.data()).iter()
            .filter(|d| !d.get().input_only)
            .map(|d| d.get().value_type.clone_ref(py))
            .collect();
        PyTuple::new(py, types)
    }
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Literal>()?;
    m.add_class::<LiteralDeclaration>()?;
    m.add_function(wrap_pyfunction!(declare_literal, m)?)?;
    m.add_function(wrap_pyfunction!(literal_declarations, m)?)
}
