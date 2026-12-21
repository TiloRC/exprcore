use std::cell::{Cell, RefCell};
use std::cmp;
use std::collections::HashMap;
use std::hash::{BuildHasherDefault, Hasher};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{LazyLock, Mutex, OnceLock, PoisonError};

use pyo3::exceptions::{PyAttributeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::pyclass::CompareOp;
use pyo3::sync::{MutexExt, PyOnceLock};
use pyo3::types::{PySet, PyString, PyTuple, PyType};

struct KindData {
    id: usize,
    name: String,
    object: PyOnceLock<Py<Kind>>,
    family: Option<Py<KindFamily>>,
    params: Box<[KindRef]>,
    signature: Option<Signature>,
}

struct Signature {
    inputs: Box<[KindRef]>,
    run_element: Option<KindRef>,
    output: KindRef,
}

impl Signature {
    fn fixed(&self) -> usize {
        self.inputs.len() - usize::from(self.run_element.is_some())
    }
}

static MANY: PyOnceLock<Py<KindFamily>> = PyOnceLock::new();
static PROPERTIES: PyOnceLock<Py<PyAny>> = PyOnceLock::new();

fn run_element(py: Python<'_>, kind: KindRef) -> Option<KindRef> {
    let many = MANY.get(py)?;
    match &kind.family {
        Some(family) if family.is(many) => Some(kind.params[0]),
        _ => None,
    }
}

type KindRef = &'static KindData;

fn same_kind(a: KindRef, b: KindRef) -> bool {
    std::ptr::eq(a, b)
}

static KIND_COUNT: AtomicUsize = AtomicUsize::new(0);

/// Make the record for a new kind. It is never freed.
fn new_kind_data(
    name: String,
    family: Option<Py<KindFamily>>,
    params: Box<[KindRef]>,
    signature: Option<Signature>,
) -> KindRef {
    Box::leak(Box::new(KindData {
        id: KIND_COUNT.fetch_add(1, Ordering::Relaxed),
        name,
        object: PyOnceLock::new(),
        family,
        params,
        signature,
    }))
}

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
    table.get(&kind.id)?.iter()
        .find(|d| d.get().value_type.is(&value_type))
        .map(|d| d.clone_ref(py))
}

fn ambiguous_literal_type(value: &Bound<'_, PyAny>) -> bool {
    let value_type = value.get_type();
    let table = LITERALS.lock_py_attached(value.py()).unwrap_or_else(PoisonError::into_inner);
    table.values().flatten().filter(|d| d.get().value_type.is(&value_type)).nth(1).is_some()
}

fn declarations_for(py: Python<'_>, kind: KindRef) -> Vec<Py<LiteralDeclaration>> {
    let table = LITERALS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    table.get(&kind.id).into_iter().flatten().map(|d| d.clone_ref(py)).collect()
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
    let name = &kind.name;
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
    let declarations = table.entry(kind.id).or_default();
    if declarations.iter().any(|d| d.get().value_type.is(value_type)) {
        drop(table);
        return Err(PyValueError::new_err(format!(
            "{name}: a literal declaration for {} already exists", value_type.name()?
        )));
    }
    declarations.push(declaration);
    Ok(())
}

fn literal_type_names(py: Python<'_>, kind: KindRef, input_only: bool) -> PyResult<Vec<String>> {
    declarations_for(py, kind).iter()
        .filter(|d| d.get().input_only == input_only)
        .map(|d| Ok(d.get().value_type.bind(py).name()?.to_string()))
        .collect()
}

fn literal_constant_of<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, Expr>> {
    new_expr(value.py(), kind, Form::Literal { value: value.clone().unbind() })
}

fn value_if_read<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
    let py = value.py();
    let Some(declaration) = declaration_for(kind, value) else {
        return Ok(None);
    };
    let Some(convert) = &declaration.get().convert else {
        return Ok(Some(value.clone()));
    };
    let converted = convert.bind(py).call1((value,))?;
    if declaration_for(kind, &converted).is_some_and(|d| !d.get().input_only) {
        return Ok(Some(converted));
    }
    Err(PyTypeError::new_err(format!(
        "{}: convert turned {} into {}, which is not a declared literal of {}",
        kind.name, describe(value), describe(&converted), kind.name
    )))
}

fn value_read<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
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
        kind.name,
        takes,
        value.get_type().name()?,
        describe(value)
    )))
}

fn kind_object(py: Python<'_>, data: KindRef) -> PyResult<Py<Kind>> {
    let object = data.object.get_or_try_init(py, || Py::new(py, Kind { data }))?;
    Ok(object.clone_ref(py))
}

fn kind_tuple<'py>(py: Python<'py>, kinds: &[KindRef]) -> PyResult<Bound<'py, PyTuple>> {
    let mut objects = Vec::with_capacity(kinds.len());
    for &kind in kinds {
        objects.push(kind_object(py, kind)?);
    }
    PyTuple::new(py, objects)
}

#[pyclass(frozen, module = "exprcore")]
struct Kind {
    data: KindRef,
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
                self.data.name,
                extra.len() + 1
            )));
        }
        Ok(Literal { kind: self.data, value: value_read(self.data, value)?.unbind() })
    }

    #[getter]
    fn name(&self) -> &str {
        &self.data.name
    }

    fn __repr__(&self) -> &str {
        &self.data.name
    }

    #[getter]
    fn family(&self, py: Python<'_>) -> Option<Py<KindFamily>> {
        self.data.family.as_ref().map(|family| family.clone_ref(py))
    }

    #[getter]
    fn params<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        kind_tuple(py, &self.data.params)
    }

    #[getter]
    fn inputs<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyTuple>>> {
        self.data.signature.as_ref().map(|sig| kind_tuple(py, &sig.inputs)).transpose()
    }

    #[getter]
    fn output(&self, py: Python<'_>) -> PyResult<Option<Py<Kind>>> {
        self.data.signature.as_ref().map(|sig| kind_object(py, sig.output)).transpose()
    }

    #[getter]
    fn literals<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        let types: Vec<_> = declarations_for(py, self.data).iter()
            .filter(|d| !d.get().input_only)
            .map(|d| d.get().value_type.clone_ref(py))
            .collect();
        PyTuple::new(py, types)
    }
}

