mod application;
mod declared;
mod expr;
mod kinds;
mod literal_constants;
mod literals;
mod macros;
mod operators;
mod order;
mod plain_values;
mod repr;
mod support;

use std::collections::HashMap;
use std::sync::Mutex;

use pyo3::prelude::*;

#[pymodule(name = "_compiled")]
fn compiled_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<expr::Expr>()?;
    m.add_class::<kinds::Kind>()?;
    m.add_class::<literals::Literal>()?;
    m.add_class::<literals::LiteralDeclaration>()?;
    m.add_class::<kinds::KindFamily>()?;
    m.add_class::<declared::SymbolMarker>()?;
    m.add_class::<macros::FunctionMacro>()?;
    let many = kinds::MANY.get_or_try_init(m.py(), || {
        Py::new(
            m.py(),
            kinds::KindFamily { name: "Many".into(), params: Some(1), instances: Mutex::new(HashMap::new()) },
        )
    })?;
    m.add("Many", many.clone_ref(m.py()))?;
    m.add_function(wrap_pyfunction!(order::compare_expressions_py, m)?)?;
    m.add_function(wrap_pyfunction!(kinds::declare_kind, m)?)?;
    m.add_function(wrap_pyfunction!(kinds::declare_kind_family, m)?)?;
    m.add_function(wrap_pyfunction!(kinds::function_kind_py, m)?)?;
    m.add_function(wrap_pyfunction!(declared::declare_function, m)?)?;
    m.add_function(wrap_pyfunction!(declared::declare_constant, m)?)?;
    m.add_function(wrap_pyfunction!(operators::set_operator, m)?)?;
    m.add_function(wrap_pyfunction!(expr::symbol, m)?)?;
    m.add_function(wrap_pyfunction!(expr::symbols, m)?)?;
    m.add_function(wrap_pyfunction!(macros::declare_function_macro, m)?)?;
    m.add_function(wrap_pyfunction!(literals::declare_literal, m)?)?;
    m.add_function(wrap_pyfunction!(literals::literal_declarations, m)?)?;
    m.add_function(wrap_pyfunction!(literal_constants::literal_constant, m)?)?;
    m.add_function(wrap_pyfunction!(plain_values::accept_plain_values, m)?)?;
    m.add_function(wrap_pyfunction!(plain_values::accepts_plain_values, m)?)?;
    m.add_function(wrap_pyfunction!(declared::_is_function_declaration, m)?)?;
    Ok(())
}
