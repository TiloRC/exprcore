mod application;
mod declared;
mod expr;
mod inference;
mod kinds;
mod literal_constants;
mod literals;
mod macros;
mod operators;
mod order;
mod plain_values;
mod repr;
mod support;

use pyo3::prelude::*;

#[pymodule(name = "_compiled")]
fn compiled_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    expr::set_inequality(operators::inequality);
    application::set_converter(plain_values::literal_constant_for_plain_value);
    kinds::add_to_module(m)?;
    literals::add_to_module(m)?;
    expr::add_to_module(m)?;
    literal_constants::add_to_module(m)?;
    declared::add_to_module(m)?;
    application::add_to_module(m)?;
    order::add_to_module(m)?;
    plain_values::add_to_module(m)?;
    operators::add_to_module(m)?;
    macros::add_to_module(m)?;
    inference::add_to_module(m)
}