#[pyclass(frozen, module = "exprcore")]
struct Literal {
    kind: KindRef,
    value: Py<PyAny>,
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
        Ok(format!("{}({})", self.kind.name, self.value.bind(py).repr()?))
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
        Ok([4, self.kind.id, self.value.bind(py).hash()? as usize].into_iter().fold(0, mix) as isize)
    }
}

#[pyfunction]
#[pyo3(signature = (value, kind=None))]
fn literal_constant<'py>(value: &Bound<'py, PyAny>, kind: Option<&Bound<'py, PyAny>>) -> PyResult<Bound<'py, Expr>> {
    let py = value.py();
    let kind = kind.map(expect_kind).transpose()?;
    match (value.cast_exact::<Literal>(), kind) {
        (Ok(literal), Some(kind)) if !same_kind(literal.get().kind, kind) => Err(PyTypeError::new_err(format!(
            "literal_constant expects a literal of {}, got {}",
            kind.name,
            describe(value)
        ))),
        (Ok(literal), _) => literal_constant_of(literal.get().kind, literal.get().value.bind(py)),
        (Err(_), Some(kind)) => literal_constant_of(kind, &value_read(kind, value)?),
        (Err(_), None) if ambiguous_literal_type(value) => Err(PyTypeError::new_err(format!(
            "literal_constant: ambiguous kind for {}. Use literal_constant(value, kind)",
            describe(value)
        ))),
        (Err(_), None) => Err(PyTypeError::new_err(format!(
            "literal_constant expects a literal, or a value and a kind, got {}",
            describe(value)
        ))),
    }
}

#[pyfunction]
fn declare_kind(py: Python<'_>, name: String) -> PyResult<Py<Kind>> {
    kind_object(py, new_kind_data(name, None, Box::new([]), None))
}

static FUNCTION_KINDS: LazyLock<Mutex<HashMap<Box<[usize]>, KindRef>>> =
    LazyLock::new(|| Mutex::new(HashMap::new()));

fn function_kind_name(inputs: &[KindRef], output: KindRef) -> String {
    let names: Vec<&str> = inputs.iter().map(|kind| kind.name.as_str()).collect();
    let inputs = match names.len() {
        1 => format!("({},)", names[0]),
        _ => format!("({})", names.join(", ")),
    };
    format!("FunctionKind({inputs}, {})", output.name)
}

fn function_kind(py: Python<'_>, inputs: &[KindRef], output: KindRef) -> PyResult<KindRef> {
    if run_element(py, output).is_some() {
        return Err(PyTypeError::new_err(format!(
            "a function cannot return a run, got {}",
            output.name
        )));
    }
    let mut run = None;
    for (position, &input) in inputs.iter().enumerate() {
        let Some(element) = run_element(py, input) else { continue };
        if position + 1 != inputs.len() {
            return Err(PyTypeError::new_err(format!(
                "a run can only be the last input, got {} at position {}",
                input.name, position
            )));
        }
        if run_element(py, element).is_some() {
            return Err(PyTypeError::new_err(format!(
                "{} is a run of runs, which is not supported",
                input.name
            )));
        }
        run = Some(element);
    }
    let mut key = Vec::with_capacity(inputs.len() + 1);
    key.push(output.id);
    key.extend(inputs.iter().map(|kind| kind.id));
    let data = {
        // No Python code runs while the table is locked, so the lock cannot
        // be asked for again by this thread before it is released.
        let mut table = FUNCTION_KINDS
            .lock_py_attached(py)
            .unwrap_or_else(PoisonError::into_inner);
        match table.get(key.as_slice()) {
            Some(&data) => data,
            None => {
                let data = new_kind_data(
                    function_kind_name(inputs, output),
                    None,
                    Box::new([]),
                    Some(Signature { inputs: inputs.into(), run_element: run, output }),
                );
                table.insert(key.into_boxed_slice(), data);
                data
            }
        }
    };
    // Made outside the lock, since allocating a Python object can run
    // Python code.
    data.object.get_or_try_init(py, || Py::new(py, Kind { data }))?;
    Ok(data)
}

#[pyfunction(name = "FunctionKind")]
fn function_kind_py(
    py: Python<'_>,
    inputs: &Bound<'_, PyAny>,
    output: &Bound<'_, PyAny>,
) -> PyResult<Py<Kind>> {
    let Ok(inputs) = inputs.cast_exact::<PyTuple>() else {
        return Err(PyTypeError::new_err(format!(
            "FunctionKind: inputs must be a tuple of kinds, got {}",
            describe(inputs)
        )));
    };
    let mut kinds = Vec::with_capacity(inputs.len());
    for input in inputs.iter() {
        kinds.push(expect_kind(&input)?);
    }
    let output = expect_kind(output)?;
    kind_object(py, function_kind(py, &kinds, output)?)
}

#[pyclass(frozen, module = "exprcore")]
struct KindFamily {
    name: String,
    params: Option<usize>,
    instances: Mutex<HashMap<Box<[usize]>, KindRef>>,
}

fn count(n: usize, what: &str) -> String {
    if n == 1 {
        format!("1 {what}")
    } else {
        format!("{n} {what}s")
    }
}

