use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::PyString;

use crate::expr::{Expr, View};
use crate::kinds::KindRef;
use crate::literals::printer_for;
use crate::support::describe;

enum Piece<'py> {
    Text(&'static str),
    Expr(Bound<'py, Expr>),
}

fn literal_repr(kind: KindRef, value: &Bound<'_, PyAny>) -> PyResult<String> {
    let Some(function) = printer_for(kind, value) else {
        return Ok(value.repr()?.to_cow()?.into_owned());
    };
    let text = function.bind(value.py()).call1((value,))?;
    match text.cast_exact::<PyString>() {
        Ok(text) => Ok(text.to_cow()?.into_owned()),
        Err(_) => Err(PyTypeError::new_err(format!(
            "{}: print_literal turned {} into {}, which is not a str",
            kind.name(),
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
            match e.view(py) {
                View::Symbol { name } | View::Declared { name, .. } => {
                    text.push_str(&name.to_cow()?)
                }
                View::Literal { value } => text.push_str(&literal_repr(e.kind_data(), value)?),
                View::Apply { head, args } => {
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
                    pending.push(Piece::Expr(head.clone()));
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

#[pymethods]
impl Expr {
    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        expr_repr(py, self)
    }
}
