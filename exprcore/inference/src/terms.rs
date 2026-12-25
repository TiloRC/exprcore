use std::collections::HashMap;
use std::sync::Arc;

use crate::hashed::Hashed;
use crate::Term;

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) struct Id(usize);

#[derive(Clone, PartialEq, Eq, Hash)]
pub(crate) enum Node {
    Atom,
    Variable(usize),
    Application(Arc<[Id]>),
}

#[derive(Clone)]
struct Interned {
    node: Node,
    is_ground: bool,
}

pub(crate) type Seen<T> = HashMap<Hashed<T>, Id>;

enum Reading<T> {
    Read(T),
    Build(Hashed<T>, usize),
}

#[derive(Clone)]
pub(crate) struct Terms<'a, T> {
    below: Option<&'a Terms<'a, T>>,
    start: usize,
    interned: Vec<Interned>,
    atoms: HashMap<Hashed<T>, Id>,
    others: HashMap<Node, Id>,
}

impl<T> Terms<'_, T> {
    pub(crate) fn new() -> Self {
        Terms { below: None, start: 0, interned: Vec::new(), atoms: HashMap::new(), others: HashMap::new() }
    }

    fn interned(&self, id: Id) -> &Interned {
        match self.below {
            Some(below) if id.0 < self.start => below.interned(id),
            _ => &self.interned[id.0 - self.start],
        }
    }

    pub(crate) fn node(&self, id: Id) -> &Node {
        &self.interned(id).node
    }

    pub(crate) fn is_ground(&self, id: Id) -> bool {
        self.interned(id).is_ground
    }

    fn add(&mut self, node: Node, is_ground: bool) -> Id {
        let id = Id(self.start + self.interned.len());
        self.interned.push(Interned { node, is_ground });
        id
    }

    fn other(&self, node: &Node) -> Option<Id> {
        self.others.get(node).copied().or_else(|| self.below?.other(node))
    }

    fn intern(&mut self, node: Node, is_ground: impl Fn(&Self) -> bool) -> Id {
        self.other(&node).unwrap_or_else(|| {
            let id = self.add(node.clone(), is_ground(self));
            self.others.insert(node, id);
            id
        })
    }

    pub(crate) fn variable(&mut self, number: usize) -> Id {
        self.intern(Node::Variable(number), |_| false)
    }

    pub(crate) fn application(&mut self, parts: &[Id]) -> Id {
        self.intern(Node::Application(parts.into()), |terms| parts.iter().all(|&part| terms.is_ground(part)))
    }
}

impl<T: Term> Terms<'_, T> {
    pub(crate) fn above<'a>(below: &'a Terms<'a, T>) -> Terms<'a, T> {
        Terms { below: Some(below), start: below.start + below.interned.len(), ..Terms::new() }
    }

    fn known_atom(&self, term: &Hashed<T>) -> Option<Id> {
        self.atoms.get(term).copied().or_else(|| self.below?.known_atom(term))
    }

    fn atom(&mut self, term: &Hashed<T>) -> Id {
        self.known_atom(term).unwrap_or_else(|| {
            let id = self.add(Node::Atom, true);
            self.atoms.insert(term.clone(), id);
            id
        })
    }

    pub(crate) fn for_each_atom(&self, visit: &mut dyn FnMut(&T)) {
        self.atoms.keys().map(Hashed::term).for_each(visit);
    }

    pub(crate) fn read(&mut self, term: T, seen: &mut Seen<T>) -> Id {
        let mut read = Vec::new();
        let mut pending = vec![Reading::Read(term)];
        while let Some(reading) = pending.pop() {
            let (term, id) = match reading {
                Reading::Read(term) => {
                    let term = Hashed::new(term);
                    if let Some(&id) = seen.get(&term) {
                        read.push(id);
                        continue;
                    }
                    let Some(head) = term.term().head() else {
                        let id = self.atom(&term);
                        read.push(id);
                        seen.insert(term, id);
                        continue;
                    };
                    let args = term.term().args();
                    pending.push(Reading::Build(term, 1 + args.len()));
                    pending.extend(args.into_iter().rev().map(Reading::Read));
                    pending.push(Reading::Read(head));
                    continue;
                }
                Reading::Build(term, count) => {
                    let parts = read.split_off(read.len() - count);
                    (term, self.application(&parts))
                }
            };
            read.push(id);
            seen.insert(term, id);
        }
        read[0]
    }
}
