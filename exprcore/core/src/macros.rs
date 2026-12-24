use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyString, PyTuple};

use crate::application::{apply, built_or_handled, converted, stop_at_a_handler, wrong_kind_for};
use crate::expr::{Expr, View};
use crate::kinds::{run_element, same_kind, KindRef};
use crate::support::describe;

enum Step {
    Parameter(usize),
    Constant(Py<Expr>),
    Apply(usize),
}

#[pyclass(frozen, module = "exprcore")]
pub(crate) struct FunctionMacro {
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
    match (e.get().view(e.py()), parameter.get().view(e.py())) {
        (View::Symbol { name: x }, View::Symbol { name: y }) => {
            Ok(same_kind(e.get().kind_data(), parameter.get().kind_data()) && x.as_any().eq(y)?)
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
    match e.get().view(py) {
        View::Symbol { .. } => steps.push(match position_among(e, params)? {
            Some(position) => Step::Parameter(position),
            None => Step::Constant(e.clone().unbind()),
        }),
        View::Apply { head, args } => {
            add_steps(head, params, steps)?;
            for arg in args.iter() {
                add_steps(&arg.cast_into()?, params, steps)?;
            }
            steps.push(Step::Apply(args.len()));
        }
        _ => steps.push(Step::Constant(e.clone().unbind())),
    }
    Ok(())
}

fn add_steps<'py>(e: &Bound<'py, Expr>, params: &Bound<'py, PyTuple>, steps: &mut Vec<Step>) -> PyResult<()> {
    if e.get().is_ground() {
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

fn expand_after<'py, E: From<PyErr>>(
    function: &Bound<'py, FunctionMacro>,
    args: impl ExactSizeIterator<Item = Bound<'py, PyAny>>,
    look_for_a_handler: impl Fn(usize) -> Result<(), E>,
) -> Result<Bound<'py, Expr>, E> {
    let py = function.py();
    let this = function.get();
    if args.len() != this.kinds.len() {
        look_for_a_handler(0)?;
        return Err(PyTypeError::new_err(format!(
            "{} takes {} arguments, got {}",
            this.name.bind(py),
            this.kinds.len(),
            args.len()
        )).into());
    }
    let mut built: Vec<Bound<'py, Expr>> = Vec::with_capacity(this.kinds.len() + this.steps.len());
    let mut has_values = false;
    for (position, (arg, &expected)) in args.zip(this.kinds.iter()).enumerate() {
        let refused = |arg: &Bound<'py, PyAny>| wrong_kind_for(&this.label(py), expected, arg);
        built.push(match arg.cast_into_exact::<Expr>() {
            Ok(expr) if same_kind(expr.get().kind_data(), expected) => expr,
            Ok(expr) => {
                if !has_values {
                    look_for_a_handler(position)?;
                }
                return Err(refused(expr.as_any()).into());
            }
            Err(error) => {
                if !has_values {
                    look_for_a_handler(position)?;
                    has_values = true;
                }
                let arg = error.into_inner();
                converted(expected, &arg)?.ok_or_else(|| refused(&arg))?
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

pub(crate) fn expand<'py>(
    function: &Bound<'py, FunctionMacro>,
    args: impl ExactSizeIterator<Item = Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, Expr>> {
    expand_after(function, args, |_| Ok(()))
}

impl FunctionMacro {
    pub(crate) fn kinds(&self) -> &[KindRef] {
        &self.kinds
    }

    pub(crate) fn label(&self, py: Python<'_>) -> String {
        self.name.bind(py).to_string()
    }
}

#[pymethods]
impl FunctionMacro {
    #[pyo3(signature = (*args))]
    fn __call__<'py>(slf: &Bound<'py, Self>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, PyAny>> {
        let built = expand_after(slf, args.iter(), |position| stop_at_a_handler(args, position));
        built_or_handled(built, slf, args)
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
        self.label(py)
    }
}

fn symbol_not_among<'py>(body: &Bound<'py, Expr>, params: &Bound<'py, PyTuple>) -> PyResult<Option<Bound<'py, Expr>>> {
    let py = body.py();
    let mut pending = vec![body.clone()];
    while let Some(e) = pending.pop() {
        if e.get().is_ground() {
            continue;
        }
        match e.get().view(py) {
            View::Symbol { .. } => {
                if position_among(&e, params)?.is_none() {
                    return Ok(Some(e));
                }
            }
            View::Apply { head, args } => {
                pending.push(head.clone());
                for arg in args.iter() {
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
        if run_element(py, symbol.get().kind_data()).is_some() {
            return Err(PyTypeError::new_err(format!(
                "a parameter of {label} cannot be a run, got {} of kind {}",
                describe(&parameter),
                symbol.get().kind_data().name()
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
        kinds.push(symbol.get().kind_data());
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

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("_FunctionMacro", m.py().get_type::<FunctionMacro>())?;
    m.add("_declare_function_macro", wrap_pyfunction!(declare_function_macro, m)?)
}
