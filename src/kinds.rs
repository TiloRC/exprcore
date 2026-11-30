//! Kinds, kind families, the Symbol marker and FunctionKind.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering as AtOrd};
use std::sync::{Mutex, OnceLock};

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyString, PyTuple, PyType};

use crate::expr::{make_literal_checked, make_symbol, Expr};
use crate::util::{repr_of, type_name};

static KIND_SERIAL: AtomicU64 = AtomicU64::new(1);

pub fn next_kind_serial() -> u64 {
    KIND_SERIAL.fetch_add(1, AtOrd::Relaxed)
}

/// Operator slots of a kind.
pub const OPS: [&str; 10] = ["+", "-", "*", "/", "**", "<", ">", "<=", ">=", "neg"];

pub fn op_index(op: &str) -> Option<usize> {
    OPS.iter().position(|o| *o == op)
}

pub enum Operator {
    /// An expression of a function kind: the operator builds head(a, b).
    Head(Py<Expr>),
    /// A Python callable whose result must be an expression.
    Callable(Py<PyAny>),
}

#[pyclass(frozen, module = "exprcore", name = "Kind")]
pub struct Kind {
    pub name: String,
    pub serial: u64,
    pub inputs: Option<Vec<Py<Kind>>>,
    pub output: Option<Py<Kind>>,
    pub family: Option<Py<KindFamily>>,
    pub params: Vec<Py<Kind>>,
    pub literals: Vec<Py<PyType>>,
    pub literal_sort_key: Option<Py<PyAny>>,
    pub rational: AtomicBool,
    pub is_run: bool,
    pub int_literals: bool,
    pub ops: [OnceLock<Operator>; 10],
    pub registered: Mutex<Vec<(Py<PyAny>, Py<Expr>)>>,
}

impl Kind {
    pub fn new_plain(
        name: String,
        inputs: Option<Vec<Py<Kind>>>,
        output: Option<Py<Kind>>,
        family: Option<Py<KindFamily>>,
        params: Vec<Py<Kind>>,
        literals: Vec<Py<PyType>>,
        literal_sort_key: Option<Py<PyAny>>,
        is_run: bool,
        int_literals: bool,
    ) -> Kind {
        Kind {
            name,
            serial: next_kind_serial(),
            inputs,
            output,
            family,
            params,
            literals,
            literal_sort_key,
            rational: AtomicBool::new(false),
            is_run,
            int_literals,
            ops: Default::default(),
            registered: Mutex::new(Vec::new()),
        }
    }

    pub fn is_function(&self) -> bool {
        self.inputs.is_some()
    }
}

/// The value converted to a literal value of the kind, or None if the kind does not accept it.
pub fn accept_literal<'py>(
    kind: &Kind,
    value: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    if kind.literals.is_empty() {
        return Ok(None);
    }
    let py = value.py();
    let t = value.get_type();
    for lt in &kind.literals {
        if t.is(lt.bind(py)) {
            if kind.int_literals && t.is(crate::globals::fraction_type(py)) {
                let den = value.getattr(pyo3::intern!(py, "denominator"))?;
                if den.eq(1)? {
                    return Ok(Some(value.getattr(pyo3::intern!(py, "numerator"))?));
                }
            }
            return Ok(Some(value.clone()));
        }
    }
    Ok(None)
}

pub fn kind_call_message(kind: &Kind, value: &Bound<'_, PyAny>) -> PyResult<String> {
    let py = value.py();
    let mut s = format!("{} takes a name (a str)", kind.name);
    if !kind.literals.is_empty() {
        let names: PyResult<Vec<String>> = kind
            .literals
            .iter()
            .map(|t| Ok(t.bind(py).name()?.to_string()))
            .collect();
        s.push_str(" or a literal of type ");
        s.push_str(&names?.join(" or "));
    }
    let registered: Vec<Py<PyAny>> = kind
        .registered
        .lock()
        .unwrap()
        .iter()
        .map(|(v, _)| v.clone_ref(py))
        .collect();
    for v in &registered {
        s.push_str(" or ");
        s.push_str(&repr_of(v.bind(py))?);
    }
    s.push_str(&format!(", got {}: {}", type_name(value)?, repr_or_failed(value)));
    if kind.literals.is_empty() && registered.is_empty() {
        s.push_str("; it accepts no literals");
    }
    Ok(s)
}

/// The repr, or a note that it failed.
pub fn repr_or_failed(value: &Bound<'_, PyAny>) -> String {
    match value.repr() {
        Ok(r) => r.to_string(),
        Err(_) => "an object whose repr failed".to_string(),
    }
}