#[pymethods]
impl KindFamily {
    #[pyo3(signature = (*params))]
    fn __call__(slf: &Bound<'_, Self>, params: &Bound<'_, PyTuple>) -> PyResult<Py<Kind>> {
        let py = slf.py();
        let family = slf.get();
        let given = params.len();
        let expected = match family.params {
            Some(n) if given != n => Some(count(n, "parameter")),
            None if given == 0 => Some(format!("at least {}", count(1, "parameter"))),
            _ => None,
        };
        if let Some(expected) = expected {
            return Err(PyTypeError::new_err(format!(
                "{} takes {}, got {}",
                family.name, expected, given
            )));
        }
        let mut kinds = Vec::with_capacity(given);
        for param in params.iter() {
            kinds.push(expect_kind(&param)?);
        }
        let key: Box<[usize]> = kinds.iter().map(|kind| kind.id).collect();
        let data = {
            // No Python code runs while the table is locked, so the lock
            // cannot be asked for again by this thread before it is released.
            let mut instances = family
                .instances
                .lock_py_attached(py)
                .unwrap_or_else(PoisonError::into_inner);
            *instances.entry(key).or_insert_with(|| {
                let names: Vec<&str> = kinds.iter().map(|kind| kind.name.as_str()).collect();
                new_kind_data(
                    format!("{}({})", family.name, names.join(", ")),
                    Some(slf.clone().unbind()),
                    kinds.into_boxed_slice(),
                    None,
                )
            })
        };
        kind_object(py, data)
    }

    #[getter]
    fn name(&self) -> &str {
        &self.name
    }

    #[getter]
    fn params(&self) -> Option<usize> {
        self.params
    }

    fn __repr__(&self) -> String {
        format!("<kind family {}>", self.name)
    }
}

#[pyfunction]
#[pyo3(signature = (name, params=None))]
fn declare_kind_family(name: String, params: Option<isize>) -> PyResult<KindFamily> {
    let params = match params {
        None => None,
        Some(n) if n >= 1 => Some(n as usize),
        Some(n) => {
            return Err(PyValueError::new_err(format!(
                "{name}: params must be at least 1, got {n}"
            )));
        }
    };
    Ok(KindFamily { name, params, instances: Mutex::new(HashMap::new()) })
}

fn describe(obj: &Bound<'_, PyAny>) -> String {
    match obj.repr() {
        Ok(text) => text.to_string(),
        Err(_) => "an object whose repr failed".to_string(),
    }
}

fn expect_kind(obj: &Bound<'_, PyAny>) -> PyResult<KindRef> {
    match obj.cast_exact::<Kind>() {
        Ok(kind) => Ok(kind.get().data),
        Err(_) => Err(PyTypeError::new_err(format!(
            "expected a kind, got {}",
            describe(obj)
        ))),
    }
}

#[pyclass(frozen, module = "exprcore", name = "Symbol")]
struct SymbolMarker {
    kind: KindRef,
}

#[pymethods]
impl SymbolMarker {
    #[new]
    fn new(kind: &Bound<'_, PyAny>) -> PyResult<Self> {
        Ok(SymbolMarker { kind: expect_kind(kind)? })
    }

    #[getter]
    fn kind(&self, py: Python<'_>) -> PyResult<Py<Kind>> {
        kind_object(py, self.kind)
    }

    fn __repr__(&self) -> String {
        format!("Symbol({})", self.kind.name)
    }
}

#[pyclass(frozen, module = "exprcore")]
struct Expr {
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

impl Expr {
    fn plain_name(&self) -> Option<&Py<PyString>> {
        match &self.form {
            Form::Symbol { name } | Form::Declared { name, .. } => Some(name),
            _ => None,
        }
    }

