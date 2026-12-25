use std::iter::successors;
use std::sync::OnceLock;

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyTuple, PyType};

use crate::expr::{label, new_application, ApplicationDigest, Expr, View};
use crate::kinds::{same_kind, KindRef};
use crate::literals::literal_constant_arguments;
use crate::support::describe;

type Converter = for<'py> fn(KindRef, &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, Expr>>>;

static CONVERTER: OnceLock<Converter> = OnceLock::new();

pub(crate) fn set_converter(converter: Converter) {
    CONVERTER.get_or_init(|| converter);
}

pub(crate) fn converted<'py>(expected: KindRef, value: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, Expr>>> {
    match CONVERTER.get() {
        Some(convert) => convert(expected, value),
        None => Ok(None),
    }
}

struct ArgumentType {
    argument_type: Py<PyType>,
    handler: Py<PyAny>,
    next: OnceLock<Box<ArgumentType>>,
}

static ARGUMENT_TYPES: OnceLock<Box<ArgumentType>> = OnceLock::new();

#[pyfunction]
fn _register_argument_type(argument_type: &Bound<'_, PyType>, handler: &Bound<'_, PyAny>) -> PyResult<()> {
    if argument_type.is(argument_type.py().get_type::<Expr>()) {
        return Err(PyValueError::new_err("an expression is an argument already, so its type takes no handler"));
    }
    if !handler.is_callable() {
        return Err(PyTypeError::new_err(format!(
            "the handler for arguments of type {} must be callable, got {}",
            argument_type.name()?,
            describe(handler)
        )));
    }
    let mut registered = Box::new(ArgumentType {
        argument_type: argument_type.clone().unbind(),
        handler: handler.clone().unbind(),
        next: OnceLock::new(),
    });
    let mut place = &ARGUMENT_TYPES;
    while let Err(refused) = place.set(registered) {
        registered = refused;
        let earlier = place.get().expect("a place that refuses a value holds one");
        if earlier.argument_type.is(argument_type) {
            return Err(PyValueError::new_err(format!(
                "a handler for arguments of type {} is already registered",
                argument_type.name()?
            )));
        }
        place = &earlier.next;
    }
    Ok(())
}

