use std::ffi::CString;

use pyo3::prelude::*;
use pyo3::types::PyModule;

use crate::kinds::{add_to_module, expect_kind, function_kind, kind_object, run_element, same_kind, KindRef, Signature};

struct Session<'py> {
    names: Bound<'py, PyModule>,
}

impl<'py> Session<'py> {
    fn py(&self) -> Python<'py> {
        self.names.py()
    }

    fn value(&self, python: &str) -> Bound<'py, PyAny> {
        self.py().eval(&CString::new(python).unwrap(), Some(&self.names.dict()), None).unwrap()
    }

    fn kind(&self, python: &str) -> KindRef {
        expect_kind(&self.value(python)).unwrap()
    }
}

fn in_python(example: impl FnOnce(Session<'_>)) {
    Python::initialize();
    Python::attach(|py| {
        let names = PyModule::new(py, "kinds").unwrap();
        add_to_module(&names).unwrap();
        let declarations = c"Point = declare_kind('Point')\nColour = declare_kind('Colour')";
        py.run(declarations, Some(&names.dict()), None).unwrap();
        example(Session { names })
    })
}

#[test]
fn a_kind_written_in_python_is_one_reference_in_rust() {
    in_python(|python| {
        let point = python.kind("Point");
        assert_eq!(point.name(), "Point");
        assert!(same_kind(point, python.kind("Point")));
        assert!(!same_kind(point, python.kind("Colour")));
    })
}

#[test]
fn a_reference_goes_back_to_python_as_the_object_it_came_from() {
    in_python(|python| {
        let point = kind_object(python.py(), python.kind("Point")).unwrap();
        assert!(point.bind(python.py()).is(&python.value("Point")));
    })
}

#[test]
fn a_value_that_is_not_a_kind_is_refused() {
    in_python(|python| {
        let refusal = expect_kind(&python.value("'Point'")).err().unwrap();
        assert_eq!(refusal.to_string(), "TypeError: expected a kind, got 'Point'");
    })
}

#[test]
fn two_kinds_declared_with_one_name_are_different_and_have_different_ids() {
    in_python(|python| {
        let (point, other) = (python.kind("Point"), python.kind("declare_kind('Point')"));
        assert_eq!(point.name(), other.name());
        assert!(!same_kind(point, other));
        assert_ne!(point.id(), other.id());
    })
}

#[test]
fn a_function_kind_is_the_same_kind_whether_rust_or_python_builds_it() {
    in_python(|python| {
        let (point, colour) = (python.kind("Point"), python.kind("Colour"));
        let painted = function_kind(python.py(), &[point, colour], point).unwrap();
        assert_eq!(painted.name(), "FunctionKind((Point, Colour), Point)");
        assert!(same_kind(painted, python.kind("FunctionKind((Point, Colour), Point)")));
        assert!(!same_kind(painted, python.kind("FunctionKind((Colour, Point), Point)")));
    })
}

#[test]
fn only_a_function_kind_has_a_signature() {
    in_python(|python| {
        assert!(python.kind("FunctionKind((Point, Colour), Point)").signature().is_some());
        assert!(python.kind("Point").signature().is_none());
    })
}

#[test]
fn a_signature_says_which_kind_each_argument_must_have() {
    in_python(|python| {
        let signature = python.kind("FunctionKind((Point, Colour), Point)").signature().unwrap();
        assert!(same_kind(signature.input_at(0), python.kind("Point")));
        assert!(same_kind(signature.input_at(1), python.kind("Colour")));
        assert!(same_kind(signature.output(), python.kind("Point")));
    })
}

#[test]
fn a_last_input_of_many_is_a_run_and_takes_any_number_of_arguments() {
    in_python(|python| {
        let signature = python.kind("FunctionKind((Colour, Many(Point)), Point)").signature().unwrap();
        assert!(signature.has_run());
        assert_eq!(signature.fixed(), 1);
        assert!(same_kind(signature.input_at(0), python.kind("Colour")));
        assert!(same_kind(signature.input_at(1), python.kind("Point")));
        assert!(same_kind(signature.input_at(40), python.kind("Point")));
        assert!(same_kind(signature.inputs()[1], python.kind("Many(Point)")));
    })
}

#[test]
fn a_kind_made_by_many_names_its_element_and_no_other_kind_does() {
    in_python(|python| {
        let element = run_element(python.py(), python.kind("Many(Point)")).unwrap();
        assert!(same_kind(element, python.kind("Point")));
        assert!(run_element(python.py(), python.kind("Point")).is_none());
    })
}

fn takes(signature: &Signature, given: usize) -> bool {
    given >= signature.fixed() && (signature.has_run() || given == signature.fixed())
}

#[test]
fn a_caller_counts_the_arguments_before_it_asks_for_their_kinds() {
    in_python(|python| {
        let pair = python.kind("FunctionKind((Point, Colour), Point)").signature().unwrap();
        let any_number = python.kind("FunctionKind((Colour, Many(Point)), Point)").signature().unwrap();
        assert!(takes(pair, 2) && !takes(pair, 1) && !takes(pair, 3));
        assert!(takes(any_number, 1) && takes(any_number, 5) && !takes(any_number, 0));
    })
}

#[test]
#[should_panic]
fn asking_for_an_input_past_the_last_one_panics_when_there_is_no_run() {
    in_python(|python| {
        python.kind("FunctionKind((Point, Colour), Point)").signature().unwrap().input_at(2);
    })
}
