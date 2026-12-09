use std::cell::{Cell, RefCell};
use std::cmp;
use std::collections::{BTreeMap, HashMap};
use std::hash::{BuildHasherDefault, Hash, Hasher};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{LazyLock, Mutex, PoisonError};

use pyo3::exceptions::{PyAttributeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::pyclass::CompareOp;
use pyo3::sync::{MutexExt, PyOnceLock};
use pyo3::intern;
use pyo3::types::{PyBool, PyBytes, PyDict, PyInt, PyString, PyTuple, PyType};

struct KindData {
    id: usize,
    name: String,
    object: PyOnceLock<Py<Kind>>,
    operators: [PyOnceLock<Py<PyAny>>; Operator::COUNT],
    family: Option<Py<KindFamily>>,
    params: Box<[KindRef]>,
    signature: Option<Signature>,
    literals: Box<[Py<PyType>]>,
    literal_sort_key: PyOnceLock<Py<PyAny>>,
    print_literal: PyOnceLock<Py<PyAny>>,
    convert: PyOnceLock<Box<[(Py<PyType>, Py<PyAny>)]>>,
    exprs_for_values: Mutex<Vec<(Py<PyAny>, Py<Expr>)>>,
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
    literals: Box<[Py<PyType>]>,
) -> KindRef {
    Box::leak(Box::new(KindData {
        id: KIND_COUNT.fetch_add(1, Ordering::Relaxed),
        name,
        object: PyOnceLock::new(),
        operators: [const { PyOnceLock::new() }; Operator::COUNT],
        family,
        params,
        signature,
        literals,
        literal_sort_key: PyOnceLock::new(),
        print_literal: PyOnceLock::new(),
        convert: PyOnceLock::new(),
        exprs_for_values: Mutex::new(Vec::new()),
    }))
}

impl KindData {
    fn accepts(&self, value: &Bound<'_, PyAny>) -> bool {
        let value_type = value.get_type();
        self.literals.iter().any(|t| value_type.is(t.bind(value.py())))
    }

    fn exprs_for_values(&self, py: Python<'_>) -> Vec<(Py<PyAny>, Py<Expr>)> {
        let pairs = self.exprs_for_values.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
        pairs.iter().map(|(value, expr)| (value.clone_ref(py), expr.clone_ref(py))).collect()
    }
}

fn literal<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, Expr>> {
    new_expr(value.py(), kind, Form::Literal { value: value.clone().unbind() })
}

fn literal_if_accepted<'py>(kind: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, Expr>>> {
    let py = value.py();
    let value_type = value.get_type();
    let conversions = kind.convert.get(py).map_or(&[][..], |conversions| &conversions[..]);
    let Some((_, convert)) = conversions.iter().find(|(t, _)| value_type.is(t.bind(py))) else {
        return if kind.accepts(value) { literal(kind, value).map(Some) } else { Ok(None) };
    };
    let converted = convert.bind(py).call1((value,))?;
    if !kind.accepts(&converted) {
        let types = literal_type_names(py, &kind.literals)?;
        return Err(PyTypeError::new_err(format!(
            "{}: convert turned {} into {}, which is not a literal of type {}",
            kind.name,
            describe(value),
            describe(&converted),
            types.join(" or ")
        )));
    }
    literal(kind, &converted).map(Some)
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
    #[pyo3(signature = (head, *extra))]
    fn __call__<'py>(
        &self,
        head: &Bound<'py, PyAny>,
        extra: &Bound<'py, PyTuple>,
    ) -> PyResult<Bound<'py, Expr>> {
        let py = head.py();
        if !extra.is_empty() {
            return Err(PyTypeError::new_err(format!(
                "{} takes 1 argument, the name of a leaf, got {}; \
                 a node is built by calling a function",
                self.data.name,
                extra.len() + 1
            )));
        }
        if let Ok(name) = head.cast::<PyString>() {
            return new_expr(py, self.data, Form::Symbol { name: name.clone().unbind() });
        }
        if let Some(node) = literal_if_accepted(self.data, head)? {
            return Ok(node);
        }
        let exprs_for_values = self.data.exprs_for_values(py);
        if let Some((_, expr)) = exprs_for_values.iter().find(|(value, _)| value.is(head)) {
            return Ok(expr.bind(py).clone());
        }
        let types = literal_type_names(py, &self.data.literals)?;
        let mut accepted = vec!["a name (a str)".to_string()];
        if !types.is_empty() {
            accepted.push(format!("a literal of type {}", types.join(" or ")));
        }
        let conversions = self.data.convert.get(py).map_or(&[][..], |conversions| &conversions[..]);
        let converted_types: Vec<Py<PyType>> = conversions
            .iter()
            .filter(|(t, _)| !self.data.literals.iter().any(|literal| literal.is(t)))
            .map(|(t, _)| t.clone_ref(py))
            .collect();
        if !converted_types.is_empty() {
            let names = literal_type_names(py, &converted_types)?;
            accepted.push(format!("a value of type {} to convert", names.join(" or ")));
        }
        accepted.extend(exprs_for_values.iter().map(|(value, _)| describe(value.bind(py))));
        let note = if accepted.len() == 1 { "; it accepts no literals" } else { "" };
        Err(PyTypeError::new_err(format!(
            "{} takes {}, got {}: {}{}",
            self.data.name,
            accepted.join(" or "),
            head.get_type().name()?,
            describe(head),
            note
        )))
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
        PyTuple::new(py, self.data.literals.iter().map(|t| t.clone_ref(py)))
    }
}

