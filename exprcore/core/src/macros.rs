use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyString, PyTuple};

use crate::application::{apply, wrong_kind_for};
use crate::expr::{Expr, Form};
use crate::kinds::{run_element, same_kind, KindRef};
use crate::plain_values::literal_constant_for_plain_value;
use crate::support::describe;

pub(crate) enum Step {
    Parameter(usize),
    Constant(Py<Expr>),
    Apply(usize),
}

#[pyclass(frozen, module = "exprcore")]
pub(crate) struct FunctionMacro {
    pub(crate) name: Py<PyString>,
    pub(crate) params: Py<PyTuple>,
    pub(crate) kinds: Box<[KindRef]>,
    pub(crate) body: Py<Expr>,
    pub(crate) steps: Box<[Step]>,
}

pub(crate) fn is_parameter(e: &Bound<'_, Expr>, parameter: &Bound<'_, Expr>) -> PyResult<bool> {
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

pub(crate) fn position_among<'py>(e: &Bound<'py, Expr>, params: &Bound<'py, PyTuple>) -> PyResult<Option<usize>> {
    for (position, parameter) in params.iter().enumerate() {
        if is_parameter(e, parameter.cast_exact::<Expr>()?)? {
            return Ok(Some(position));
        }
    }
    Ok(None)
}

pub(crate) fn add_steps_without_checking_depth<'py>(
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

pub(crate) fn add_steps<'py>(e: &Bound<'py, Expr>, params: &Bound<'py, PyTuple>, steps: &mut Vec<Step>) -> PyResult<()> {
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

pub(crate) fn expand<'py>(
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

pub(crate) fn symbol_not_among<'py>(body: &Bound<'py, Expr>, params: &Bound<'py, PyTuple>) -> PyResult<Option<Bound<'py, Expr>>> {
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
pub(crate) fn declare_function_macro<'py>(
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
