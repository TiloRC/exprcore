use crate::hashed::{ComparedInOrder, Hashed};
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
        let nothing = LookupSession {
            negation: self.negation.clone(),
            holds: ComparedInOrder::default(),
            fails: ComparedInOrder::default(),
        };
        nothing.assume(facts)
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.negation.iter().for_each(visit);
    }
}

#[derive(Clone)]
struct LookupSession<T> {
    negation: Option<T>,
    holds: ComparedInOrder<T, ()>,
    fails: ComparedInOrder<T, ()>,
}

fn add<T: Term>(terms: &mut ComparedInOrder<T, ()>, term: Hashed<T>) {
    if terms.get(&term).is_none() {
        terms.insert_new(term, ());
    }
}

impl<T: Term> LookupSession<T> {
    fn negated_in(&self, term: &T) -> Option<Hashed<T>> {
        let negation = self.negation.as_ref()?;
        if term.head()? != *negation {
            return None;
        }
        let mut args = term.args();
        if args.len() == 1 { args.pop().map(Hashed::new) } else { None }
    }
}

impl<T: Term> Session<T> for LookupSession<T> {
    fn ask(&self, query: &T) -> Answer {
        let key = Hashed::new(query.clone());
        if self.holds.get(&key).is_some() {
            Answer::True
        } else if self.fails.get(&key).is_some() || self.negated_in(query).is_some_and(|p| self.holds.get(&p).is_some()) {
            Answer::False
        } else {
            Answer::Unknown
        }
    }

    fn assume(&self, more: &[T]) -> Box<dyn Session<T>> {
        let mut session = self.clone();
        for fact in more {
            if let Some(negated) = session.negated_in(fact) {
                add(&mut session.fails, negated);
            }
            add(&mut session.holds, Hashed::new(fact.clone()));
        }
        Box::new(session)
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        let facts = self.holds.terms().chain(self.fails.terms());
        self.negation.iter().chain(facts).for_each(visit);
    }
}
