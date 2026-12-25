use crate::terms::{Id, Node, Seen, Terms};
use crate::Term;

#[derive(Clone)]
pub(crate) struct Negation<T> {
    pub(crate) term: T,
    id: Id,
}

impl<T: Term> Negation<T> {
    pub(crate) fn new(terms: &mut Terms<'_, T>, term: T) -> Self {
        Negation { id: terms.read(term.clone(), &mut Seen::default()), term }
    }

    fn of(&self, terms: &mut Terms<'_, T>, seen: &mut Seen<T>, term: &T) -> Option<Id> {
        self.term.apply(term).map(|negated| terms.read(negated, seen))
    }

    pub(crate) fn opposites(&self, terms: &mut Terms<'_, T>, seen: &mut Seen<T>, query: &T, id: Id) -> Vec<Id> {
        let negated = match terms.node(id) {
            Node::Application(parts, _) if parts.len() == 2 && parts[0] == self.id => Some(parts[1]),
            _ => None,
        };
        let negated = negated.filter(|_| self.of(terms, seen, &query.args()[0]) == Some(id));
        self.of(terms, seen, query).into_iter().chain(negated).collect()
    }
}