/// The expression registered for this very object (by identity).
pub fn lookup_registered(kind: &Kind, value: &Bound<'_, PyAny>) -> PyResult<Option<Py<Expr>>> {
    let py = value.py();
    let entries: Vec<(Py<PyAny>, Py<Expr>)> = kind
        .registered
        .lock()
        .unwrap()
        .iter()
        .map(|(v, e)| (v.clone_ref(py), e.clone_ref(py)))
        .collect();
    for (v, e) in entries {
        if v.bind(py).is(value) {
            return Ok(Some(e));
        }
    }
    Ok(None)
}

#[pymethods]
impl Kind {
    #[getter]
    fn name(&self) -> &str {
        &self.name
    }
    #[getter]
    fn inputs<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyTuple>>> {
        match &self.inputs {
            None => Ok(None),
            Some(v) => Ok(Some(PyTuple::new(py, v.iter().map(|k| k.bind(py)))?)),
        }
    }
    #[getter]
    fn output(&self, py: Python<'_>) -> Option<Py<Kind>> {
        self.output.as_ref().map(|k| k.clone_ref(py))
    }
    #[getter]
    fn family(&self, py: Python<'_>) -> Option<Py<KindFamily>> {
        self.family.as_ref().map(|k| k.clone_ref(py))
    }
    #[getter]
    fn params<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.params.iter().map(|k| k.bind(py)))
    }
    #[getter]
    fn literals<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.literals.iter().map(|k| k.bind(py)))
    }
    fn __repr__(&self) -> &str {
        &self.name
    }
    #[pyo3(signature = (head, *args))]
    fn __call__(
        slf: &Bound<'_, Self>,
        head: &Bound<'_, PyAny>,
        args: &Bound<'_, PyTuple>,
    ) -> PyResult<Py<Expr>> {
        let kind = slf.get();
        if !args.is_empty() {
            return Err(PyTypeError::new_err(format!(
                "{} takes 1 argument, the name of a leaf, got {}; a node is built by calling a function",
                kind.name,
                args.len() + 1
            )));
        }
        call_kind(slf, head)
    }
}

pub fn call_kind(kind: &Bound<'_, Kind>, value: &Bound<'_, PyAny>) -> PyResult<Py<Expr>> {
    let k = kind.get();
    if let Ok(s) = value.cast::<PyString>() {
        return make_symbol(kind, s);
    }
    if let Some(v) = accept_literal(k, value)? {
        return make_literal_checked(kind, &v);
    }
    if let Some(e) = lookup_registered(k, value)? {
        return Ok(e);
    }
    Err(PyTypeError::new_err(kind_call_message(k, value)?))
}

#[pyclass(frozen, module = "exprcore", name = "KindFamily")]
pub struct KindFamily {
    pub name: String,
    pub serial: u64,
    pub nparams: Option<usize>,
}

#[pymethods]
impl KindFamily {
    #[getter]
    fn name(&self) -> &str {
        &self.name
    }
    #[getter]
    fn params(&self) -> Option<usize> {
        self.nparams
    }
    fn __repr__(&self) -> String {
        format!("<kind family {}>", self.name)
    }
    #[pyo3(signature = (*params))]
    fn __call__(slf: &Bound<'_, Self>, params: &Bound<'_, PyTuple>) -> PyResult<Py<Kind>> {
        let fam = slf.get();
        let n = params.len();
        match fam.nparams {
            Some(p) if p != n => {
                return Err(PyTypeError::new_err(format!(
                    "{} takes {} parameter{}, got {}",
                    fam.name,
                    p,
                    if p == 1 { "" } else { "s" },
                    n
                )))
            }
            None if n == 0 => {
                return Err(PyTypeError::new_err(format!(
                    "{} takes at least 1 parameter, got 0",
                    fam.name
                )))
            }
            _ => {}
        }
        let mut kinds = Vec::with_capacity(n);
        for p in params.iter() {
            kinds.push(expect_kind(&p)?);
        }
        family_instance(slf, kinds)
    }
}

type FamilyKey = (u64, Vec<u64>);
fn family_map() -> &'static Mutex<HashMap<FamilyKey, Py<Kind>>> {
    static M: OnceLock<Mutex<HashMap<FamilyKey, Py<Kind>>>> = OnceLock::new();
    M.get_or_init(|| Mutex::new(HashMap::new()))
}