fn handler_for(arg: &Bound<'_, PyAny>) -> Option<&'static Py<PyAny>> {
    successors(ARGUMENT_TYPES.get(), |registered| registered.next.get())
        .find(|registered| registered.argument_type.as_ptr() == arg.get_type_ptr().cast())
        .map(|registered| &registered.handler)
}

fn handler_among(args: &Bound<'_, PyTuple>, start: usize) -> Option<&'static Py<PyAny>> {
    ARGUMENT_TYPES.get()?;
    args.iter_borrowed().skip(start).find_map(|arg| handler_for(&arg))
}

#[inline]
pub(crate) fn has_a_handler(arg: &Bound<'_, PyAny>) -> bool {
    handler_for(arg).is_some()
}

pub(crate) enum NotBuilt {
    Error(PyErr),
    HasHandler(&'static Py<PyAny>),
}

impl From<PyErr> for NotBuilt {
    fn from(error: PyErr) -> Self {
        NotBuilt::Error(error)
    }
}

pub(crate) fn stop_at_a_handler(args: &Bound<'_, PyTuple>, start: usize) -> Result<(), NotBuilt> {
    handler_among(args, start).map_or(Ok(()), |handler| Err(NotBuilt::HasHandler(handler)))
}

#[inline]
pub(crate) fn built_or_handled<'py>(
    built: Result<Bound<'py, Expr>, NotBuilt>,
    called: &Bound<'py, PyAny>,
    args: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, PyAny>> {
    match built {
        Ok(e) => Ok(e.into_any()),
        Err(NotBuilt::HasHandler(handler)) => handler.bind(args.py()).call1((called, args)),
        Err(NotBuilt::Error(error)) => Err(error),
    }
}

const NODES_PRINTED_IN_AN_ERROR: usize = 1000;

fn has_too_many_nodes(e: &Bound<'_, Expr>) -> PyResult<bool> {
    let py = e.py();
    let mut count = 1;
    let mut pending = vec![e.clone()];
    while let Some(e) = pending.pop() {
        if let View::Apply { head, args } = e.get().view(py) {
            count += 1 + args.len();
            if count > NODES_PRINTED_IN_AN_ERROR {
                return Ok(true);
            }
            pending.push(head.clone());
            for arg in args.iter() {
                pending.push(arg.cast_into()?);
            }
        }
    }
    Ok(false)
}

fn shortened(e: &Bound<'_, Expr>) -> PyResult<Option<String>> {
    if !has_too_many_nodes(e)? {
        return Ok(None);
    }
    let mut innermost = e.clone();
    while let View::Apply { head, .. } = innermost.clone().get().view(e.py()) {
        innermost = head.clone();
    }
    Ok(Some(format!("{}(...)", label(&innermost)?)))
}

fn printed_head(head: &Bound<'_, Expr>) -> PyResult<String> {
    shortened(head)?.map_or_else(|| label(head), Ok)
}

pub(crate) fn printed_argument(arg: &Bound<'_, Expr>) -> PyResult<String> {
    shortened(arg)?.map_or_else(|| Ok(arg.repr()?.to_string()), Ok)
}

fn wrong_kind(head: &Bound<'_, Expr>, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    match printed_head(head) {
        Ok(label) => wrong_kind_for(&label, expected, arg),
        Err(error) => error,
    }
}

pub(crate) fn wrong_kind_for(label: &str, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    let text = (|| -> PyResult<String> {
        if let Ok(e) = arg.cast_exact::<Expr>() {
            let got = e.get().kind_data().name();
            return Ok(format!("{label} expects {}, got {got}: {}", expected.name(), printed_argument(e)?));
        }
        let got = arg.get_type().name()?;
        let hint = literal_constant_arguments(expected, arg).map_or(String::new(), |written| {
            format!("; literal_constant({written}) is the expression that holds it")
        });
        Ok(format!("{label} expects {}, got {got}: {}{hint}", expected.name(), arg.repr()?))
    })();
    match text {
        Ok(text) => PyTypeError::new_err(text),
        Err(error) => error,
    }
}

fn check_symbols(
    head: &Bound<'_, Expr>,
    inputs: &[KindRef],
    symbols: &[bool],
    args: &Bound<'_, PyTuple>,
) -> PyResult<()> {
    for (position, &only_symbol) in symbols.iter().enumerate() {
        if !only_symbol {
            continue;
        }
        let arg = args.get_borrowed_item(position)?;
        let arg = arg.cast_exact::<Expr>()?.to_owned();
        if !arg.get().is_symbol() {
            let kind = inputs[position].name();
            return Err(PyTypeError::new_err(format!(
                "{} expects a {kind} symbol, got {kind}: {}",
                printed_head(head)?,
                printed_argument(&arg)?
            )));
        }
    }
    Ok(())
}

fn apply_after<'py, E: From<PyErr>>(
    head: &Bound<'py, Expr>,
    args: &Bound<'py, PyTuple>,
    look_for_a_handler: impl Fn(usize) -> Result<(), E>,
) -> Result<Bound<'py, Expr>, E> {
    let py = args.py();
    let expr = head.get();
    let kind = expr.kind_data();
    let Some(sig) = kind.signature() else {
        look_for_a_handler(0)?;
        return Err(PyTypeError::new_err(format!(
            "{} is of kind {}, which is not a function kind, so it cannot be called",
            printed_head(head)?,
            kind.name()
        )).into());
    };
    let fixed = sig.fixed();
    let given = args.len();
    if given < fixed || (!sig.has_run() && given > fixed) {
        look_for_a_handler(0)?;
        let expected = if sig.has_run() { format!("at least {fixed}") } else { fixed.to_string() };
        return Err(PyTypeError::new_err(format!(
            "{} takes {} arguments, got {}",
            printed_head(head)?,
            expected,
            given
        )).into());
    }
    let mut new_args: Option<Vec<Bound<'py, PyAny>>> = None;
    let mut digest = ApplicationDigest::of_head(expr);
    for (position, arg) in args.iter_borrowed().enumerate() {
        let expected = sig.input_at(position);
        match arg.cast_exact::<Expr>() {
            Ok(expr_arg) if same_kind(expr_arg.get().kind_data(), expected) => {
                digest.add_argument(expr_arg.get());
                if let Some(new_args) = new_args.as_mut() {
                    new_args.push(arg.to_owned());
                }
            }
            Ok(_) => {
                if new_args.is_none() {
                    look_for_a_handler(position)?;
                }
                return Err(wrong_kind(head, expected, &arg).into());
            }
            Err(_) => {
                if new_args.is_none() {
                    look_for_a_handler(position)?;
                }
                let Some(node) = converted(expected, &arg)? else {
                    return Err(wrong_kind(head, expected, &arg).into());
                };
                digest.add_argument(node.get());
                new_args
                    .get_or_insert_with(|| args.iter().take(position).collect())
                    .push(node.into_any());
            }
        }
    }
    let args = match new_args {
        Some(new_args) => PyTuple::new(py, new_args)?,
        None => args.clone(),
    };
    if let View::Declared { symbols: Some(symbols), .. } = expr.view(py) {
        check_symbols(head, sig.inputs(), symbols, &args)?;
    }
    Ok(new_application(sig.output(), head, args, digest)?)
}

pub(crate) fn takes_only(head: &Bound<'_, Expr>, arg: &Bound<'_, Expr>) -> bool {
    let Some(sig) = head.get().kind_data().signature() else {
        return false;
    };
    let takes_one = sig.fixed() == 1 || (sig.has_run() && sig.fixed() == 0);
    takes_one && same_kind(sig.input_at(0), arg.get().kind_data()) && match head.get().view(head.py()) {
        View::Declared { symbols: Some(symbols), .. } => !symbols[0] || arg.get().is_symbol(),
        _ => true,
    }
}

pub(crate) fn apply<'py>(head: &Bound<'py, Expr>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
    apply_after(head, args, |_| Ok(()))
}

#[pymethods]
impl Expr {
    #[pyo3(signature = (*args))]
    fn __call__<'py>(slf: &Bound<'py, Self>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, PyAny>> {
        let built = apply_after(slf, args, |position| stop_at_a_handler(args, position));
        built_or_handled(built, slf, args)
    }
}

pub(crate) fn add_to_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(_register_argument_type, m)?)
}