fn literal_type_names(py: Python<'_>, types: &[Py<PyType>]) -> PyResult<Vec<String>> {
    types.iter().map(|t| Ok(t.bind(py).name()?.to_string())).collect()
}

fn literal_types(name: &str, literals: Option<&Bound<'_, PyAny>>) -> PyResult<Box<[Py<PyType>]>> {
    let Some(literals) = literals.filter(|literals| !literals.is_none()) else {
        return Ok(Box::new([]));
    };
    let items: Vec<Bound<'_, PyAny>> = match literals.cast::<PyTuple>() {
        Ok(tuple) => tuple.iter().collect(),
        Err(_) => vec![literals.clone()],
    };
    let mut types = Vec::with_capacity(items.len());
    for item in items {
        let Ok(t) = item.cast::<PyType>() else {
            return Err(PyTypeError::new_err(format!(
                "{name}: literals must be a type or a tuple of types, got {}",
                describe(literals)
            )));
        };
        if t.is_subclass_of::<PyString>()? {
            return Err(PyValueError::new_err(format!(
                "{name}: str cannot be a literal type, since a str names a symbol"
            )));
        }
        types.push(t.clone().unbind());
    }
    Ok(types.into_boxed_slice())
}

#[pyfunction(name = "_calling_with_returns")]
fn calling_with_returns(kind: &Bound<'_, Kind>, value: Py<PyAny>, expr: &Bound<'_, Expr>) -> PyResult<()> {
    let kind = kind.get().data;
    if !same_kind(expr.get().kind, kind) {
        return Err(PyTypeError::new_err(format!("expected {}, got {}", kind.name, describe(expr))));
    }
    let mut pairs = kind.exprs_for_values.lock_py_attached(expr.py()).unwrap_or_else(PoisonError::into_inner);
    pairs.push((value, expr.clone().unbind()));
    Ok(())
}

#[pyfunction]
#[pyo3(signature = (name, literals=None, literal_sort_key=None, convert=None, print_literal=None))]
fn declare_kind(
    py: Python<'_>,
    name: String,
    literals: Option<&Bound<'_, PyAny>>,
    literal_sort_key: Option<&Bound<'_, PyAny>>,
    convert: Option<&Bound<'_, PyAny>>,
    print_literal: Option<&Bound<'_, PyAny>>,
) -> PyResult<Py<Kind>> {
    let literals = literal_types(&name, literals)?;
    let data = new_kind_data(name, None, Box::new([]), None, literals);
    if let Some(key) = literal_sort_key {
        if !key.is_callable() {
            return Err(PyTypeError::new_err(format!(
                "{}: literal_sort_key must be a function of the value of a literal, got {}",
                data.name,
                describe(key)
            )));
        }
        data.literal_sort_key.get_or_init(py, || key.clone().unbind());
    }
    if let Some(function) = print_literal {
        if !function.is_callable() {
            return Err(PyTypeError::new_err(format!(
                "{}: print_literal must be a function from the value of a literal to a str, got {}",
                data.name,
                describe(function)
            )));
        }
        data.print_literal.get_or_init(py, || function.clone().unbind());
    }
    if let Some(conversions) = convert {
        let conversions = conversion_pairs(&data.name, conversions)?;
        data.convert.get_or_init(py, || conversions);
    }
    kind_object(py, data)
}