pub fn family_instance(fam: &Bound<'_, KindFamily>, kinds: Vec<Py<Kind>>) -> PyResult<Py<Kind>> {
    let py = fam.py();
    let f = fam.get();
    let key: FamilyKey = (f.serial, kinds.iter().map(|k| k.get().serial).collect());
    if let Some(k) = family_map().lock().unwrap().get(&key) {
        return Ok(k.clone_ref(py));
    }
    let name = format!(
        "{}({})",
        f.name,
        kinds.iter().map(|k| k.get().name.clone()).collect::<Vec<_>>().join(", ")
    );
    let is_run = crate::globals::is_many(fam);
    let kind = Py::new(
        py,
        Kind::new_plain(name, None, None, Some(fam.clone().unbind()), kinds, vec![], None, is_run, false),
    )?;
    let mut m = family_map().lock().unwrap();
    let entry = m.entry(key).or_insert(kind);
    Ok(entry.clone_ref(py))
}

pub fn expect_kind(obj: &Bound<'_, PyAny>) -> PyResult<Py<Kind>> {
    match obj.cast::<Kind>() {
        Ok(k) => Ok(k.clone().unbind()),
        Err(_) => Err(PyTypeError::new_err(format!("expected a kind, got {}", repr_of(obj)?))),
    }
}

#[pyclass(frozen, module = "exprcore", name = "Symbol")]
pub struct SymbolMarker {
    pub kind: Py<Kind>,
}

#[pymethods]
impl SymbolMarker {
    #[new]
    fn new(kind: &Bound<'_, PyAny>) -> PyResult<Self> {
        Ok(SymbolMarker { kind: expect_kind(kind)? })
    }
    #[getter]
    fn kind(&self, py: Python<'_>) -> Py<Kind> {
        self.kind.clone_ref(py)
    }
    fn __repr__(&self) -> String {
        format!("Symbol({})", self.kind.get().name)
    }
}

type FnKey = (Vec<u64>, u64);
fn function_kind_map() -> &'static Mutex<HashMap<FnKey, Py<Kind>>> {
    static M: OnceLock<Mutex<HashMap<FnKey, Py<Kind>>>> = OnceLock::new();
    M.get_or_init(|| Mutex::new(HashMap::new()))
}

/// The interned function kind, after checking the inputs and output.
pub fn function_kind(py: Python<'_>, inputs: Vec<Py<Kind>>, output: Py<Kind>) -> PyResult<Py<Kind>> {
    let n = inputs.len();
    for (i, k) in inputs.iter().enumerate() {
        let kk = k.get();
        if kk.is_run {
            if kk.params.first().map(|p| p.get().is_run).unwrap_or(false) {
                return Err(PyTypeError::new_err(format!(
                    "{} is a run of runs, which is not supported",
                    kk.name
                )));
            }
            if i + 1 != n {
                return Err(PyTypeError::new_err(format!(
                    "a run can only be the last input, got {} at position {}",
                    kk.name, i
                )));
            }
        }
    }
    if output.get().is_run {
        return Err(PyTypeError::new_err(format!(
            "a function cannot return a run, got {}",
            output.get().name
        )));
    }
    let key: FnKey = (inputs.iter().map(|k| k.get().serial).collect(), output.get().serial);
    if let Some(k) = function_kind_map().lock().unwrap().get(&key) {
        return Ok(k.clone_ref(py));
    }
    let names: Vec<String> = inputs.iter().map(|k| k.get().name.clone()).collect();
    let inner = if names.len() == 1 {
        format!("({},)", names[0])
    } else {
        format!("({})", names.join(", "))
    };
    let name = format!("FunctionKind({}, {})", inner, output.get().name);
    let kind = Py::new(
        py,
        Kind::new_plain(name, Some(inputs), Some(output), None, vec![], vec![], None, false, false),
    )?;
    let mut m = function_kind_map().lock().unwrap();
    let entry = m.entry(key).or_insert(kind);
    Ok(entry.clone_ref(py))
}

#[pyfunction(name = "FunctionKind")]
pub fn function_kind_py(
    py: Python<'_>,
    inputs: &Bound<'_, PyAny>,
    output: &Bound<'_, PyAny>,
) -> PyResult<Py<Kind>> {
    let tuple = match inputs.cast_exact::<PyTuple>() {
        Ok(t) => t,
        Err(_) => {
            return Err(PyTypeError::new_err(format!(
                "FunctionKind: inputs must be a tuple of kinds, got {}",
                repr_of(inputs)?
            )))
        }
    };
    let mut ks = Vec::with_capacity(tuple.len());
    for i in tuple.iter() {
        ks.push(expect_kind(&i)?);
    }
    let out = expect_kind(output)?;
    function_kind(py, ks, out)
}

