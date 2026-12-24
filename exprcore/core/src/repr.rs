use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::PyString;

use crate::expr::{Expr, Form};
use crate::kinds::KindRef;
use crate::literals::declaration_for;
use crate::support::describe;

pub(crate) enum Piece<'py> {
    Text(&'static str),
    Expr(Bound<'py, Expr>),
}

pub(crate) fn literal_repr(kind: KindRef, value: &Bound<'_, PyAny>) -> PyResult<String> {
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

pub(crate) fn expr_repr(py: Python<'_>, root: &Expr) -> PyResult<String> {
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