fn conversion_pairs(name: &str, conversions: &Bound<'_, PyAny>) -> PyResult<Box<[(Py<PyType>, Py<PyAny>)]>> {
    let not_conversions = || {
        PyTypeError::new_err(format!(
            "{name}: convert must be a dict from a type to a function from a value of that type \
             to the value of a literal, got {}",
            describe(conversions)
        ))
    };
    let dict = conversions.cast::<PyDict>().map_err(|_| not_conversions())?;
    let mut pairs = Vec::with_capacity(dict.len());
    for (key, function) in dict.iter() {
        let Ok(t) = key.cast_into::<PyType>() else { return Err(not_conversions()) };
        if !function.is_callable() {
            return Err(not_conversions());
        }
        pairs.push((t.unbind(), function.unbind()));
    }
    Ok(pairs.into_boxed_slice())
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
                    Box::new([]),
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
                    Box::new([]),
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
    key: OrderKey,
    is_ground: bool,
    form: Form,
}

enum Form {
    Symbol { name: Py<PyString> },
    Literal { value: Py<PyAny> },
    Declared {
        name: Py<PyString>,
        declared_before: usize,
        label: Option<u32>,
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

fn arg_at<'a>(args: &'a Bound<'_, PyTuple>, index: usize) -> PyResult<&'a Expr> {
    let arg = args.get_borrowed_item(index)?.cast::<Expr>()?;
    Ok(unsafe { &*std::ptr::from_ref(arg.get()) })
}

fn structural_eq(py: Python<'_>, a: &Expr, b: &Expr) -> PyResult<bool> {
    let mut pending = vec![(a, b)];
    while let Some((a, b)) = pending.pop() {
        if std::ptr::eq(a, b) {
            continue;
        }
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
                for index in (0..a1.len()).rev() {
                    pending.push((arg_at(a1, index)?, arg_at(a2, index)?));
                }
                pending.push((h1.get(), h2.get()));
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
        Ok(other) => structural_eq(py, slf.get(), other.get())?,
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

fn compare_literals(
    kind: KindRef,
    x: &Bound<'_, PyAny>,
    y: &Bound<'_, PyAny>,
) -> PyResult<cmp::Ordering> {
    let py = x.py();
    if is_same_value(x, y)? {
        return Ok(cmp::Ordering::Equal);
    }
    let key = kind.literal_sort_key.get(py);
    let (x_key, y_key) = match key {
        Some(key) => (key.bind(py).call1((x,))?, key.bind(py).call1((y,))?),
        None => (x.clone(), y.clone()),
    };
    let not_ordered = |cause: Option<PyErr>| {
        let (name, literals) = (&kind.name, format!("its literals {} and {}", describe(x), describe(y)));
        let error = PyValueError::new_err(match key {
            Some(_) => format!("{name}: literal_sort_key does not order {literals}"),
            None => format!("{name}: {literals} are not ordered by <, so declare literal_sort_key"),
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

const APPLY_RANK: u8 = 3;

fn form_rank(form: &Form) -> u8 {
    match form {
        Form::Literal { .. } => 0,
        Form::Declared { .. } => 1,
        Form::Symbol { .. } => 2,
        Form::Apply { .. } => APPLY_RANK,
    }
}

fn compare_without_checking_depth<'py, const KEYS: bool>(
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
            let mut ordering = compare_expressions::<KEYS>(h1.bind(py), h2.bind(py))?;
            for (x, y) in a1.iter().zip(a2.iter()) {
                if ordering.is_eq() {
                    ordering = compare_expressions::<KEYS>(&x.cast_into()?, &y.cast_into()?)?;
                }
            }
            ordering.then(a1.len().cmp(&a2.len()))
        }
        (x, y) => form_rank(x).cmp(&form_rank(y)),
    })
}

fn compare_expressions<'py, const KEYS: bool>(
    a: &Bound<'py, Expr>,
    b: &Bound<'py, Expr>,
) -> PyResult<cmp::Ordering> {
    if a.is(b) {
        return Ok(cmp::Ordering::Equal);
    }
    if KEYS {
        if let Some(ordering) = a.get().key.settles(&b.get().key) {
            return Ok(ordering);
        }
    }
    if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while comparing expressions".as_ptr()) } != 0 {
        return Err(PyErr::fetch(a.py()));
    }
    let ordering = compare_without_checking_depth::<KEYS>(a, b);
    unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
    ordering
}

fn canonical_order(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyResult<cmp::Ordering> {
    if !same_kind(a.get().kind, b.get().kind) {
        return Err(different_kinds_are_not_ordered(a, b));
    }
    compare_expressions::<true>(a, b)
}

#[pyfunction(name = "_compare_expressions")]
fn compare_expressions_py(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyResult<i8> {
    Ok(canonical_order(a, b)? as i8)
}

const SHORTEST_RUN: usize = 32;

fn place_after_equals<'py>(run: &[Bound<'py, Expr>], item: &Bound<'py, Expr>) -> PyResult<usize> {
    let (mut low, mut high) = (0, run.len());
    while low < high {
        let middle = (low + high) / 2;
        if canonical_order(item, &run[middle])?.is_lt() {
            high = middle;
        } else {
            low = middle + 1;
        }
    }
    Ok(low)
}

fn sort_canonically<'py>(items: Vec<Bound<'py, Expr>>) -> PyResult<Vec<Bound<'py, Expr>>> {
    let mut runs = Vec::new();
    let mut rest = items.into_iter().peekable();
    while let Some(first) = rest.next() {
        let mut run = vec![first];
        while let Some(next) = rest.peek() {
            if canonical_order(next, &run[run.len() - 1])?.is_lt() {
                break;
            }
            run.extend(rest.next());
        }
        while run.len() < SHORTEST_RUN {
            let Some(next) = rest.next() else { break };
            let place = place_after_equals(&run, &next)?;
            run.insert(place, next);
        }
        runs.push(run);
    }
    while runs.len() > 1 {
        let mut merged_runs = Vec::with_capacity(runs.len().div_ceil(2));
        let mut pending = runs.into_iter();
        while let Some(left) = pending.next() {
            let Some(right) = pending.next() else {
                merged_runs.push(left);
                break;
            };
            let mut merged = Vec::with_capacity(left.len() + right.len());
            let (mut left, mut right) = (left.into_iter().peekable(), right.into_iter().peekable());
            while let (Some(a), Some(b)) = (left.peek(), right.peek()) {
                let next = if canonical_order(b, a)?.is_lt() { right.next() } else { left.next() };
                merged.extend(next);
            }
            merged.extend(left);
            merged.extend(right);
            merged_runs.push(merged);
        }
        runs = merged_runs;
    }
    Ok(runs.pop().unwrap_or_default())
}