    fn label(&self, py: Python<'_>) -> PyResult<String> {
        match self.plain_name() {
            Some(name) => Ok(name.bind(py).to_string()),
            None => expr_repr(py, self),
        }
    }
}

fn is_same_value(x: &Bound<'_, PyAny>, y: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(x.get_type().is(&y.get_type()) && x.eq(y)?)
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

fn different_kinds_are_not_ordered(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyErr {
    PyTypeError::new_err(format!(
        "{} of kind {} and {} of kind {} have different kinds and are not ordered",
        describe(a),
        a.get().kind.name,
        describe(b),
        b.get().kind.name
    ))
}

fn compare_names(a: &Bound<'_, PyString>, b: &Bound<'_, PyString>) -> PyResult<cmp::Ordering> {
    Ok(a.to_cow()?.cmp(&b.to_cow()?))
}

fn literal_order_key<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<(Bound<'py, PyAny>, bool)> {
    let declaration = declaration_for(kind, value);
    match declaration.as_ref().and_then(|d| d.get().literal_sort_key.as_ref()) {
        Some(key) => Ok((key.bind(value.py()).call1((value,))?, true)),
        None => Ok((value.clone(), false)),
    }
}

fn compare_literals(
    kind: KindRef,
    x: &Bound<'_, PyAny>,
    y: &Bound<'_, PyAny>,
) -> PyResult<cmp::Ordering> {
    let py = x.py();
    if is_same_value(x, y)? {
        return Ok(cmp::Ordering::Equal);
    }
    let (x_key, x_has_key) = literal_order_key(kind, x)?;
    let (y_key, y_has_key) = literal_order_key(kind, y)?;
    let not_ordered = |cause: Option<PyErr>| {
        let (name, literals) = (&kind.name, format!("its literals {} and {}", describe(x), describe(y)));
        let error = PyValueError::new_err(if x_has_key || y_has_key {
            format!("{name}: literal_sort_key does not order {literals}")
        } else {
            format!("{name}: {literals} are not ordered by <, so declare literal_sort_key")
        });
        error.set_cause(py, cause);
        error
    };
    match (x_key.lt(&y_key), y_key.lt(&x_key)) {
        (Ok(true), Ok(false)) => Ok(cmp::Ordering::Less),
        (Ok(false), Ok(true)) => Ok(cmp::Ordering::Greater),
        (Ok(_), Ok(_)) => Err(not_ordered(None)),
        (Err(error), _) | (_, Err(error)) => Err(not_ordered(Some(error))),
    }
}

fn form_rank(form: &Form) -> u8 {
    match form {
        Form::Literal { .. } => 0,
        Form::Declared { .. } => 1,
        Form::Symbol { .. } => 2,
        Form::Apply { .. } => 3,
    }
}

fn compare_without_checking_depth<'py>(
    a: &Bound<'py, Expr>,
    b: &Bound<'py, Expr>,
) -> PyResult<cmp::Ordering> {
    let py = a.py();
    if a.is(b) {
        return Ok(cmp::Ordering::Equal);
    }
    if a.get().is_ground != b.get().is_ground {
        return Ok(b.get().is_ground.cmp(&a.get().is_ground));
    }
    Ok(match (&a.get().form, &b.get().form) {
        (Form::Literal { value: x }, Form::Literal { value: y }) => {
            compare_literals(a.get().kind, x.bind(py), y.bind(py))?
        }
        (
            Form::Declared { name: x, declared_before: m, .. },
            Form::Declared { name: y, declared_before: n, .. },
        ) => compare_names(x.bind(py), y.bind(py))?.then(m.cmp(n)),
        (Form::Symbol { name: x }, Form::Symbol { name: y }) => {
            let by_name = compare_names(x.bind(py), y.bind(py))?;
            if by_name.is_eq() && !same_kind(a.get().kind, b.get().kind) {
                return Err(different_kinds_are_not_ordered(a, b));
            }
            by_name
        }
        (Form::Apply { head: h1, args: a1 }, Form::Apply { head: h2, args: a2 }) => {
            let (a1, a2) = (a1.bind(py), a2.bind(py));
            let mut ordering = compare_expressions(h1.bind(py), h2.bind(py))?;
            for (x, y) in a1.iter().zip(a2.iter()) {
                if ordering.is_eq() {
                    ordering = compare_expressions(&x.cast_into()?, &y.cast_into()?)?;
                }
            }
            ordering.then(a1.len().cmp(&a2.len()))
        }
        (x, y) => form_rank(x).cmp(&form_rank(y)),
    })
}

fn compare_expressions<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<cmp::Ordering> {
    if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while comparing expressions".as_ptr()) } != 0 {
        return Err(PyErr::fetch(a.py()));
    }
    let ordering = compare_without_checking_depth(a, b);
    unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
    ordering
}

#[pyfunction(name = "_compare_expressions")]
fn compare_expressions_py(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyResult<i8> {
    if !same_kind(a.get().kind, b.get().kind) {
        return Err(different_kinds_are_not_ordered(a, b));
    }
    Ok(compare_expressions(a, b)? as i8)
}

fn mix(hash: u64, part: usize) -> u64 {
    const MULTIPLIER: u64 = 0x9E37_79B9_7F4A_7C15;
    let hash = (hash ^ part as u64).wrapping_mul(MULTIPLIER);
    hash ^ (hash >> 32)
}

static DECLARED_COUNT: AtomicUsize = AtomicUsize::new(0);

fn form_hash(py: Python<'_>, kind: KindRef, form: &Form) -> Option<isize> {
    let parts = match form {
        Form::Symbol { name } => [0, kind.id, name.bind(py).hash().ok()? as usize],
        Form::Declared { declared_before, .. } => [1, kind.id, *declared_before],
        Form::Literal { value } => [3, kind.id, value.bind(py).hash().ok()? as usize],
        Form::Apply { .. } => unreachable!("apply computes the hash of an application"),
    };
    Some(parts.into_iter().fold(0, mix) as isize)
}

fn new_expr(py: Python<'_>, kind: KindRef, form: Form) -> PyResult<Bound<'_, Expr>> {
    let hash = form_hash(py, kind, &form);
    let is_ground = !matches!(form, Form::Symbol { .. });
    Bound::new(py, Expr { kind, hash, is_ground, form })
}

const KIND_ID_BLOCKS: usize = usize::BITS as usize;

static PLAIN_VALUES_ACCEPTED: [OnceLock<Box<[AtomicBool]>>; KIND_ID_BLOCKS] =
    [const { OnceLock::new() }; KIND_ID_BLOCKS];

fn block_and_offset(kind: KindRef) -> (usize, usize) {
    let place = kind.id + 1;
    let block = place.ilog2() as usize;
    (block, place - (1 << block))
}

fn plain_values_accepted(kind: KindRef) -> bool {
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

fn literal_constant_for_plain_value<'py>(
    kind: KindRef,
    value: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, Expr>>> {
    if !plain_values_accepted(kind) || value.cast_exact::<Literal>().is_ok() {
        return Ok(None);
    }
    match value_if_read(kind, value)? {
        Some(value) => literal_constant_of(kind, &value).map(Some),
        None => Ok(None),
    }
}

enum Piece<'py> {
    Text(&'static str),
    Expr(Bound<'py, Expr>),
}

fn literal_repr(kind: KindRef, value: &Bound<'_, PyAny>) -> PyResult<String> {
    let py = value.py();
    let declaration = declaration_for(kind, value);
    let Some(function) = declaration.as_ref().and_then(|d| d.get().print_literal.as_ref()) else {
        return Ok(value.repr()?.to_cow()?.into_owned());
    };
    let text = function.bind(py).call1((value,))?;
    match text.cast_exact::<PyString>() {
        Ok(text) => Ok(text.to_cow()?.into_owned()),
        Err(_) => Err(PyTypeError::new_err(format!(
            "{}: print_literal turned {} into {}, which is not a str",
            kind.name,
            describe(value),
            describe(&text)
        ))),
    }
}

fn expr_repr(py: Python<'_>, root: &Expr) -> PyResult<String> {
    let mut text = String::new();
    let mut pending = Vec::new();
    let mut next = Some(root);
    let mut held;
    loop {
        if let Some(e) = next.take() {
            match &e.form {
                Form::Symbol { name } | Form::Declared { name, .. } => {
                    text.push_str(&name.bind(py).to_cow()?)
                }
                Form::Literal { value } => text.push_str(&literal_repr(e.kind, value.bind(py))?),
                Form::Apply { head, args } => {
                    let args = args.bind(py);
                    if !(args.is_empty() && head.get().plain_name().is_some()) {
                        pending.push(Piece::Text(")"));
                        for (position, arg) in args.iter().enumerate().rev() {
                            pending.push(Piece::Expr(arg.cast_into()?));
                            if position > 0 {
                                pending.push(Piece::Text(", "));
                            }
                        }
                        pending.push(Piece::Text("("));
                    }
                    pending.push(Piece::Expr(head.bind(py).clone()));
                }
            }
        }
        match pending.pop() {
            Some(Piece::Text(piece)) => text.push_str(piece),
            Some(Piece::Expr(e)) => {
                held = e;
                next = Some(held.get());
            }
            None => return Ok(text),
        }
    }
}

fn wrong_kind(py: Python<'_>, head: &Expr, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    match head.label(py) {
        Ok(label) => wrong_kind_for(&label, expected, arg),
        Err(error) => error,
    }
}

fn wrong_kind_for(label: &str, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    let text = (|| -> PyResult<String> {
        let got = match arg.cast_exact::<Expr>() {
            Ok(expr) => expr.get().kind.name.clone(),
            Err(_) => arg.get_type().name()?.to_string(),
        };
        let written = match arg.cast_exact::<Literal>() {
            Ok(literal) if same_kind(literal.get().kind, expected) => Some(describe(arg)),
            Err(_) if arg.cast_exact::<Expr>().is_err() && declaration_for(expected, arg).is_some() => {
                Some(format!("{}, {}", describe(arg), expected.name))
            }
            _ => None,
        };
        let hint = written.map_or(String::new(), |written| {
            format!("; literal_constant({written}) is the expression that holds it")
        });
        Ok(format!(
            "{} expects {}, got {}: {}{}",
            label,
            expected.name,
            got,
            arg.repr()?,
            hint
        ))
    })();
    match text {
        Ok(text) => PyTypeError::new_err(text),
        Err(error) => error,
    }
}

fn check_symbols(
    py: Python<'_>,
    head: &Expr,
    inputs: &[KindRef],
    symbols: &[bool],
    args: &Bound<'_, PyTuple>,
) -> PyResult<()> {
    for (position, &only_symbol) in symbols.iter().enumerate() {
        if !only_symbol {
            continue;
        }
        let arg = args.get_borrowed_item(position)?;
        if !arg.cast_exact::<Expr>().is_ok_and(|arg| arg.get().is_symbol()) {
            let kind = &inputs[position].name;
            return Err(PyTypeError::new_err(format!(
                "{} expects a {} symbol, got {}: {}",
                head.label(py)?,
                kind,
                kind,
                arg.repr()?
            )));
        }
    }
    Ok(())
}

fn apply<'py>(head: &Bound<'py, Expr>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
    let py = args.py();
    let expr = head.get();
    let Some(sig) = &expr.kind.signature else {
        return Err(PyTypeError::new_err(format!(
            "{} is of kind {}, which is not a function kind, so it cannot be called",
            expr.label(py)?,
            expr.kind.name
        )));
    };
    let fixed = sig.fixed();
    let given = args.len();
    if given < fixed || (sig.run_element.is_none() && given > fixed) {
        let expected = if sig.run_element.is_some() {
            format!("at least {}", fixed)
        } else {
            fixed.to_string()
        };
        return Err(PyTypeError::new_err(format!(
            "{} takes {} arguments, got {}",
            expr.label(py)?,
            expected,
            given
        )));
    }
    let mut converted: Option<Vec<Bound<'py, PyAny>>> = None;
    let mut hash = expr.hash.map(|head_hash| mix(mix(0, 2), head_hash as usize));
    let mut is_ground = expr.is_ground;
    for (position, arg) in args.iter_borrowed().enumerate() {
        let expected = match sig.run_element {
            Some(element) if position >= fixed => element,
            _ => sig.inputs[position],
        };
        match arg.cast_exact::<Expr>() {
            Ok(expr_arg) if same_kind(expr_arg.get().kind, expected) => {
                hash = hash.zip(expr_arg.get().hash).map(|(h, a)| mix(h, a as usize));
                is_ground &= expr_arg.get().is_ground;
                if let Some(converted) = converted.as_mut() {
                    converted.push(arg.to_owned());
                }
            }
            Ok(_) => return Err(wrong_kind(py, expr, expected, &arg)),
            Err(_) => {
                let Some(node) = literal_constant_for_plain_value(expected, &arg)? else {
                    return Err(wrong_kind(py, expr, expected, &arg));
                };
                hash = hash.zip(node.get().hash).map(|(h, a)| mix(h, a as usize));
                converted
                    .get_or_insert_with(|| args.iter().take(position).collect())
                    .push(node.into_any());
            }
        }
    }
    let args = match converted {
        Some(converted) => PyTuple::new(py, converted)?,
        None => args.clone(),
    };
    if let Form::Declared { symbols: Some(symbols), .. } = &expr.form {
        check_symbols(py, expr, &sig.inputs, symbols, &args)?;
    }
    Bound::new(
        py,
        Expr {
            kind: sig.output,
            hash: hash.map(|h| h as isize),
            is_ground,
            form: Form::Apply { head: head.clone().unbind(), args: args.unbind() },
        },
    )
}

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

type Operators = HashMap<(usize, usize, usize), Py<PyAny>, BuildHasherDefault<KindIdsHasher>>;

static OPERATORS: LazyLock<Mutex<Operators>> = LazyLock::new(|| Mutex::new(Operators::default()));

fn operator_for(py: Python<'_>, operator: Operator, left: KindRef, right: usize) -> Option<Py<PyAny>> {
    let table = OPERATORS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    table.get(&(operator as usize, left.id, right)).map(|function| function.clone_ref(py))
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
    let candidates: Vec<Py<PyAny>> = {
        let table = OPERATORS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
        table
            .iter()
            .filter(|((symbol, left, right), _)| {
                *symbol == operator as usize && [*right, *left][position] == kind.id
            })
            .map(|(_, function)| function.clone_ref(py))
            .collect()
    };
    let mut found = None;
    let mut names = Vec::new();
    for function in candidates {
        let expected = operand_kinds(py, function.bind(py), 2, operator.symbol())?[position];
        if plain_values_accepted(expected) && declaration_for(expected, value).is_some() {
            names.push(expected.name.as_str());
            found = Some(function);
        }
    }
    if names.len() > 1 {
        names.sort_unstable();
        return Err(PyTypeError::new_err(format!(
            "ambiguous {} operand {}: expected one of {}. Use literal_constant(value, kind)",
            operator.symbol(), describe(value), names.join(", ")
        )));
    }
    Ok(found)
}

fn binary<'py>(
    left: &Bound<'py, Expr>,
    right: &Bound<'py, PyAny>,
    operator: Operator,
) -> PyResult<Bound<'py, PyAny>> {
    let py = left.py();
    let kind = left.get().kind;
    let function = match right.cast_exact::<Expr>() {
        Ok(right) => operator_for(py, operator, kind, right.get().kind.id),
        Err(_) => operator_beside_a_value(py, operator, kind, right, 1)?,
    };
    match function.or_else(|| operator_for(py, operator, kind, kind.id)) {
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
    match operator_beside_a_value(py, operator, right.get().kind, left, 0)? {
        Some(function) => operate(py, &function, [left.clone(), right.clone().into_any()]),
        None => Ok(py.NotImplemented().into_bound(py)),
    }
}

fn check_no_modulus(modulo: &Bound<'_, PyAny>) -> PyResult<()> {
    if modulo.is_none() {
        Ok(())
    } else {
        Err(PyTypeError::new_err("pow() with a modulus is not supported"))
    }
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
    fn is_symbol(&self) -> bool {
        matches!(self.form, Form::Symbol { .. })
    }

    #[getter]
    fn is_literal_constant(&self) -> bool {
        matches!(self.form, Form::Literal { .. })
    }

    #[getter]
    fn is_declared_constant(&self) -> bool {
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

    /// Whether the expression is ground: it contains no symbols, not even ones bound by a Lambda.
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
        if let (Some(_), Some(properties)) = (&this.kind.signature, PROPERTIES.get(py)) {
            if name == "properties" {
                return Ok(properties.bind(py).call1((slf,))?.unbind());
            }
        }
        Err(PyAttributeError::new_err(format!(
            "'Expr' object has no attribute '{name}'"
        )))
    }
}

#[pyfunction]
#[pyo3(signature = (name, *parameters, returns, names=None))]
fn declare_function<'py>(
    py: Python<'py>,
    name: Py<PyString>,
    parameters: &Bound<'py, PyTuple>,
    returns: &Bound<'py, PyAny>,
    names: Option<Py<PyTuple>>,
) -> PyResult<Bound<'py, Expr>> {
    let returns = match returns.cast_exact::<Kind>() {
        Ok(kind) => kind.get().data,
        Err(_) => {
            return Err(PyValueError::new_err(format!(
                "returns must be a kind, got {}",
                describe(returns)
            )));
        }
    };
    let mut kinds = Vec::with_capacity(parameters.len());
    let mut symbols = Vec::with_capacity(parameters.len());
    let mut parameter_names = Vec::new();
    for param in parameters.iter() {
        if let Ok(expr) = param.cast_exact::<Expr>() {
            if let Form::Symbol { name } = &expr.get().form {
                parameter_names.push(name.clone_ref(py));
                kinds.push(expr.get().kind);
                symbols.push(false);
                continue;
            }
        }
        match param.cast_exact::<SymbolMarker>() {
            Ok(marker) => {
                let kind = marker.get().kind;
                if run_element(py, kind).is_some() {
                    return Err(PyTypeError::new_err(format!(
                        "{}: a run cannot be marked {}",
                        name.bind(py),
                        describe(marker.as_any())
                    )));
                }
                kinds.push(kind);
                symbols.push(true);
            }
            Err(_) => {
                kinds.push(expect_kind(&param)?);
                symbols.push(false);
            }
        }
    }
    let symbols = symbols.contains(&true).then(|| symbols.into_boxed_slice());
    let names = if parameter_names.is_empty() {
        names
    } else {
        if parameter_names.len() != parameters.len() {
            return Err(PyTypeError::new_err(format!(
                "either every parameter of {} is a symbol or none is, got {}",
                name.bind(py),
                describe(parameters.as_any())
            )));
        }
        if names.is_some() {
            return Err(PyTypeError::new_err("names cannot be given with symbol parameters"));
        }
        Some(PyTuple::new(py, parameter_names)?.unbind())
    };
    let names = match names {
        Some(names) if names.bind(py).len() > kinds.len() => {
            return Err(PyValueError::new_err(format!(
                "{}: more names than declared arguments",
                name.bind(py)
            )));
        }
        Some(names) if names.bind(py).is_empty() => None,
        Some(names) => {
            let seen = PySet::empty(py)?;
            for parameter in names.bind(py).iter() {
                let parameter = parameter.cast::<PyString>()?;
                if seen.contains(parameter)? {
                    return Err(PyValueError::new_err(format!(
                        "{} has two parameters named {parameter}",
                        name.bind(py)
                    )));
                }
                seen.add(parameter)?;
            }
            Some(names)
        }
        None => None,
    };
    let kind = function_kind(py, &kinds, returns)?;
    let declared_before = DECLARED_COUNT.fetch_add(1, Ordering::Relaxed);
    new_expr(py, kind, Form::Declared { name, declared_before, names, symbols })
}

