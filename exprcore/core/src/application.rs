use std::sync::OnceLock;

use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;

use crate::expr::{label, new_application, ApplicationDigest, Expr, View};
use crate::kinds::{same_kind, KindRef};
use crate::literals::literal_constant_arguments;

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

fn wrong_kind(head: &Bound<'_, Expr>, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    match label(head) {
        Ok(label) => wrong_kind_for(&label, expected, arg),
        Err(error) => error,
    }
}

pub(crate) fn wrong_kind_for(label: &str, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    let text = (|| -> PyResult<String> {
        let (got, written) = match arg.cast_exact::<Expr>() {
            Ok(expr) => (expr.get().kind_data().name().to_string(), None),
            Err(_) => (arg.get_type().name()?.to_string(), literal_constant_arguments(expected, arg)),
        };
        let hint = written.map_or(String::new(), |written| {
            format!("; literal_constant({written}) is the expression that holds it")
        });
        Ok(format!(
            "{} expects {}, got {}: {}{}",
            label,
            expected.name(),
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
        if !arg.cast_exact::<Expr>().is_ok_and(|arg| arg.get().is_symbol()) {
            let kind = inputs[position].name();
            return Err(PyTypeError::new_err(format!(
                "{} expects a {} symbol, got {}: {}",
                label(head)?,
                kind,
                kind,
                arg.repr()?
            )));
        }
    }
    Ok(())
}

pub(crate) fn apply<'py>(head: &Bound<'py, Expr>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
    let py = args.py();
    let expr = head.get();
    let kind = expr.kind_data();
    let Some(sig) = kind.signature() else {
        return Err(PyTypeError::new_err(format!(
            "{} is of kind {}, which is not a function kind, so it cannot be called",
            label(head)?,
            kind.name()
        )));
    };
    let fixed = sig.fixed();
    let given = args.len();
    if given < fixed || (!sig.has_run() && given > fixed) {
        let expected = if sig.has_run() { format!("at least {fixed}") } else { fixed.to_string() };
        return Err(PyTypeError::new_err(format!(
            "{} takes {} arguments, got {}",
            label(head)?,
            expected,
            given
        )));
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
            Ok(_) => return Err(wrong_kind(head, expected, &arg)),
            Err(_) => {
                let Some(node) = converted(expected, &arg)? else {
                    return Err(wrong_kind(head, expected, &arg));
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
    new_application(sig.output(), head, args, digest)
}

#[pymethods]
impl Expr {
    #[pyo3(signature = (*args))]
    fn __call__<'py>(slf: &Bound<'py, Self>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
        apply(slf, args)
    }
}
