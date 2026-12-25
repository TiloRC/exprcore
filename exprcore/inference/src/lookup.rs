use crate::hashed::HashSet;
use crate::negation::Negation;
use crate::terms::{Id, Seen, Terms};
use crate::{Answer, Engine, Session, Term};

#[derive(Clone)]
struct Knowledge<T: Term> {
    terms: Terms<'static, T>,
    facts: HashSet<Id>,
    negation: Option<Negation<T>>,
}

impl<T: Term> Knowledge<T> {
    fn with(&self, more: &[T]) -> Self {
        let mut extended = self.clone();
        let mut seen = Seen::default();
        for fact in more {
            extended.facts.insert(extended.terms.read(fact.clone(), &mut seen));
        }
        extended
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.negation.iter().for_each(|negation| visit(&negation.term));
        self.terms.for_each_atom(visit);
    }
}

pub struct Lookup<T: Term> {
    knowledge: Knowledge<T>,
}

impl<T: Term> Lookup<T> {
    pub fn new(negation: Option<T>) -> Self {
        let mut terms = Terms::new();
        let negation = negation.map(|negation| Negation::new(&mut terms, negation));
        Lookup { knowledge: Knowledge { terms, facts: HashSet::default(), negation } }
    }
}

impl<T: Term> Engine<T> for Lookup<T> {
    fn assume(&self, facts: &[T]) -> Box<dyn Session<T>> {
        Box::new(LookupSession { knowledge: self.knowledge.with(facts) })
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.knowledge.for_each_term(visit);
    }
}

struct LookupSession<T: Term> {
    knowledge: Knowledge<T>,
}

impl<T: Term> Session<T> for LookupSession<T> {
    fn ask(&self, query: &T) -> Answer {
        let Knowledge { terms, facts, negation } = &self.knowledge;
        let mut terms = Terms::above(terms);
        let mut seen = Seen::default();
        let id = terms.read(query.clone(), &mut seen);
        if facts.contains(&id) {
            return Answer::True;
        }
        let Some(negation) = negation else {
            return Answer::Unknown;
        };
        if negation.opposites(&mut terms, &mut seen, query, id).iter().any(|opposite| facts.contains(opposite)) {
            Answer::False
        } else {
            Answer::Unknown
        }
    }

    fn assume(&self, more: &[T]) -> Box<dyn Session<T>> {
        Box::new(LookupSession { knowledge: self.knowledge.with(more) })
    }

    fn for_each_term(&self, visit: &mut dyn FnMut(&T)) {
        self.knowledge.for_each_term(visit);
    }
}
