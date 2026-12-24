use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;

use crate::expr::{new_application, ApplicationDigest, Expr, View};
use crate::kinds::{same_kind, KindRef};
use crate::literals::{is_literal_type_of, Literal};
use crate::plain_values::literal_constant_for_plain_value;
use crate::support::describe;

fn wrong_kind(py: Python<'_>, head: &Expr, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    match head.label(py) {
        Ok(label) => wrong_kind_for(&label, expected, arg),
        Err(error) => error,
    }
}

pub(crate) fn wrong_kind_for(label: &str, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    let text = (|| -> PyResult<String> {
        let got = match arg.cast_exact::<Expr>() {
            Ok(expr) => expr.get().kind_data().name().to_string(),
            Err(_) => arg.get_type().name()?.to_string(),
        };
        let written = match arg.cast_exact::<Literal>() {
            Ok(literal) if same_kind(literal.get().kind_data(), expected) => Some(describe(arg)),
            Err(_) if arg.cast_exact::<Expr>().is_err() && is_literal_type_of(expected, arg) => {
                Some(format!("{}, {}", describe(arg), expected.name()))
            }
            _ => None,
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
            let kind = inputs[position].name();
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

pub(crate) fn apply<'py>(head: &Bound<'py, Expr>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
    let py = args.py();
    let expr = head.get();
    let kind = expr.kind_data();
    let Some(sig) = kind.signature() else {
        return Err(PyTypeError::new_err(format!(
            "{} is of kind {}, which is not a function kind, so it cannot be called",
            expr.label(py)?,
            kind.name()
        )));
    };
    let fixed = sig.fixed();
    let given = args.len();
    if given < fixed || (!sig.has_run() && given > fixed) {
        let expected = if sig.has_run() { format!("at least {fixed}") } else { fixed.to_string() };
        return Err(PyTypeError::new_err(format!(
            "{} takes {} arguments, got {}",
            expr.label(py)?,
            expected,
            given
        )));
    }
    let mut converted: Option<Vec<Bound<'py, PyAny>>> = None;
    let mut digest = ApplicationDigest::of_head(expr);
    for (position, arg) in args.iter_borrowed().enumerate() {
        let expected = sig.input_at(position);
        match arg.cast_exact::<Expr>() {
            Ok(expr_arg) if same_kind(expr_arg.get().kind_data(), expected) => {
                digest.add_argument(expr_arg.get());
                if let Some(converted) = converted.as_mut() {
                    converted.push(arg.to_owned());
                }
            }
            Ok(_) => return Err(wrong_kind(py, expr, expected, &arg)),
            Err(_) => {
                let Some(node) = literal_constant_for_plain_value(expected, &arg)? else {
                    return Err(wrong_kind(py, expr, expected, &arg));
                };
                digest.add_argument(node.get());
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
    if let View::Declared { symbols: Some(symbols), .. } = expr.view(py) {
        check_symbols(py, expr, sig.inputs(), symbols, &args)?;
    }
    new_application(sig.output(), head, args, digest)
}
