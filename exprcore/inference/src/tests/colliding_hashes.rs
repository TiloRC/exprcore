use std::cell::RefCell;
use std::hash::{Hash, Hasher};
use std::slice;
use std::sync::Arc;

use crate::{Answer, BackwardChaining, Engine, Lookup, Rule, Term};

const TOWER: usize = 200;

struct Parts {
    number: usize,
    head_and_args: Vec<Colliding>,
}

#[derive(Clone)]
struct Colliding(Arc<Parts>);

thread_local! {
    static COMPARED: RefCell<Vec<[usize; 2]>> = const { RefCell::new(Vec::new()) };
}

impl PartialEq for Colliding {
    fn eq(&self, other: &Self) -> bool {
        assert!(self.0.head_and_args.is_empty() && other.0.head_and_args.is_empty());
        COMPARED.with_borrow_mut(|compared| compared.push([self.0.number, other.0.number]));
        self.0.number == other.0.number
    }
}

impl Eq for Colliding {}

impl Hash for Colliding {
    fn hash<H: Hasher>(&self, state: &mut H) {
        assert!(self.0.head_and_args.is_empty());
        state.write_usize(if self.0.number.is_multiple_of(3) { 0 } else { self.0.number });
    }
}

impl Term for Colliding {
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
        Some(apply(self, slice::from_ref(arg)))
    }
}

fn atom(number: usize) -> Colliding {
    Colliding(Arc::new(Parts { number, head_and_args: Vec::new() }))
}

fn apply(head: &Colliding, args: &[Colliding]) -> Colliding {
    Colliding(Arc::new(Parts { number: 0, head_and_args: [slice::from_ref(head), args].concat() }))
}

fn compared_during(action: impl FnOnce()) -> Vec<[usize; 2]> {
    COMPARED.take();
    action();
    COMPARED.take()
}

fn assert_facts_with_the_same_hash_are_compared_in_their_order(engine: impl Fn() -> Box<dyn Engine<Colliding>>) {
    for count in [3, 10, 40, 200] {
        let facts: Vec<_> = (1..=count).rev().map(atom).collect();
        let session = engine().assume(&facts[..count / 2]).assume(&facts[count / 2..]);
        let compared = compared_during(|| assert_eq!(session.ask(&atom(3_000)), Answer::Unknown));
        let numbers: Vec<_> = compared.iter().flatten().copied().filter(|&number| number != 3_000).collect();
        let in_order: Vec<_> = (1..=count).rev().filter(|number| number.is_multiple_of(3)).collect();
        assert_eq!(numbers, in_order);
    }
}

#[test]
fn a_lookup_compares_facts_with_the_same_hash_in_the_order_they_were_given() {
    assert_facts_with_the_same_hash_are_compared_in_their_order(|| Box::new(Lookup::new(None)));
}

#[test]
fn backward_chaining_compares_facts_with_the_same_hash_in_the_order_they_were_given() {
    assert_facts_with_the_same_hash_are_compared_in_their_order(|| Box::new(BackwardChaining::new(Vec::new(), None)));
}

#[test]
fn only_atoms_are_hashed_and_compared() {
    let [p, f, not, x, y] = [1, 2, 4, 5, 7].map(atom);
    let tower = |innermost| (0..TOWER).fold(atom(innermost), |e, _| apply(&f, slice::from_ref(&e)));
    let query = apply(&p, &[tower(3), tower(6)]);
    let placeholder = apply(&f, slice::from_ref(&x));
    let rule = Rule {
        variables: vec![placeholder.clone()],
        premises: vec![apply(&p, slice::from_ref(&placeholder))],
        conclusion: apply(&y, &[placeholder]),
    };
    let negation = Some(apply(&not, slice::from_ref(&x)));
    let engines: [Box<dyn Engine<Colliding>>; 2] =
        [Box::new(Lookup::new(negation.clone())), Box::new(BackwardChaining::new(vec![rule], negation))];
    for engine in engines {
        let compared = compared_during(|| assert_eq!(engine.assume(&[]).ask(&query), Answer::Unknown));
        assert_eq!(compared.iter().filter(|numbers| numbers.contains(&6)).count(), 1);
        assert_eq!(engine.assume(slice::from_ref(&query)).ask(&query), Answer::True);
    }
}