#[pyfunction]
fn declare_constant<'py>(
    py: Python<'py>,
    name: Py<PyString>,
    kind: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, Expr>> {
    let kind = expect_kind(kind)?;
    let declared_before = DECLARED_COUNT.fetch_add(1, Ordering::Relaxed);
    new_expr(py, kind, Form::Declared { name, declared_before, names: None, symbols: None })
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
        let kinds = &function.get().kinds;
        if kinds.len() != operands {
            return Err(refused(function.get().name.bind(py).to_string(), takes_arguments(kinds.len(), false)));
        }
        return Ok(kinds.to_vec());
    }
    let signature = function.cast_exact::<Expr>().ok().and_then(|expr| {
        expr.get().kind.signature.as_ref().map(|signature| (expr, signature))
    });
    let Some((expr, signature)) = signature else {
        return Err(PyTypeError::new_err(format!(
            "set_operator expects an expression of a function kind or a function macro, got {}",
            describe(function)
        )));
    };
    let fixed = signature.fixed();
    if fixed > operands || (fixed < operands && signature.run_element.is_none()) {
        let takes = takes_arguments(fixed, signature.run_element.is_some());
        return Err(refused(expr.get().label(py)?, takes));
    }
    Ok((0..operands)
        .map(|position| match signature.run_element {
            Some(element) if position >= fixed => element,
            _ => signature.inputs[position],
        })
        .collect())
}

