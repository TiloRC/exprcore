use std::iter::successors;
use std::sync::OnceLock;

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::pyclass::CompareOp;
use pyo3::types::{PyTuple, PyType};
use pyo3::{PyTraverseError, PyVisit};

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

type Link = OnceLock<Box<Declared>>;

struct Declared {
    declaration: Py<LiteralDeclaration>,
    next: Link,
}

const BLOCKS: usize = usize::BITS as usize;

static FIRST_DECLARATIONS: [OnceLock<Box<[Link]>>; BLOCKS] = [const { OnceLock::new() }; BLOCKS];

fn block_and_offset(kind: KindRef) -> (usize, usize) {
    let place = kind.id() + 1;
    let block = place.ilog2() as usize;
    (block, place - (1 << block))
}

fn declarations_from(link: &'static Link) -> impl Iterator<Item = &'static Py<LiteralDeclaration>> {
    successors(link.get(), |declared| declared.next.get()).map(|declared| &declared.declaration)
}

fn declarations_for(kind: KindRef) -> impl Iterator<Item = &'static Py<LiteralDeclaration>> {
    let (block, offset) = block_and_offset(kind);
    FIRST_DECLARATIONS[block].get().into_iter().flat_map(move |links| declarations_from(&links[offset]))
}

fn declaration_for(kind: KindRef, value: &Bound<'_, PyAny>) -> Option<&'static LiteralDeclaration> {
    let value_type = value.get_type_ptr().cast();
    declarations_for(kind).map(Py::get).find(|d| d.value_type.as_ptr() == value_type)
}

fn add_declaration(kind: KindRef, declaration: Py<LiteralDeclaration>) -> bool {
    let (block, offset) = block_and_offset(kind);
    let links = FIRST_DECLARATIONS[block].get_or_init(|| (0..1usize << block).map(|_| Link::new()).collect());
    let mut link = &links[offset];
    let mut added = Box::new(Declared { declaration, next: Link::new() });
    while let Err(refused) = link.set(added) {
        let earlier = link.get().expect("a link that refuses a declaration holds an earlier one");
        if earlier.declaration.get().value_type.is(&refused.declaration.get().value_type) {
            return false;
        }
        added = refused;
        link = &earlier.next;
    }
    true
}

pub(crate) fn ambiguous_literal_type(value: &Bound<'_, PyAny>) -> bool {
    let value_type = value.get_type();
    FIRST_DECLARATIONS.iter().filter_map(OnceLock::get).flatten()
        .flat_map(declarations_from)
        .filter(|d| d.get().value_type.is(&value_type))
        .nth(1)
        .is_some()
}

#[pyfunction]
fn literal_declarations<'py>(kind: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyTuple>> {
    let py = kind.py();
    PyTuple::new(py, declarations_for(expect_kind(kind)?).collect::<Vec<_>>())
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
    if !add_declaration(kind, declaration) {
        return Err(PyValueError::new_err(format!(
            "{name}: a literal declaration for {} already exists", value_type.name()?
        )));
    }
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
    declaration_for(kind, value)?.print_literal.as_ref().map(|function| function.clone_ref(py))
}

pub(crate) fn sort_key_for(kind: KindRef, value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
    let py = value.py();
    declaration_for(kind, value)?.literal_sort_key.as_ref().map(|function| function.clone_ref(py))
}

fn literal_type_names(py: Python<'_>, kind: KindRef, input_only: bool) -> PyResult<Vec<String>> {
    declarations_for(kind).map(Py::get)
        .filter(|d| d.input_only == input_only)
        .map(|d| Ok(d.value_type.bind(py).name()?.to_string()))
        .collect()
}

pub(crate) fn value_if_read<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = value.py();
    let Some(declaration) = declaration_for(kind, value) else {
        return Ok(None);
    };
    let Some(convert) = &declaration.convert else {
        return Ok(Some(value.clone()));
    };
    let converted = convert.bind(py).call1((value,))?;
    if declaration_for(kind, &converted).is_some_and(|d| !d.input_only) {
        return if declaration.input_only { value_if_read(kind, &converted) } else { Ok(Some(converted)) };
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
    fn __traverse__(&self, visit: PyVisit<'_>) -> Result<(), PyTraverseError> {
        visit.call(&self.value)
    }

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
        let types: Vec<_> = declarations_for(self.data()).map(Py::get)
            .filter(|d| !d.input_only)
            .map(|d| &d.value_type)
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
