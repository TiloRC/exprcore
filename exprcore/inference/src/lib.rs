#![forbid(unsafe_code)]

use std::hash::Hash;

mod backward_chaining;
mod hashed;
mod index;
mod lookup;
mod negation;
mod search;
mod terms;
#[cfg(test)]
mod tests;
mod unification;

pub use backward_chaining::{BackwardChaining, Limits, Rule};
pub use lookup::Lookup;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Answer {
    True,
    False,
    Unknown,
}

pub trait Term: Clone + Eq + Hash + Send + Sync + 'static {
    type Sort: Clone + Eq + Hash + Send + Sync + 'static;

    fn head(&self) -> Option<Self>;
    fn args(&self) -> Vec<Self>;
    fn sort(&self) -> Self::Sort;
    fn identity(&self) -> usize;
    fn apply(&self, arg: &Self) -> Option<Self>;
}

pub trait Engine<T: Term>: Send + Sync {
    fn assume(&self, facts: &[T]) -> Box<dyn Session<T>>;
    fn for_each_term(&self, visit: &mut dyn FnMut(&T));
}

pub trait Session<T: Term>: Send + Sync {
    fn ask(&self, query: &T) -> Answer;
    fn assume(&self, more: &[T]) -> Box<dyn Session<T>>;
    fn for_each_term(&self, visit: &mut dyn FnMut(&T));
}