#[pyfunction]
#[pyo3(signature = (name, literals = None, literal_sort_key = None))]
pub fn declare_kind(
    py: Python<'_>,
    name: &Bound<'_, PyAny>,
    literals: Option<&Bound<'_, PyAny>>,
    literal_sort_key: Option<&Bound<'_, PyAny>>,
) -> PyResult<Py<Kind>> {
    let name = name.cast::<PyString>()?.to_string();
    let mut types: Vec<Py<PyType>> = Vec::new();
    if let Some(l) = literals {
        if let Ok(t) = l.cast::<PyType>() {
            types.push(t.clone().unbind());
        } else if let Ok(tup) = l.cast::<PyTuple>() {
            for item in tup.iter() {
                match item.cast::<PyType>() {
                    Ok(t) => types.push(t.clone().unbind()),
                    Err(_) => {
                        return Err(PyTypeError::new_err(format!(
                            "{}: literals must be a type or a tuple of types, got {}",
                            name,
                            repr_of(l)?
                        )))
                    }
                }
            }
        } else {
            return Err(PyTypeError::new_err(format!(
                "{}: literals must be a type or a tuple of types, got {}",
                name,
                repr_of(l)?
            )));
        }
    }
    let str_type = py.get_type::<PyString>();
    for t in &types {
        if t.bind(py).is_subclass(&str_type)? {
            return Err(PyValueError::new_err(format!(
                "{}: str cannot be a literal type, since a str names a symbol",
                name
            )));
        }
    }
    let key = match literal_sort_key {
        None => None,
        Some(k) if k.is_none() => None,
        Some(k) => {
            if !k.is_callable() {
                return Err(PyTypeError::new_err(format!(
                    "{}: literal_sort_key must be a function of the value of a literal, got {}",
                    name,
                    repr_of(k)?
                )));
            }
            Some(k.clone().unbind())
        }
    };
    let int_type = py.get_type::<pyo3::types::PyInt>();
    let int_literals = types.iter().any(|t| t.bind(py).is(&int_type));
    Py::new(
        py,
        Kind::new_plain(name, None, None, None, vec![], types, key, false, int_literals),
    )
}

#[pyfunction]
#[pyo3(signature = (name, params = None))]
pub fn declare_kind_family(
    py: Python<'_>,
    name: &Bound<'_, PyAny>,
    params: Option<&Bound<'_, PyAny>>,
) -> PyResult<Py<KindFamily>> {
    let name = name.cast::<PyString>()?.to_string();
    let nparams = match params {
        None => None,
        Some(p) if p.is_none() => None,
        Some(p) => {
            let idx = p.call_method0(pyo3::intern!(py, "__index__")).map_err(|_| {
                PyTypeError::new_err(format!(
                    "'{}' object cannot be interpreted as an integer",
                    type_name(p).unwrap_or_default()
                ))
            })?;
            let v: i64 = idx.extract()?;
            if v < 1 {
                return Err(PyValueError::new_err(format!(
                    "{}: params must be at least 1, got {}",
                    name, v
                )));
            }
            Some(v as usize)
        }
    };
    Py::new(py, KindFamily { name, serial: next_kind_serial(), nparams })
}

#[pyfunction]
pub fn _print_fractions_as_rational(kind: &Bound<'_, Kind>) {
    kind.get().rational.store(true, AtOrd::Relaxed);
}

#[pyfunction]
pub fn _calling_with_returns(
    kind: &Bound<'_, PyAny>,
    value: &Bound<'_, PyAny>,
    expr: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let kind = kind.cast::<Kind>()?;
    let expr = expr.cast::<Expr>()?;
    if !expr.get().kind.bind(kind.py()).is(kind) {
        return Err(PyTypeError::new_err(format!(
            "expected {}, got {}",
            kind.get().name,
            repr_of(expr.as_any())?
        )));
    }
    let k = kind.get();
    let py = kind.py();
    let mut reg = k.registered.lock().unwrap();
    // The first registration of a value stands, as in the reference; nothing is dropped while
    // the lock is held (a __del__ may call the kind).
    if reg.iter().any(|entry| entry.0.bind(py).is(value)) {
        return Ok(());
    }
    reg.push((value.clone().unbind(), expr.clone().unbind()));
    Ok(())
}