#[pyfunction(name = "_sorted_expressions")]
fn sorted_expressions_py(items: Vec<Bound<'_, Expr>>) -> PyResult<Vec<Bound<'_, Expr>>> {
    sort_canonically(items)
}

struct ExprKey<'py>(Bound<'py, Expr>);

impl<'py> ExprKey<'py> {
    fn new(e: &Bound<'py, Expr>) -> PyResult<Self> {
        match e.get().hash {
            Some(_) => Ok(ExprKey(e.clone())),
            None => Err(PyTypeError::new_err("unhashable literal in expression")),
        }
    }
}

impl Hash for ExprKey<'_> {
    fn hash<H: Hasher>(&self, state: &mut H) {
        state.write_u64(self.0.get().hash.unwrap_or_default() as u64);
    }
}

impl PartialEq for ExprKey<'_> {
    fn eq(&self, other: &Self) -> bool {
        structural_eq(self.0.py(), self.0.get(), other.0.get()).unwrap_or(false)
    }
}

impl Eq for ExprKey<'_> {}

#[derive(Default)]
struct StoredHash(u64);

impl Hasher for StoredHash {
    fn finish(&self) -> u64 {
        self.0
    }

    fn write(&mut self, bytes: &[u8]) {
        self.0 = bytes.iter().fold(self.0, |hash, &byte| mix(hash, u64::from(byte)));
    }

    fn write_u64(&mut self, hash: u64) {
        self.0 = hash;
    }
}

type ExprMap<'py, V> = HashMap<ExprKey<'py>, V, BuildHasherDefault<StoredHash>>;

#[pyfunction(name = "_first_of_each")]
fn first_of_each_py(items: Vec<Bound<'_, Expr>>) -> PyResult<Vec<Bound<'_, Expr>>> {
    let mut seen = ExprMap::default();
    let mut first = Vec::new();
    for item in items {
        if seen.insert(ExprKey::new(&item)?, ()).is_none() {
            first.push(item);
        }
    }
    Ok(first)
}

#[pyfunction(name = "_compare_expressions_walking")]
fn compare_expressions_walking_py(a: &Bound<'_, Expr>, b: &Bound<'_, Expr>) -> PyResult<i8> {
    if !same_kind(a.get().kind, b.get().kind) {
        return Err(different_kinds_are_not_ordered(a, b));
    }
    Ok(compare_expressions::<false>(a, b)? as i8)
}

#[pyfunction(name = "_order_key")]
fn order_key_py<'py>(e: &Bound<'py, Expr>) -> (Bound<'py, PyBytes>, bool) {
    let key = &e.get().key;
    (PyBytes::new(e.py(), key.bytes()), key.complete)
}

const KEY_BYTES: usize = 16;
const END_OF_ARGS: u8 = 0;

