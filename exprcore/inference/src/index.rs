use std::collections::HashMap;

use crate::terms::{Id, Node, Terms};
use crate::Term;

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
struct Shape {
    head: Id,
    length: usize,
}

fn shape_of<T: Term>(terms: &Terms<'_, T>, id: Id) -> Option<Shape> {
    let (head, length) = match terms.node(id) {
        Node::Application(parts) => (parts[0], parts.len()),
        _ => (id, 0),
    };
    terms.is_ground(head).then_some(Shape { head, length })
}

#[derive(Clone, Default)]
pub(crate) struct Index {
    count: usize,
    shaped: HashMap<Shape, Vec<usize>>,
    shapeless: Vec<usize>,
}

impl Index {
    pub(crate) fn add<T: Term>(&mut self, terms: &Terms<'_, T>, id: Id) {
        let positions = match shape_of(terms, id) {
            Some(shape) => self.shaped.entry(shape).or_default(),
            None => &mut self.shapeless,
        };
        positions.push(self.count);
        self.count += 1;
    }

    pub(crate) fn may_unify<T: Term>(&self, terms: &Terms<'_, T>, id: Id) -> Vec<usize> {
        let Some(shape) = shape_of(terms, id) else {
            return (0..self.count).collect();
        };
        let shaped = self.shaped.get(&shape).into_iter().flatten();
        shaped.chain(&self.shapeless).copied().collect()
    }
}
