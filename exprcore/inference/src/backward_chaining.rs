use std::iter::once;
use std::sync::Arc;

use crate::hashed::{HashMap, HashSet};
use crate::index::Index;
use crate::negation::Negation;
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
    negation: Option<Negation<T>>,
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
        self.negation.iter().for_each(|negation| visit(&negation.term));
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
            let mut replacements = HashMap::default();
            for (number, variable) in variables.into_iter().enumerate() {
                let sort = variable.sort();
                let listed = terms.read(variable, &mut seen);
                replacements.entry(listed).or_insert_with(|| terms.variable(number, sort));
            }
            let mut read = |term| {
                let id = terms.read(term, &mut seen);
                terms.replace(id, &mut replacements)
            };
            let conclusion = read(conclusion);
            let premises = premises.into_iter().map(read).collect();
            interned.by_conclusion.add(&terms, conclusion);
            interned.rules.push(InternedRule { conclusion, premises });
        }
        let negation = negation.map(|negation| Negation::new(&mut terms, negation));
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
        let id = terms.read(query.clone(), &mut seen);
        let opposites = negation.iter().flat_map(|negation| negation.opposites(&mut terms, &mut seen, query, id));
        let goals: Vec<_> = once((id, Answer::True)).chain(opposites.map(|opposite| (opposite, Answer::False))).collect();
        let mut left = limits.steps;
        for (i, &(goal, answer)) in goals.iter().enumerate() {
            let is_last = i + 1 == goals.len() && (i > 0 || negation.is_none());
            let share = if is_last { left } else { left / 2 };
            let mut steps = Steps::new(share);
            if Search::new(&mut terms, rules, facts, &mut steps).derives(goal) {
                return answer;
            }
            left -= share - steps.left();
        }
        Answer::Unknown
    }

    fn assume(&self, more: &[T]) -> Box<dyn Session<T>> {
        Box::new(BackwardChainingSession { knowledge: self.knowledge.with(more) })
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.knowledge.for_each_term(visit);
    }
}
