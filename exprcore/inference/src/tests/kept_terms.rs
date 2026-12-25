use std::collections::HashMap;
use std::sync::Arc;

use crate::{BackwardChaining, Engine, Lookup, Rule, Term};

#[derive(PartialEq, Eq, Hash)]
struct Parts {
    name: &'static str,
    head_and_args: Vec<Counted>,
}

#[derive(Clone, PartialEq, Eq, Hash)]
struct Counted(Arc<Parts>);

impl Term for Counted {
    type Sort = ();

    fn head(&self) -> Option<Self> {
        self.0.head_and_args.first().cloned()
    }

    fn args(&self) -> Vec<Self> {
        self.0.head_and_args[1..].to_vec()
    }

    fn sort(&self) {}

    fn identity(&self) -> usize {
        Arc::as_ptr(&self.0) as usize
    }

    fn apply(&self, arg: &Self) -> Option<Self> {
        Some(apply(self, arg))
    }
}

fn atom(name: &'static str) -> Counted {
    Counted(Arc::new(Parts { name, head_and_args: Vec::new() }))
}

fn apply(head: &Counted, arg: &Counted) -> Counted {
    Counted(Arc::new(Parts { name: "", head_and_args: vec![head.clone(), arg.clone()] }))
}

fn assert_every_kept_copy_is_visited<K>(
    terms: &[Counted],
    keep: impl FnOnce() -> K,
    for_each_term: impl Fn(&K, &mut dyn FnMut(&Counted)),
) {
    let copies = || terms.iter().map(|term| Arc::strong_count(&term.0)).collect::<Vec<_>>();
    let before = copies();
    let kept = keep();
    let mut visits = HashMap::new();
    for_each_term(&kept, &mut |term| *visits.entry(Arc::as_ptr(&term.0)).or_insert(0) += 1);
    let visited: Vec<_> = terms.iter().map(|term| visits.remove(&Arc::as_ptr(&term.0)).unwrap_or(0)).collect();
    let added: Vec<_> = copies().iter().zip(&before).map(|(after, before)| after - before).collect();
    assert_eq!(visited, added);
    assert!(visits.is_empty() && added.iter().sum::<usize>() > 0);
    drop(kept);
    assert_eq!(copies(), before);
}

fn assert_engine_and_sessions_visit_what_they_keep<E: Engine<Counted>>(
    terms: &[Counted],
    [first, second]: [&Counted; 2],
    engine: impl Fn() -> E,
) {
    assert_every_kept_copy_is_visited(terms, &engine, |engine, visit| engine.for_each_term(visit));
    let engine = engine();
    let assume_one = || engine.assume(std::slice::from_ref(first));
    assert_every_kept_copy_is_visited(terms, assume_one, |session, visit| session.for_each_term(visit));
    let outer = assume_one();
    let assume_both = || outer.assume(std::slice::from_ref(second));
    assert_every_kept_copy_is_visited(terms, assume_both, |session, visit| session.for_each_term(visit));
}

#[test]
fn engines_and_sessions_visit_each_copy_of_a_term_that_they_keep() {
    let [not, p, q, a, x, y] = ["Not", "P", "Q", "a", "x", "y"].map(atom);
    let (px, qy) = (apply(&p, &x), apply(&q, &y));
    let not_qy = apply(&not, &qy);
    let rule = Rule { variables: vec![a.clone()], premises: vec![apply(&p, &a)], conclusion: apply(&q, &a) };
    let terms = [&not, &p, &q, &a, &x, &y, &px, &qy, &not_qy].map(Clone::clone);
    let facts = [&px, &not_qy];
    assert_engine_and_sessions_visit_what_they_keep(&terms, facts, || Lookup::new(Some(not.clone())));
    assert_engine_and_sessions_visit_what_they_keep(&terms, facts, || {
        BackwardChaining::new(vec![rule.clone()], Some(not.clone()))
    });
}
