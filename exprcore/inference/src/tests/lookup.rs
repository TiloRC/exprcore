use std::slice;

use super::toy::{atom, call, calls_during, doubled, nested, not, Calls};
use crate::Answer::{False, True, Unknown};
use crate::{Engine, Lookup};

const DEEP: usize = 100_000;

#[test]
fn a_fact_is_true_and_anything_else_is_unknown() {
    let (p, q) = (atom("p"), atom("q"));
    let session = Lookup::new(None).assume(slice::from_ref(&p));
    assert_eq!(session.ask(&p), True);
    assert_eq!(session.ask(&q), Unknown);
    assert_eq!(session.ask(&not(&p)), Unknown);
}

#[test]
fn a_query_is_false_where_its_negation_is_a_fact() {
    let (p, q) = (atom("p"), atom("q"));
    let session = Lookup::new(Some(atom("Not"))).assume(&[p.clone(), not(&q)]);
    assert_eq!(session.ask(&not(&p)), False);
    assert_eq!(session.ask(&q), False);
    assert_eq!(session.ask(&not(&q)), True);
    assert_eq!(session.ask(&not(&not(&p))), Unknown);
    assert_eq!(session.ask(&not(&not(&q))), False);
}

#[test]
fn only_an_application_to_one_argument_is_a_negation() {
    let (p, q) = (atom("p"), atom("q"));
    let session = Lookup::new(Some(atom("Not"))).assume(&[p.clone(), call("Not", [&q, &p]), call("Not", [])]);
    assert_eq!(session.ask(&call("Not", [&p, &p])), Unknown);
    assert_eq!(session.ask(&q), Unknown);
    assert_eq!(session.ask(&atom("Not")), Unknown);
}

#[test]
fn a_query_that_is_a_fact_is_true_even_where_its_negation_is_a_fact_too() {
    let p = atom("p");
    for facts in [[p.clone(), not(&p)], [not(&p), p.clone()]] {
        let session = Lookup::new(Some(atom("Not"))).assume(&facts);
        assert_eq!(session.ask(&p), True);
        assert_eq!(session.ask(&not(&p)), True);
    }
}

#[test]
fn a_nested_session_knows_the_old_facts_and_the_outer_session_does_not_know_the_new_ones() {
    let (p, q, r) = (atom("p"), atom("q"), atom("r"));
    let outer = Lookup::new(Some(atom("Not"))).assume(slice::from_ref(&p));
    let inner = outer.assume(&[q.clone(), not(&r)]);
    assert_eq!([&p, &q, &r].map(|e| inner.ask(e)), [True, True, False]);
    assert_eq!([&p, &q, &r].map(|e| outer.ask(e)), [True, Unknown, Unknown]);
    drop(outer);
    assert_eq!([&p, &q, &r].map(|e| inner.ask(e)), [True, True, False]);
}

#[test]
fn deep_facts_and_queries_are_answered() {
    let (p, q) = (nested(DEEP, &atom("p")), nested(DEEP, &atom("q")));
    let session = Lookup::new(Some(atom("Not"))).assume(&[p.clone(), not(&q)]);
    assert_eq!(session.ask(&p), True);
    assert_eq!(session.ask(&q), False);
    assert_eq!(session.ask(&nested(DEEP, &atom("r"))), Unknown);
}

#[test]
fn a_term_with_shared_parts_is_not_expanded() {
    let e = doubled(200, &atom("p"));
    assert_eq!(Lookup::new(Some(atom("Not"))).assume(slice::from_ref(&e)).ask(&not(&e)), False);
}

#[test]
fn a_question_reads_each_distinct_part_of_the_query_once() {
    let session = Lookup::new(Some(atom("Not"))).assume(&[nested(10, &atom("p"))]);
    let query = nested(20, &atom("p"));
    let calls = calls_during(|| assert_eq!(session.ask(&query), Unknown));
    assert_eq!(calls, Calls { head: 24, args: 21, eq: 3, hash: 3 });
}