#[derive(Clone, Copy)]
struct OrderKey {
    bytes: [u8; KEY_BYTES],
    len: u8,
    complete: bool,
}

impl OrderKey {
    fn bytes(&self) -> &[u8] {
        &self.bytes[..usize::from(self.len)]
    }

    fn settles(&self, other: &OrderKey) -> Option<cmp::Ordering> {
        let shared = usize::from(self.len.min(other.len));
        match self.bytes[..shared].cmp(&other.bytes[..shared]) {
            cmp::Ordering::Equal => {
                (self.complete && other.complete && self.len == other.len).then_some(cmp::Ordering::Equal)
            }
            ordering => Some(ordering),
        }
    }
}

struct KeyWriter {
    key: OrderKey,
    open: bool,
}

impl KeyWriter {
    fn new(tag: u8) -> Self {
        let mut bytes = [0; KEY_BYTES];
        bytes[0] = tag;
        KeyWriter { key: OrderKey { bytes, len: 1, complete: false }, open: true }
    }

    fn push(&mut self, byte: u8) {
        let len = usize::from(self.key.len);
        if !self.open || len == KEY_BYTES {
            self.open = false;
            return;
        }
        self.key.bytes[len] = byte;
        self.key.len += 1;
    }

    fn extend(&mut self, bytes: &[u8]) {
        if !self.open {
            return;
        }
        let len = usize::from(self.key.len);
        let taken = bytes.len().min(KEY_BYTES - len);
        self.key.bytes[len..len + taken].copy_from_slice(&bytes[..taken]);
        self.key.len += taken as u8;
        self.open = taken == bytes.len();
    }

    fn stop(&mut self) {
        self.open = false;
    }

    fn key(&mut self, child: &OrderKey) {
        self.extend(child.bytes());
        if !child.complete {
            self.stop();
        }
    }

    fn name(&mut self, text: &str) {
        if !text.bytes().any(|byte| byte <= 1) {
            self.extend(text.as_bytes());
            return self.push(0);
        }
        for &byte in text.as_bytes() {
            if !self.open {
                return;
            }
            match byte {
                0 => self.extend(&[1, 1]),
                1 => self.extend(&[1, 2]),
                _ => self.push(byte),
            }
        }
        self.push(0);
    }

    fn integer(&mut self, negative: bool, magnitude: u128) {
        match (negative, magnitude) {
            (false, 0..=95) => self.push(0x80 + magnitude as u8),
            (true, 1..=96) => self.push(0x80 - magnitude as u8),
            _ => {
                let skip = (magnitude.leading_zeros() / 8) as usize;
                let digits = &magnitude.to_be_bytes()[skip..];
                let width = digits.len() as u8;
                if negative {
                    self.push(0x20 - width);
                    digits.iter().for_each(|&digit| self.push(!digit));
                } else {
                    self.push(0xDF + width);
                    self.extend(digits);
                }
            }
        }
    }

    fn huge_integer(&mut self, value: &Bound<'_, PyAny>) {
        let bits = value.call_method0(intern!(value.py(), "bit_length")).and_then(|bits| bits.extract::<u64>());
        if let (Ok(bits), Ok(negative)) = (bits, value.lt(0)) {
            let width = bits.div_ceil(8);
            if negative {
                self.push(0x00);
                self.extend(&(!width).to_be_bytes());
            } else {
                self.push(0xFF);
                self.extend(&width.to_be_bytes());
            }
        }
        self.stop();
    }

    fn literal(&mut self, kind: KindRef, value: &Bound<'_, PyAny>) {
        let py = value.py();
        let value_type = value.get_type();
        let bool_type = py.get_type::<PyBool>();
        if kind.literal_sort_key.get(py).is_some() {
            self.stop();
        } else if value_type.is(&bool_type) {
            self.integer(false, u128::from(value.is(PyBool::new(py, true))));
            let only_bools = matches!(&kind.literals[..], [only] if only.bind(py).is(&bool_type));
            if !only_bools {
                self.stop();
            }
        } else if value_type.is(py.get_type::<PyInt>()) {
            match int_value(value) {
                Some(n) => self.integer(n < 0, n.unsigned_abs()),
                None => self.huge_integer(value),
            }
        } else {
            self.stop();
        }
    }

    fn finish(mut self) -> OrderKey {
        self.key.complete = self.open;
        self.key
    }
}

fn node_tag(is_ground: bool, rank: u8) -> u8 {
    (if is_ground { 0x10 } else { 0x20 }) | rank
}