#[pyfunction]
fn set_operator(py: Python<'_>, function: &Bound<'_, PyAny>, symbol: &str) -> PyResult<()> {
    let name = symbol;
    let Some(operator) = Operator::ALL.into_iter().find(|op| op.symbol() == symbol) else {
        return Err(PyValueError::new_err(format!("unknown operator {symbol:?}")));
    };
    let operands = if matches!(operator, Operator::Neg) { 1 } else { 2 };
    let kinds = operand_kinds(py, function, operands, name)?;
    let right = kinds.get(1).map_or(NO_RIGHT_OPERAND, |kind| kind.id);
    let mut table = OPERATORS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    if table.contains_key(&(operator as usize, kinds[0].id, right)) {
        let mut names = vec![kinds[0].name.as_str()];
        names.extend(kinds.get(1).filter(|kind| !same_kind(kind, kinds[0])).map(|kind| kind.name.as_str()));
        return Err(PyValueError::new_err(format!(
            "the {name} operator is already set for {}",
            names.join(" and ")
        )));
    }
    table.insert((operator as usize, kinds[0].id, right), function.clone().unbind());
    Ok(())
}

#[pyfunction]
fn symbol<'py>(name: &Bound<'py, PyAny>, kind: &Bound<'py, PyAny>) -> PyResult<Bound<'py, Expr>> {
    let Ok(name) = name.cast::<PyString>() else {
        return Err(PyTypeError::new_err(format!(
            "symbol expects a name (a str) and a kind, got {}",
            describe(name)
        )));
    };
    new_expr(name.py(), expect_kind(kind)?, Form::Symbol { name: name.clone().unbind() })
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
        made.push(new_expr(py, kind, Form::Symbol { name: PyString::new(py, name).unbind() })?);
    }
    PyTuple::new(py, made)
}

