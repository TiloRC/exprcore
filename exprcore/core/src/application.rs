use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::PyTuple;

use crate::expr::{Expr, Form};
use crate::kinds::{same_kind, KindRef};
use crate::literals::{declaration_for, Literal};
use crate::plain_values::literal_constant_for_plain_value;
use crate::support::{describe, mix};

pub(crate) fn wrong_kind(py: Python<'_>, head: &Expr, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
    match head.label(py) {
        Ok(label) => wrong_kind_for(&label, expected, arg),
        Err(error) => error,
    }
}

pub(crate) fn wrong_kind_for(label: &str, expected: KindRef, arg: &Bound<'_, PyAny>) -> PyErr {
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

pub(crate) fn check_symbols(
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

pub(crate) fn apply<'py>(head: &Bound<'py, Expr>, args: &Bound<'py, PyTuple>) -> PyResult<Bound<'py, Expr>> {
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