fn atom_key(py: Python<'_>, kind: KindRef, is_ground: bool, form: &Form) -> OrderKey {
    let mut key = KeyWriter::new(node_tag(is_ground, form_rank(form)));
    match form {
        Form::Literal { value } => key.literal(kind, value.bind(py)),
        Form::Symbol { name } => {
            match name.bind(py).to_str() {
                Ok(text) => key.name(text),
                Err(_) => key.stop(),
            }
            if kind.signature.is_some() {
                key.stop();
            }
        }
        Form::Declared { label: Some(label), .. } => key.extend(&label.to_be_bytes()),
        Form::Declared { label: None, .. } => key.stop(),
        Form::Apply { .. } => unreachable!("apply computes the key of an application"),
    }
    key.finish()
}


static DECLARED_LABELS: LazyLock<Mutex<BTreeMap<(String, usize), u32>>> =
    LazyLock::new(|| Mutex::new(BTreeMap::new()));

const LABEL_STEP: u64 = 1 << 12;

fn declared_label(py: Python<'_>, name: &Bound<'_, PyString>, declared_before: usize) -> Option<u32> {
    let place = (name.to_str().ok()?.to_owned(), declared_before);
    let mut labels = DECLARED_LABELS.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    let below = labels.range(..&place).next_back().map_or(0, |(_, &label)| u64::from(label));
    let above = labels.range(&place..).next().map_or(1 << 32, |(_, &label)| u64::from(label));
    let mut prefix = [0; 4];
    let text = place.0.as_bytes();
    let shown = text.len().min(4);
    prefix[..shown].copy_from_slice(&text[..shown]);
    let preferred = u64::from(u32::from_be_bytes(prefix));
    let label = if below < preferred && preferred < above {
        preferred
    } else if above - below >= 2 {
        below + ((above - below) / 2).min(LABEL_STEP)
    } else {
        return None;
    };
    let label = u32::try_from(label).ok()?;
    labels.insert(place, label);
    Some(label)
}

fn mix(hash: u64, part: u64) -> u64 {
    (hash.rotate_left(5) ^ part).wrapping_mul(0x9E37_79B9_7F4A_7C15)
}

fn finish(hash: u64) -> u64 {
    let hash = (hash ^ (hash >> 33)).wrapping_mul(0xFF51_AFD7_ED55_8CCD);
    let hash = (hash ^ (hash >> 33)).wrapping_mul(0xC4CE_B9FE_1A85_EC53);
    hash ^ (hash >> 33)
}

fn hash_of_bytes(bytes: &[u8]) -> u64 {
    let mut hash = mix(0, bytes.len() as u64);
    for chunk in bytes.chunks(8) {
        let mut word = [0; 8];
        word[..chunk.len()].copy_from_slice(chunk);
        hash = mix(hash, u64::from_le_bytes(word));
    }
    finish(hash)
}

fn hashed_as_str(name: &Bound<'_, PyString>) -> bool {
    if name.is_exact_instance_of::<PyString>() {
        return true;
    }
    let py = name.py();
    let own = name.get_type().getattr(intern!(py, "__hash__"));
    let of_str = py.get_type::<PyString>().getattr(intern!(py, "__hash__"));
    matches!((own, of_str), (Ok(x), Ok(y)) if x.is(&y))
}

fn hash_of_name(name: &Bound<'_, PyString>) -> Option<u64> {
    match name.to_str() {
        Ok(text) if hashed_as_str(name) => Some(hash_of_bytes(text.as_bytes())),
        _ => name.hash().ok().map(|hash| hash as u64),
    }
}

fn int_value(value: &Bound<'_, PyAny>) -> Option<i128> {
    match value.extract::<i64>() {
        Ok(n) => Some(i128::from(n)),
        Err(_) => value.extract::<i128>().ok(),
    }
}

fn hash_of_literal(value: &Bound<'_, PyAny>) -> Option<u64> {
    let py = value.py();
    let value_type = value.get_type();
    if value_type.is(py.get_type::<PyInt>()) {
        if let Some(n) = int_value(value) {
            return Some(mix(mix(mix(0, 1), n as u64), (n >> 64) as u64));
        }
    } else if value_type.is(py.get_type::<PyBool>()) {
        return Some(mix(mix(0, 2), u64::from(value.is_truthy().ok()?)));
    }
    Some(mix(mix(0, 4), value.hash().ok()? as u64))
}

static DECLARED_COUNT: AtomicUsize = AtomicUsize::new(0);