enum Step {
    Parameter(usize),
    Constant(Py<Expr>),
    Apply(usize),
}

#[pyclass(frozen, module = "exprcore")]
struct FunctionMacro {
    name: Py<PyString>,
    params: Py<PyTuple>,
    kinds: Box<[KindRef]>,
    body: Py<Expr>,
    steps: Box<[Step]>,
}

fn is_parameter(e: &Bound<'_, Expr>, parameter: &Bound<'_, Expr>) -> PyResult<bool> {
    if e.is(parameter) {
        return Ok(true);
    }
    match (&e.get().form, &parameter.get().form) {
        (Form::Symbol { name: x }, Form::Symbol { name: y }) => {
            Ok(same_kind(e.get().kind, parameter.get().kind) && x.bind(e.py()).as_any().eq(y.bind(e.py()))?)
        }
        _ => Ok(false),
    }
}

fn position_among<'py>(e: &Bound<'py, Expr>, params: &Bound<'py, PyTuple>) -> PyResult<Option<usize>> {
    for (position, parameter) in params.iter().enumerate() {
        if is_parameter(e, parameter.cast_exact::<Expr>()?)? {
            return Ok(Some(position));
        }
    }
    Ok(None)
}

fn add_steps_without_checking_depth<'py>(
    e: &Bound<'py, Expr>,
    params: &Bound<'py, PyTuple>,
    steps: &mut Vec<Step>,
) -> PyResult<()> {
    let py = e.py();
    match &e.get().form {
        Form::Symbol { .. } => steps.push(match position_among(e, params)? {
            Some(position) => Step::Parameter(position),
            None => Step::Constant(e.clone().unbind()),
        }),
        Form::Apply { head, args } => {
            add_steps(head.bind(py), params, steps)?;
            for arg in args.bind(py).iter() {
                add_steps(&arg.cast_into()?, params, steps)?;
            }
            steps.push(Step::Apply(args.bind(py).len()));
        }
        _ => steps.push(Step::Constant(e.clone().unbind())),
    }
    Ok(())
}

fn add_steps<'py>(e: &Bound<'py, Expr>, params: &Bound<'py, PyTuple>, steps: &mut Vec<Step>) -> PyResult<()> {
    if e.get().is_ground {
        steps.push(Step::Constant(e.clone().unbind()));
        return Ok(());
    }
    if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while reading the body of a function macro".as_ptr()) } != 0 {
        return Err(PyErr::fetch(e.py()));
    }
    let added = add_steps_without_checking_depth(e, params, steps);
    unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
    added
}

fn expand<'py>(
    function: &Bound<'py, FunctionMacro>,
    args: impl ExactSizeIterator<Item = Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, Expr>> {
    let py = function.py();
    let this = function.get();
    if args.len() != this.kinds.len() {
        return Err(PyTypeError::new_err(format!(
            "{} takes {} arguments, got {}",
            this.name.bind(py),
            this.kinds.len(),
            args.len()
        )));
    }
    let mut built: Vec<Bound<'py, Expr>> = Vec::with_capacity(this.kinds.len() + this.steps.len());
    for (arg, &expected) in args.zip(this.kinds.iter()) {
        let refused = |arg: &Bound<'py, PyAny>| wrong_kind_for(&this.name.bind(py).to_string(), expected, arg);
        built.push(match arg.cast_into_exact::<Expr>() {
            Ok(expr) if same_kind(expr.get().kind, expected) => expr,
            Ok(expr) => return Err(refused(expr.as_any())),
            Err(error) => {
                let arg = error.into_inner();
                literal_constant_for_plain_value(expected, &arg)?.ok_or_else(|| refused(&arg))?
            }
        });
    }
    for step in this.steps.iter() {
        let next = match step {
            Step::Parameter(position) => built[*position].clone(),
            Step::Constant(e) => e.bind(py).clone(),
            Step::Apply(count) => {
                let args = PyTuple::new(py, built.drain(built.len() - count..))?;
                let head = built.pop().expect("the head is built before its arguments");
                apply(&head, &args)?
            }
        };
        built.push(next);
    }
    Ok(built.pop().expect("the body is built last"))
}

