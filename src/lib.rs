//! exprcore._core: the compiled core of exprcore.

use std::sync::atomic::Ordering as AtOrd;

use pyo3::prelude::*;

#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;
use pyo3::types::{PyBool, PySet, PyString, PyTuple};

mod expr;
mod functions;
mod globals;
mod kinds;
mod normalise;
mod order;
mod props;
mod rewrite;
mod rules;
mod util;

use expr::{new_constant, Expr};
use kinds::{family_instance, next_kind_serial, Kind, KindFamily, SymbolMarker};

fn init_globals(py: Python<'_>) -> PyResult<()> {
    if globals::GLOBALS.get().is_some() {
        return Ok(());
    }
    let bool_kind = Py::new(
        py,
        Kind::new_plain("BoolKind".into(), None, None, None, vec![], vec![], None, false, false),
    )?;
    let true_ = new_constant(py, bool_kind.clone_ref(py), &PyString::new(py, "true"), None)?;
    let false_ = new_constant(py, bool_kind.clone_ref(py), &PyString::new(py, "false"), None)?;
    {
        let mut reg = bool_kind.get().registered.lock().unwrap();
        reg.push((PyBool::new(py, true).to_owned().into_any().unbind(), true_.clone_ref(py)));
        reg.push((PyBool::new(py, false).to_owned().into_any().unbind(), false_.clone_ref(py)));
    }
    let serial = next_kind_serial();
    globals::MANY_SERIAL.store(serial, AtOrd::Relaxed);
    let many = Py::new(py, KindFamily { name: "Many".into(), serial, nparams: Some(1) })?;
    let many_bool = family_instance(many.bind(py), vec![bool_kind.clone_ref(py)])?;
    let awaiting = PySet::empty(py)?.unbind();
    // A temporary Globals so declarations can see true and BoolKind.
    let tmp = globals::Globals {
        bool_kind: bool_kind.clone_ref(py),
        true_: true_.clone_ref(py),
        false_: false_.clone_ref(py),
        many: many.clone_ref(py),
        and_: true_.clone_ref(py),
        or_: true_.clone_ref(py),
        not_: true_.clone_ref(py),
        awaiting: awaiting.clone_ref(py),
    };
    let _ = globals::GLOBALS.set(tmp);
    let decl = |name: &str, param: &Py<Kind>| -> PyResult<Py<Expr>> {
        let params = PyTuple::new(py, [param.bind(py)])?;
        functions::make_function(
            py,
            &PyString::new(py, name),
            &params,
            bool_kind.bind(py).as_any(),
            Some(true_.bind(py).as_any()),
            true,
            false,
        )
    };
    let and_ = decl("And", &many_bool)?;
    let or_ = decl("Or", &many_bool)?;
    let not_ = decl("Not", &bool_kind)?;
    // Globals is set once; And, Or and Not are reached through the module.
    let _ = (and_.clone_ref(py), or_.clone_ref(py), not_.clone_ref(py));
    LOGIC.get_or_init(|| (and_, or_, not_));
    Ok(())
}

static LOGIC: std::sync::OnceLock<(Py<Expr>, Py<Expr>, Py<Expr>)> = std::sync::OnceLock::new();

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let py = m.py();
    init_globals(py)?;
    let g = globals::g();
    let (and_, or_, not_) = LOGIC.get().unwrap();
    m.add_class::<Expr>()?;
    m.add_class::<Kind>()?;
    m.add_class::<KindFamily>()?;
    m.add_class::<SymbolMarker>()?;
    m.add_function(wrap_pyfunction!(rules::_rule_fields, m)?)?;
    m.add_function(wrap_pyfunction!(globals::_set_evaluate, m)?)?;
    m.add_function(wrap_pyfunction!(props::_property_flag, m)?)?;
    m.add("Symbol", py.get_type::<SymbolMarker>())?;
    m.add("BoolKind", g.bool_kind.clone_ref(py))?;
    m.add("true", g.true_.clone_ref(py))?;
    m.add("false", g.false_.clone_ref(py))?;
    m.add("Many", g.many.clone_ref(py))?;
    m.add("And", and_.clone_ref(py))?;
    m.add("Or", or_.clone_ref(py))?;
    m.add("Not", not_.clone_ref(py))?;
    m.add("names_awaiting_a_domain", g.awaiting.clone_ref(py))?;
    m.add_function(wrap_pyfunction!(kinds::function_kind_py, m)?)?;
    m.add_function(wrap_pyfunction!(kinds::declare_kind, m)?)?;
    m.add_function(wrap_pyfunction!(kinds::declare_kind_family, m)?)?;
    m.add_function(wrap_pyfunction!(kinds::_print_fractions_as_rational, m)?)?;
    m.add_function(wrap_pyfunction!(kinds::_calling_with_returns, m)?)?;
    m.add_function(wrap_pyfunction!(functions::declare_function, m)?)?;
    m.add_function(wrap_pyfunction!(functions::declare_constant, m)?)?;
    m.add_function(wrap_pyfunction!(functions::domain, m)?)?;
    m.add_function(wrap_pyfunction!(functions::domain_of, m)?)?;
    m.add_function(wrap_pyfunction!(functions::lambda_py, m)?)?;
    m.add_function(wrap_pyfunction!(functions::is_lambda, m)?)?;
    m.add_function(wrap_pyfunction!(functions::set_operator, m)?)?;
    m.add_function(wrap_pyfunction!(order::_compare_expressions, m)?)?;
    m.add_function(wrap_pyfunction!(props::declare_property, m)?)?;
    m.add_function(wrap_pyfunction!(props::declare_properties, m)?)?;
    m.add_function(wrap_pyfunction!(props::flat, m)?)?;
    m.add_function(wrap_pyfunction!(props::unordered, m)?)?;
    m.add_function(wrap_pyfunction!(props::is_flat, m)?)?;
    m.add_function(wrap_pyfunction!(props::is_unordered, m)?)?;
    m.add_function(wrap_pyfunction!(props::step, m)?)?;
    m.add_function(wrap_pyfunction!(rules::rule, m)?)?;
    m.add_function(wrap_pyfunction!(rules::property_rules, m)?)?;
    m.add_function(wrap_pyfunction!(normalise::normalise, m)?)?;
    m.add_function(wrap_pyfunction!(normalise::apply_property_steps, m)?)?;
    m.add_function(wrap_pyfunction!(props::is_property, m)?)?;
    m.add_function(wrap_pyfunction!(props::_enable_properties, m)?)?;
    m.add_function(wrap_pyfunction!(rewrite::rewrite, m)?)?;
    m.add_function(wrap_pyfunction!(rewrite::_has_a_value, m)?)?;
    Ok(())
}
