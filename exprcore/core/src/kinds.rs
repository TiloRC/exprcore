use std::collections::HashMap;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{LazyLock, Mutex, PoisonError};

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::sync::{MutexExt, PyOnceLock};
use pyo3::types::PyTuple;

use crate::literals::{declarations_for, value_read, Literal};
use crate::support::{count, describe};

pub(crate) struct KindData {
    pub(crate) id: usize,
    pub(crate) name: String,
    pub(crate) object: PyOnceLock<Py<Kind>>,
    pub(crate) family: Option<Py<KindFamily>>,
    pub(crate) params: Box<[KindRef]>,
    pub(crate) signature: Option<Signature>,
}

pub(crate) struct Signature {
    pub(crate) inputs: Box<[KindRef]>,
    pub(crate) run_element: Option<KindRef>,
    pub(crate) output: KindRef,
}

impl Signature {
    pub(crate) fn fixed(&self) -> usize {
        self.inputs.len() - usize::from(self.run_element.is_some())
    }
}

pub(crate) static MANY: PyOnceLock<Py<KindFamily>> = PyOnceLock::new();

pub(crate) fn run_element(py: Python<'_>, kind: KindRef) -> Option<KindRef> {
    let many = MANY.get(py)?;
    match &kind.family {
        Some(family) if family.is(many) => Some(kind.params[0]),
        _ => None,
    }
}

pub(crate) type KindRef = &'static KindData;

pub(crate) fn same_kind(a: KindRef, b: KindRef) -> bool {
    std::ptr::eq(a, b)
}

pub(crate) static KIND_COUNT: AtomicUsize = AtomicUsize::new(0);

pub(crate) fn new_kind_data(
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

pub(crate) fn kind_object(py: Python<'_>, data: KindRef) -> PyResult<Py<Kind>> {
    let object = data.object.get_or_try_init(py, || Py::new(py, Kind { data }))?;
    Ok(object.clone_ref(py))
}

pub(crate) fn kind_tuple<'py>(py: Python<'py>, kinds: &[KindRef]) -> PyResult<Bound<'py, PyTuple>> {
    let mut objects = Vec::with_capacity(kinds.len());
    for &kind in kinds {
        objects.push(kind_object(py, kind)?);
    }
    PyTuple::new(py, objects)
}

#[pyclass(frozen, module = "exprcore")]
pub(crate) struct Kind {
    pub(crate) data: KindRef,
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

pub(crate) fn expect_kind(obj: &Bound<'_, PyAny>) -> PyResult<KindRef> {
    match obj.cast_exact::<Kind>() {
        Ok(kind) => Ok(kind.get().data),
        Err(_) => Err(PyTypeError::new_err(format!(
            "expected a kind, got {}",
            describe(obj)
        ))),
    }
}

#[pyfunction]
pub(crate) fn declare_kind(py: Python<'_>, name: String) -> PyResult<Py<Kind>> {
    kind_object(py, new_kind_data(name, None, Box::new([]), None))
}

pub(crate) static FUNCTION_KINDS: LazyLock<Mutex<HashMap<Box<[usize]>, KindRef>>> =
    LazyLock::new(|| Mutex::new(HashMap::new()));

pub(crate) fn function_kind_name(inputs: &[KindRef], output: KindRef) -> String {
    let names: Vec<&str> = inputs.iter().map(|kind| kind.name.as_str()).collect();
    let inputs = match names.len() {
        1 => format!("({},)", names[0]),
        _ => format!("({})", names.join(", ")),
    };
    format!("FunctionKind({inputs}, {})", output.name)
}

pub(crate) fn function_kind(py: Python<'_>, inputs: &[KindRef], output: KindRef) -> PyResult<KindRef> {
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
    data.object.get_or_try_init(py, || Py::new(py, Kind { data }))?;
    Ok(data)
}

#[pyfunction(name = "FunctionKind")]
pub(crate) fn function_kind_py(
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
pub(crate) struct KindFamily {
    pub(crate) name: String,
    pub(crate) params: Option<usize>,
    pub(crate) instances: Mutex<HashMap<Box<[usize]>, KindRef>>,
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
pub(crate) fn declare_kind_family(name: String, params: Option<isize>) -> PyResult<KindFamily> {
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