#[pymethods]
impl FunctionMacro {
    #[pyo3(signature = (*args))]
    fn __call__<'py>(slf: &Bound<'py, Self>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
        expand(slf, args.iter())
    }

    #[getter]
    fn name(&self, py: Python<'_>) -> Py<PyString> {
        self.name.clone_ref(py)
    }

    #[getter]
    fn params(&self, py: Python<'_>) -> Py<PyTuple> {
        self.params.clone_ref(py)
    }

    #[getter]
    fn body(&self, py: Python<'_>) -> Py<Expr> {
        self.body.clone_ref(py)
    }

    fn __repr__(&self, py: Python<'_>) -> String {
        self.name.bind(py).to_string()
    }
}

fn symbol_not_among<'py>(body: &Bound<'py, Expr>, params: &Bound<'py, PyTuple>) -> PyResult<Option<Bound<'py, Expr>>> {
    let py = body.py();
    let mut pending = vec![body.clone()];
    while let Some(e) = pending.pop() {
        if e.get().is_ground {
            continue;
        }
        match &e.get().form {
            Form::Symbol { .. } => {
                if position_among(&e, params)?.is_none() {
                    return Ok(Some(e));
                }
            }
            Form::Apply { head, args } => {
                pending.push(head.bind(py).clone());
                for arg in args.bind(py).iter() {
                    pending.push(arg.cast_into()?);
                }
            }
            _ => {}
        }
    }
    Ok(None)
}

#[pyfunction]
#[pyo3(signature = (name, *parameters, body))]
fn declare_function_macro<'py>(
    py: Python<'py>,
    name: Py<PyString>,
    parameters: &Bound<'py, PyTuple>,
    body: &Bound<'py, PyAny>,
) -> PyResult<FunctionMacro> {
    let label = name.bind(py);
    let mut kinds = Vec::with_capacity(parameters.len());
    for (position, parameter) in parameters.iter().enumerate() {
        let symbol = parameter.cast_exact::<Expr>().ok().filter(|expr| expr.get().is_symbol());
        let Some(symbol) = symbol else {
            return Err(PyTypeError::new_err(format!(
                "a parameter of {label} must be a symbol, got {}",
                describe(&parameter)
            )));
        };
        if run_element(py, symbol.get().kind).is_some() {
            return Err(PyTypeError::new_err(format!(
                "a parameter of {label} cannot be a run, got {} of kind {}",
                describe(&parameter),
                symbol.get().kind.name
            )));
        }
        for earlier in parameters.iter().take(position) {
            let same_name = earlier.cast_exact::<Expr>()?.get().plain_name().zip(symbol.get().plain_name());
            if same_name.is_some_and(|(x, y)| x.bind(py).as_any().eq(y.bind(py)).unwrap_or(false)) {
                return Err(PyValueError::new_err(format!(
                    "{label} has two parameters named {}",
                    describe(&parameter)
                )));
            }
        }
        kinds.push(symbol.get().kind);
    }
    let Ok(body) = body.cast_exact::<Expr>() else {
        return Err(PyTypeError::new_err(format!(
            "the body of {label} must be an expression, got {}",
            describe(body)
        )));
    };
    if let Some(symbol) = symbol_not_among(body, parameters)? {
        return Err(PyValueError::new_err(format!(
            "the body of {label} mentions {}, which is not one of its parameters",
            describe(symbol.as_any())
        )));
    }
    let mut steps = Vec::new();
    add_steps(body, parameters, &mut steps)?;
    Ok(FunctionMacro {
        name,
        params: parameters.clone().unbind(),
        kinds: kinds.into_boxed_slice(),
        body: body.clone().unbind(),
        steps: steps.into_boxed_slice(),
    })
}

#[pyfunction(name = "_set_properties")]
fn set_properties(py: Python<'_>, properties: Py<PyAny>) -> PyResult<()> {
    PROPERTIES
        .set(py, properties)
        .map_err(|_| PyValueError::new_err("the properties are already set"))
}

#[pymodule(name = "_compiled")]
fn compiled_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Expr>()?;
    m.add_class::<Kind>()?;
    m.add_class::<Literal>()?;
    m.add_class::<LiteralDeclaration>()?;
    m.add_class::<KindFamily>()?;
    m.add_class::<SymbolMarker>()?;
    m.add_class::<FunctionMacro>()?;
    let many = MANY.get_or_try_init(m.py(), || {
        Py::new(
            m.py(),
            KindFamily { name: "Many".into(), params: Some(1), instances: Mutex::new(HashMap::new()) },
        )
    })?;
    m.add("Many", many.clone_ref(m.py()))?;
    m.add_function(wrap_pyfunction!(compare_expressions_py, m)?)?;
    m.add_function(wrap_pyfunction!(declare_kind, m)?)?;
    m.add_function(wrap_pyfunction!(declare_kind_family, m)?)?;
    m.add_function(wrap_pyfunction!(function_kind_py, m)?)?;
    m.add_function(wrap_pyfunction!(declare_function, m)?)?;
    m.add_function(wrap_pyfunction!(declare_constant, m)?)?;
    m.add_function(wrap_pyfunction!(set_operator, m)?)?;
    m.add_function(wrap_pyfunction!(symbol, m)?)?;
    m.add_function(wrap_pyfunction!(symbols, m)?)?;
    m.add_function(wrap_pyfunction!(declare_function_macro, m)?)?;
    m.add_function(wrap_pyfunction!(declare_literal, m)?)?;
    m.add_function(wrap_pyfunction!(literal_declarations, m)?)?;
    m.add_function(wrap_pyfunction!(literal_constant, m)?)?;
    m.add_function(wrap_pyfunction!(accept_plain_values, m)?)?;
    m.add_function(wrap_pyfunction!(accepts_plain_values, m)?)?;
    m.add_function(wrap_pyfunction!(set_properties, m)?)?;
    Ok(())
}
