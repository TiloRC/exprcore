use crate::hashed::{ComparedInOrder, Hashed};
use crate::negation::opposites;
use crate::{Answer, Engine, Session, Term};

pub struct Lookup<T> {
    negation: Option<T>,
}

impl<T: Term> Lookup<T> {
    pub fn new(negation: Option<T>) -> Self {
        Lookup { negation }
    }
}

impl<T: Term> Engine<T> for Lookup<T> {
    fn assume(&self, facts: &[T]) -> Box<dyn Session<T>> {
        LookupSession { negation: self.negation.clone(), facts: ComparedInOrder::default() }.assume(facts)
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.negation.iter().for_each(visit);
    }
}

#[derive(Clone)]
struct LookupSession<T: Term> {
    negation: Option<T>,
    facts: ComparedInOrder<T, ()>,
}

impl<T: Term> LookupSession<T> {
    fn holds(&self, term: &T) -> bool {
        self.facts.get(&Hashed::new(term.clone())).is_some()
    }
}

impl<T: Term> Session<T> for LookupSession<T> {
    fn ask(&self, query: &T) -> Answer {
        if self.holds(query) {
            Answer::True
        } else if opposites(self.negation.as_ref(), query).iter().any(|opposite| self.holds(opposite)) {
            Answer::False
        } else {
            Answer::Unknown
        }
    }

    fn assume(&self, more: &[T]) -> Box<dyn Session<T>> {
        let mut session = self.clone();
        for fact in more {
            let fact = Hashed::new(fact.clone());
            if session.facts.get(&fact).is_none() {
                session.facts.insert_new(fact, ());
            }
        }
        Box::new(session)
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.negation.iter().chain(self.facts.terms()).for_each(visit);
    }
}
