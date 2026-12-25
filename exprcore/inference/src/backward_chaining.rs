use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use crate::hashed::Hashed;
use crate::index::Index;
use crate::search::Search;
use crate::terms::{Id, Node, Terms};
use crate::unification::{OutOfSteps, Steps};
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
struct Knowledge<T: 'static> {
    terms: Terms<'static, T>,
    rules: Arc<Rules>,
    facts: Facts,
    negation: Option<Id>,
    limits: Limits,
}

impl<T: Term> Knowledge<T> {
    fn with(&self, more: &[T]) -> Self {
        let mut extended = self.clone();
        let Knowledge { terms, facts, .. } = &mut extended;
        let mut seen = HashMap::new();
        for fact in more {
            let id = terms.read(fact.clone(), &mut seen);
            if facts.known.insert(id) {
                facts.facts.push(id);
                facts.index.add(terms, id);
            }
        }
        extended
    }

    fn opposites(&self, terms: &mut Terms<'_, T>, query: Id) -> Vec<Id> {
        let Some(negation) = self.negation else {
            return Vec::new();
        };
        let negated = match terms.node(query) {
            Node::Application(parts) if parts.len() == 2 && parts[0] == negation => Some(parts[1]),
            _ => None,
        };
        [terms.application(&[negation, query])].into_iter().chain(negated).collect()
    }
}

pub struct BackwardChaining<T: 'static> {
    knowledge: Knowledge<T>,
}

impl<T: Term> BackwardChaining<T> {
    pub fn new(rules: Vec<Rule<T>>, negation: Option<T>) -> Self {
        let mut terms = Terms::new();
        let mut interned = Rules::default();
        for Rule { variables, premises, conclusion } in rules {
            let mut seen: HashMap<_, _> = variables
                .into_iter()
                .enumerate()
                .map(|(number, variable)| (Hashed::new(variable), terms.variable(number)))
                .collect();
            let conclusion = terms.read(conclusion, &mut seen);
            let premises = premises.into_iter().map(|premise| terms.read(premise, &mut seen)).collect();
            interned.by_conclusion.add(&terms, conclusion);
            interned.rules.push(InternedRule { conclusion, premises });
        }
        let negation = negation.map(|negation| terms.read(negation, &mut HashMap::new()));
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
        self.knowledge.terms.for_each_atom(visit);
    }
}

struct BackwardChainingSession<T: 'static> {
    knowledge: Knowledge<T>,
}

impl<T: Term> Session<T> for BackwardChainingSession<T> {
    fn ask(&self, query: &T) -> Answer {
        let Knowledge { terms, rules, facts, limits, .. } = &self.knowledge;
        let mut terms = Terms::above(terms);
        let query = terms.read(query.clone(), &mut HashMap::new());
        let mut steps = Steps::new(limits.steps);
        match Search::new(&mut terms, rules, facts, &mut steps).derives(query) {
            Ok(true) => return Answer::True,
            Ok(false) => {}
            Err(OutOfSteps) => return Answer::Unknown,
        }
        for opposite in self.knowledge.opposites(&mut terms, query) {
            if let Ok(true) = Search::new(&mut terms, rules, facts, &mut steps).derives(opposite) {
                return Answer::False;
            }
        }
        Answer::Unknown
    }

    fn assume(&self, more: &[T]) -> Box<dyn Session<T>> {
        Box::new(BackwardChainingSession { knowledge: self.knowledge.with(more) })
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.knowledge.terms.for_each_atom(visit);
    }
}
