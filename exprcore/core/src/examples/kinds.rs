use pyo3::prelude::*;
use pyo3::types::{PyModule, PyString};

use crate::kinds::{add_to_module, expect_kind, function_kind, kind_object, run_element, same_kind, KindRef, Signature};

fn with_kinds_in_python(example: impl FnOnce(&Bound<'_, PyModule>) -> PyResult<()>) -> PyResult<()> {
    Python::initialize();
    Python::attach(|py| {
        let module = PyModule::new(py, "kinds")?;
        add_to_module(&module)?;
        example(&module)
    })
}

fn declared(module: &Bound<'_, PyModule>, name: &str) -> PyResult<KindRef> {
    expect_kind(&module.getattr("declare_kind")?.call1((name,))?)
}

fn many(module: &Bound<'_, PyModule>, element: KindRef) -> PyResult<KindRef> {
    expect_kind(&module.getattr("Many")?.call1((kind_object(module.py(), element)?,))?)
}

#[test]
fn a_kind_arrives_from_python_and_goes_back_as_the_same_object() -> PyResult<()> {
    with_kinds_in_python(|module| {
        let object = module.getattr("declare_kind")?.call1(("Point",))?;
        let point = expect_kind(&object)?;
        assert_eq!(point.name(), "Point");
        assert!(kind_object(module.py(), point)?.bind(module.py()).is(&object));
        Ok(())
    })
}

#[test]
fn a_value_that_is_not_a_kind_is_refused() -> PyResult<()> {
    with_kinds_in_python(|module| {
        let refusal = expect_kind(PyString::new(module.py(), "Point").as_any()).err().unwrap();
        assert_eq!(refusal.to_string(), "TypeError: expected a kind, got 'Point'");
        Ok(())
    })
}

#[test]
fn two_kinds_declared_with_one_name_are_different_and_have_different_ids() -> PyResult<()> {
    with_kinds_in_python(|module| {
        let (point, other) = (declared(module, "Point")?, declared(module, "Point")?);
        assert!(same_kind(point, point));
        assert!(!same_kind(point, other));
        assert_ne!(point.id(), other.id());
        Ok(())
    })
}

#[test]
fn a_function_kind_built_twice_from_the_same_kinds_is_one_kind() -> PyResult<()> {
    with_kinds_in_python(|module| {
        let (point, colour) = (declared(module, "Point")?, declared(module, "Colour")?);
        let painted = function_kind(module.py(), &[point, colour], point)?;
        assert!(same_kind(painted, function_kind(module.py(), &[point, colour], point)?));
        assert!(!same_kind(painted, function_kind(module.py(), &[colour, point], point)?));
        assert_eq!(painted.name(), "FunctionKind((Point, Colour), Point)");
        assert!(point.signature().is_none());
        Ok(())
    })
}

#[test]
fn a_signature_says_which_kind_each_argument_must_have() -> PyResult<()> {
    with_kinds_in_python(|module| {
        let (point, colour) = (declared(module, "Point")?, declared(module, "Colour")?);
        let signature = function_kind(module.py(), &[point, colour], point)?.signature().unwrap();
        assert!(!signature.has_run() && signature.fixed() == 2);
        assert!(same_kind(signature.input_at(0), point));
        assert!(same_kind(signature.input_at(1), colour));
        assert!(same_kind(signature.output(), point));
        Ok(())
    })
}

#[test]
fn a_signature_that_ends_in_a_run_takes_any_number_of_further_arguments() -> PyResult<()> {
    with_kinds_in_python(|module| {
        let (point, colour) = (declared(module, "Point")?, declared(module, "Colour")?);
        let points = many(module, point)?;
        assert!(same_kind(run_element(module.py(), points).unwrap(), point));
        assert!(run_element(module.py(), point).is_none());
        let signature = function_kind(module.py(), &[colour, points], point)?.signature().unwrap();
        assert!(signature.has_run() && signature.fixed() == 1);
        assert!(same_kind(signature.input_at(0), colour));
        assert!(same_kind(signature.input_at(1), point));
        assert!(same_kind(signature.input_at(40), point));
        assert!(same_kind(signature.inputs()[1], points));
        Ok(())
    })
}

fn takes(signature: &Signature, given: usize) -> bool {
    given >= signature.fixed() && (signature.has_run() || given == signature.fixed())
}

#[test]
fn a_caller_counts_the_arguments_before_it_asks_for_their_kinds() -> PyResult<()> {
    with_kinds_in_python(|module| {
        let point = declared(module, "Point")?;
        let pair = function_kind(module.py(), &[point, point], point)?.signature().unwrap();
        let any_number = function_kind(module.py(), &[point, many(module, point)?], point)?.signature().unwrap();
        assert!(takes(pair, 2) && !takes(pair, 1) && !takes(pair, 3));
        assert!(takes(any_number, 1) && takes(any_number, 5) && !takes(any_number, 0));
        Ok(())
    })
}