fn form_hash(py: Python<'_>, kind: KindRef, form: &Form) -> Option<isize> {
    let (form_tag, part) = match form {
        Form::Symbol { name } => (0, hash_of_name(name.bind(py))?),
        Form::Declared { declared_before, .. } => (1, *declared_before as u64),
        Form::Literal { value } => (3, hash_of_literal(value.bind(py))?),
        Form::Apply { .. } => unreachable!("apply computes the hash of an application"),
    };
    Some(finish(mix(mix(mix(0, form_tag), kind.id as u64), part)) as isize)
}

fn new_expr(py: Python<'_>, kind: KindRef, form: Form) -> PyResult<Bound<'_, Expr>> {
    let hash = form_hash(py, kind, &form);
    let is_ground = !matches!(form, Form::Symbol { .. });
    let key = atom_key(py, kind, is_ground, &form);
    Bound::new(py, Expr { kind, hash, key, is_ground, form })
}

enum Piece<'py> {
    Text(&'static str),
    Expr(Bound<'py, Expr>),
}

fn literal_repr(kind: KindRef, value: &Bound<'_, PyAny>) -> PyResult<String> {
    let py = value.py();
    let Some(function) = kind.print_literal.get(py) else {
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
    let text = (|| -> PyResult<String> {
        let got = match arg.cast_exact::<Expr>() {
            Ok(expr) => expr.get().kind.name.clone(),
            Err(_) => arg.get_type().name()?.to_string(),
        };
        Ok(format!(
            "{} expects {}, got {}: {}",
            head.label(py)?,
            expected.name,
            got,
            arg.repr()?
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
    let mut hash = expr.hash.map(|head_hash| mix(mix(0, 2), head_hash as u64));
    let mut is_ground = expr.is_ground;
    let mut key = KeyWriter::new(0);
    key.key(&expr.key);
    for (position, arg) in args.iter_borrowed().enumerate() {
        let expected = match sig.run_element {
            Some(element) if position >= fixed => element,
            _ => sig.inputs[position],
        };
        match arg.cast_exact::<Expr>() {
            Ok(expr_arg) if same_kind(expr_arg.get().kind, expected) => {
                hash = hash.zip(expr_arg.get().hash).map(|(h, a)| mix(h, a as u64));
                is_ground &= expr_arg.get().is_ground;
                key.key(&expr_arg.get().key);
                if let Some(converted) = converted.as_mut() {
                    converted.push(arg.to_owned());
                }
            }
            Ok(_) => return Err(wrong_kind(py, expr, expected, &arg)),
            Err(_) => {
                let Some(node) = literal_if_accepted(expected, &arg)? else {
                    return Err(wrong_kind(py, expr, expected, &arg));
                };
                hash = hash.zip(node.get().hash).map(|(h, a)| mix(h, a as u64));
                key.key(&node.get().key);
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
    key.push(END_OF_ARGS);
    key.key.bytes[0] = node_tag(is_ground, APPLY_RANK);
    Bound::new(
        py,
        Expr {
            kind: sig.output,
            hash: hash.map(|h| finish(mix(h, given as u64)) as isize),
            key: key.finish(),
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

fn operate<'py>(
    py: Python<'py>,
    function: &Py<PyAny>,
    kind: KindRef,
    operator: Operator,
    operands: &[&Bound<'py, PyAny>],
) -> PyResult<Bound<'py, PyAny>> {
    let result = function.bind(py).call1(PyTuple::new(py, operands)?)?;
    if result.cast_exact::<Expr>().is_err() {
        return Err(PyTypeError::new_err(format!(
            "the {} operator for {} must return an expression, got {}: {}",
            operator.symbol(),
            kind.name,
            result.get_type().name()?,
            describe(&result)
        )));
    }
    Ok(result)
}

fn binary<'py>(
    left: &Bound<'py, Expr>,
    right: &Bound<'py, PyAny>,
    operator: Operator,
) -> PyResult<Bound<'py, PyAny>> {
    let py = left.py();
    let kind = left.get().kind;
    match kind.operators[operator as usize].get(py) {
        Some(function) => operate(py, function, kind, operator, &[left.as_any(), right]),
        None => Ok(py.NotImplemented().into_bound(py)),
    }
}

fn reflected<'py>(
    right: &Bound<'py, Expr>,
    left: &Bound<'py, PyAny>,
    operator: Operator,
) -> PyResult<Bound<'py, PyAny>> {
    let kind = right.get().kind;
    let node = match left.cast_exact::<Expr>() {
        Ok(_) => None,
        Err(_) => literal_if_accepted(kind, left)?,
    };
    match node {
        Some(node) => binary(&node, right.as_any(), operator),
        None => Ok(right.py().NotImplemented().into_bound(right.py())),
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
    fn head(&self, py: Python<'_>) -> Option<Py<Expr>> {
        match &self.form {
            Form::Apply { head, .. } => Some(head.clone_ref(py)),
            _ => None,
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
    fn is_literal(&self) -> bool {
        matches!(self.form, Form::Literal { .. })
    }

    #[getter]
    fn is_constant(&self) -> bool {
        matches!(self.form, Form::Declared { .. })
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

    #[getter]
    fn value(&self, py: Python<'_>) -> Option<Py<PyAny>> {
        match &self.form {
            Form::Literal { value } => Some(value.clone_ref(py)),
            _ => None,
        }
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
        match kind.operators[Operator::Neg as usize].get(py) {
            Some(function) => operate(py, function, kind, Operator::Neg, &[slf.as_any()]),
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
#[pyo3(signature = (name, *arg_kinds, returns, names=None))]
fn declare_function<'py>(
    py: Python<'py>,
    name: Py<PyString>,
    arg_kinds: &Bound<'py, PyTuple>,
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
    let mut kinds = Vec::with_capacity(arg_kinds.len());
    let mut symbols = Vec::with_capacity(arg_kinds.len());
    for param in arg_kinds.iter() {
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
    let names = match names {
        Some(names) if names.bind(py).len() > kinds.len() => {
            return Err(PyValueError::new_err(format!(
                "{}: more names than declared arguments",
                name.bind(py)
            )));
        }
        Some(names) if names.bind(py).is_empty() => None,
        other => other,
    };
    let kind = function_kind(py, &kinds, returns)?;
    let declared_before = DECLARED_COUNT.fetch_add(1, Ordering::Relaxed);
    let label = declared_label(py, name.bind(py), declared_before);
    new_expr(py, kind, Form::Declared { name, declared_before, label, names, symbols })
}

#[pyfunction]
fn declare_constant<'py>(
    py: Python<'py>,
    name: Py<PyString>,
    kind: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, Expr>> {
    let kind = expect_kind(kind)?;
    let declared_before = DECLARED_COUNT.fetch_add(1, Ordering::Relaxed);
    let label = declared_label(py, name.bind(py), declared_before);
    new_expr(py, kind, Form::Declared { name, declared_before, label, names: None, symbols: None })
}

#[pyfunction]
fn set_operator(
    py: Python<'_>,
    kind: &Bound<'_, PyAny>,
    symbol: &str,
    function: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let kind = expect_kind(kind)?;
    let Some(operator) = Operator::ALL.into_iter().find(|op| op.symbol() == symbol) else {
        return Err(PyValueError::new_err(format!("unknown operator {symbol:?}")));
    };
    if function.cast_exact::<Expr>().is_ok_and(|expr| expr.get().kind.signature.is_none()) {
        return Err(PyTypeError::new_err(format!(
            "set_operator expects an expression of a function kind, got {}",
            describe(function)
        )));
    }
    if !function.is_callable() {
        return Err(PyTypeError::new_err(format!(
            "set_operator expects a callable, got {}",
            describe(function)
        )));
    }
    kind.operators[operator as usize].set(py, function.clone().unbind()).map_err(|_| {
        PyValueError::new_err(format!(
            "the {symbol} operator is already set for {}",
            kind.name
        ))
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
    m.add_class::<KindFamily>()?;
    m.add_class::<SymbolMarker>()?;
    let many = MANY.get_or_try_init(m.py(), || {
        Py::new(
            m.py(),
            KindFamily { name: "Many".into(), params: Some(1), instances: Mutex::new(HashMap::new()) },
        )
    })?;
    m.add("Many", many.clone_ref(m.py()))?;
    m.add_function(wrap_pyfunction!(compare_expressions_py, m)?)?;
    m.add_function(wrap_pyfunction!(compare_expressions_walking_py, m)?)?;
    m.add_function(wrap_pyfunction!(order_key_py, m)?)?;
    m.add_function(wrap_pyfunction!(sorted_expressions_py, m)?)?;
    m.add_function(wrap_pyfunction!(first_of_each_py, m)?)?;
    m.add_function(wrap_pyfunction!(declare_kind, m)?)?;
    m.add_function(wrap_pyfunction!(declare_kind_family, m)?)?;
    m.add_function(wrap_pyfunction!(function_kind_py, m)?)?;
    m.add_function(wrap_pyfunction!(declare_function, m)?)?;
    m.add_function(wrap_pyfunction!(declare_constant, m)?)?;
    m.add_function(wrap_pyfunction!(set_operator, m)?)?;
    m.add_function(wrap_pyfunction!(calling_with_returns, m)?)?;
    m.add_function(wrap_pyfunction!(set_properties, m)?)?;
    Ok(())
}
