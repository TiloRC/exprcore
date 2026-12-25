use std::sync::Arc;

use crate::hashed::{HashSet, Hashed};
use crate::index::Index;
use crate::negation::opposites;
use crate::search::Search;
use crate::terms::{Id, Seen, Terms};
use crate::unification::Steps;
use crate::{Answer, Engine, Session, Term};

#[derive(Clone, Debug)]
pub struct Rule<T> {
    pub variables: Vec<T>,
    pub premises: Vec<T>,
    pub conclusion: T,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Limits {
    pub steps: usize,
}

impl Default for Limits {
    fn default() -> Self {
        Limits { steps: 100_000 }
    }
}

pub(crate) struct InternedRule {
    pub(crate) conclusion: Id,
    pub(crate) premises: Vec<Id>,
}

#[derive(Default)]
pub(crate) struct Rules {
    pub(crate) rules: Vec<InternedRule>,
    pub(crate) by_conclusion: Index,
}

#[derive(Clone, Default)]
pub(crate) struct Facts {
    pub(crate) facts: Vec<Id>,
    pub(crate) known: HashSet<Id>,
    pub(crate) index: Index,
}

#[derive(Clone)]
struct Knowledge<T: Term> {
    terms: Terms<'static, T>,
    rules: Arc<Rules>,
    facts: Facts,
    negation: Option<T>,
    limits: Limits,
}

impl<T: Term> Knowledge<T> {
    fn with(&self, more: &[T]) -> Self {
        let mut extended = self.clone();
        let Knowledge { terms, facts, .. } = &mut extended;
        let mut seen = Seen::default();
        for fact in more {
            let id = terms.read(fact.clone(), &mut seen);
            if facts.known.insert(id) {
                facts.facts.push(id);
                facts.index.add(terms, id);
            }
        }
        extended
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.negation.iter().for_each(&mut *visit);
        self.terms.for_each_atom(visit);
    }
}

pub struct BackwardChaining<T: Term> {
    knowledge: Knowledge<T>,
}

impl<T: Term> BackwardChaining<T> {
    pub fn new(rules: Vec<Rule<T>>, negation: Option<T>) -> Self {
        let mut terms = Terms::new();
        let mut interned = Rules::default();
        for Rule { variables, premises, conclusion } in rules {
            let mut seen = Seen::default();
            for (number, variable) in variables.into_iter().enumerate() {
                let id = terms.variable(number, variable.sort());
                seen.variables.insert_new(Hashed::new(variable), id);
            }
            let conclusion = terms.read(conclusion, &mut seen);
            let premises = premises.into_iter().map(|premise| terms.read(premise, &mut seen)).collect();
            interned.by_conclusion.add(&terms, conclusion);
            interned.rules.push(InternedRule { conclusion, premises });
        }
        let limits = Limits::default();
        let knowledge = Knowledge { terms, rules: Arc::new(interned), facts: Facts::default(), negation, limits };
        BackwardChaining { knowledge }
    }

    pub fn with_limits(mut self, limits: Limits) -> Self {
        self.knowledge.limits = limits;
        self
    }
}

impl<T: Term> Engine<T> for BackwardChaining<T> {
    fn assume(&self, facts: &[T]) -> Box<dyn Session<T>> {
        Box::new(BackwardChainingSession { knowledge: self.knowledge.with(facts) })
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.knowledge.for_each_term(visit);
    }
}

struct BackwardChainingSession<T: Term> {
    knowledge: Knowledge<T>,
}

impl<T: Term> Session<T> for BackwardChainingSession<T> {
    fn ask(&self, query: &T) -> Answer {
        let Knowledge { terms, rules, facts, negation, limits } = &self.knowledge;
        let mut terms = Terms::above(terms);
        let mut seen = Seen::default();
        let mut left = limits.steps;
        let mut is_derived = |goal: &T, is_last: bool| {
            let goal = terms.read(goal.clone(), &mut seen);
            let share = if is_last { left } else { left / 2 };
            let mut steps = Steps::new(share);
            let is_derived = Search::new(&mut terms, rules, facts, &mut steps).derives(goal);
            left -= share - steps.left();
            is_derived
        };
        if is_derived(query, negation.is_none()) {
            return Answer::True;
        }
        let opposites = opposites(negation.as_ref(), query);
        let last = opposites.len().saturating_sub(1);
        if opposites.iter().enumerate().any(|(i, opposite)| is_derived(opposite, i == last)) {
            Answer::False
        } else {
            Answer::Unknown
        }
    }

    fn assume(&self, more: &[T]) -> Box<dyn Session<T>> {
        Box::new(BackwardChainingSession { knowledge: self.knowledge.with(more) })
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.knowledge.for_each_term(visit);
    }
}
