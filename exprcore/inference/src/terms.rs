use std::sync::Arc;

use crate::hashed::{ComparedInOrder, HashMap, Hashed};
use crate::Term;

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) struct Id(usize);

#[derive(Clone, PartialEq, Eq, Hash)]
pub(crate) enum Node<S> {
    Atom,
    Variable(usize, S),
    Application(Arc<[Id]>, S),
}

#[derive(Clone)]
struct Interned<S> {
    node: Node<S>,
    is_ground: bool,
    sort: S,
}

pub(crate) type Seen<T> = HashMap<usize, (T, Id)>;

enum Reading<T> {
    Read(T),
    Build(T, usize),
}

#[derive(Clone)]
pub(crate) struct Terms<'a, T: Term> {
    below: Option<&'a Terms<'a, T>>,
    start: usize,
    interned: Vec<Interned<T::Sort>>,
    atoms: ComparedInOrder<T, Id>,
    others: HashMap<Node<T::Sort>, Id>,
}

impl<T: Term> Terms<'_, T> {
    pub(crate) fn new() -> Self {
        Terms { below: None, start: 0, interned: Vec::new(), atoms: ComparedInOrder::default(), others: HashMap::default() }
    }

    fn interned(&self, id: Id) -> &Interned<T::Sort> {
        match self.below {
            Some(below) if id.0 < self.start => below.interned(id),
            _ => &self.interned[id.0 - self.start],
        }
    }

    pub(crate) fn node(&self, id: Id) -> &Node<T::Sort> {
        &self.interned(id).node
    }

    pub(crate) fn is_ground(&self, id: Id) -> bool {
        self.interned(id).is_ground
    }

    pub(crate) fn sort(&self, id: Id) -> &T::Sort {
        &self.interned(id).sort
    }

    fn add(&mut self, node: Node<T::Sort>, is_ground: bool, sort: T::Sort) -> Id {
        let id = Id(self.start + self.interned.len());
        self.interned.push(Interned { node, is_ground, sort });
        id
    }

    fn other(&self, node: &Node<T::Sort>) -> Option<Id> {
        self.others.get(node).copied().or_else(|| self.below?.other(node))
    }

    fn intern(&mut self, node: Node<T::Sort>, sort: T::Sort, is_ground: impl Fn(&Self) -> bool) -> Id {
        self.other(&node).unwrap_or_else(|| {
            let id = self.add(node.clone(), is_ground(self), sort);
            self.others.insert(node, id);
            id
        })
    }

    pub(crate) fn variable(&mut self, number: usize, sort: T::Sort) -> Id {
        self.intern(Node::Variable(number, sort.clone()), sort, |_| false)
    }

    pub(crate) fn application(&mut self, parts: &[Id], sort: T::Sort) -> Id {
        let node = Node::Application(parts.into(), sort.clone());
        self.intern(node, sort, |terms| parts.iter().all(|&part| terms.is_ground(part)))
    }

    pub(crate) fn replace(&mut self, id: Id, replacements: &mut HashMap<Id, Id>) -> Id {
        let mut pending = vec![id];
        while let Some(&next) = pending.last() {
            if replacements.contains_key(&next) {
                pending.pop();
                continue;
            }
            let replaced = match self.node(next).clone() {
                Node::Application(parts, sort) => {
                    let Some(replaced) = parts.iter().map(|part| replacements.get(part).copied()).collect::<Option<Vec<_>>>()
                    else {
                        pending.extend(parts.iter().rev());
                        continue;
                    };
                    self.application(&replaced, sort)
                }
                _ => next,
            };
            replacements.insert(next, replaced);
        }
        replacements[&id]
    }

    pub(crate) fn above<'a>(below: &'a Terms<'a, T>) -> Terms<'a, T> {
        Terms { below: Some(below), start: below.start + below.interned.len(), ..Terms::new() }
    }

    fn known_atom(&self, term: &Hashed<T>) -> Option<Id> {
        self.atoms.get(term).copied().or_else(|| self.below?.known_atom(term))
    }

    fn atom(&mut self, term: Hashed<T>) -> Id {
        self.known_atom(&term).unwrap_or_else(|| {
            let id = self.add(Node::Atom, true, term.sort().clone());
            self.atoms.insert_new(term, id);
            id
        })
    }

    pub(crate) fn for_each_atom(&self, visit: &mut dyn FnMut(&T)) {
        self.atoms.terms().for_each(visit);
    }

    pub(crate) fn read(&mut self, term: T, seen: &mut Seen<T>) -> Id {
        let mut read = Vec::new();
        let mut pending = vec![Reading::Read(term)];
        while let Some(reading) = pending.pop() {
            let (term, id) = match reading {
                Reading::Read(term) => {
                    if let Some(&(_, id)) = seen.get(&term.identity()) {
                        read.push(id);
                        continue;
                    }
                    if let Some(head) = term.head() {
                        let args = term.args();
                        pending.push(Reading::Build(term, 1 + args.len()));
                        pending.extend(args.into_iter().rev().map(Reading::Read));
                        pending.push(Reading::Read(head));
                        continue;
                    }
                    let id = self.atom(Hashed::new(term.clone()));
                    (term, id)
                }
                Reading::Build(term, count) => {
                    let parts = read.split_off(read.len() - count);
                    let sort = term.sort();
                    (term, self.application(&parts, sort))
                }
            };
            read.push(id);
            seen.insert(term.identity(), (term, id));
        }
        read[0]
    }
}
