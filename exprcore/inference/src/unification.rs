use crate::hashed::{HashMap, HashSet};
use crate::terms::{Id, Node, Terms};
use crate::Term;

pub(crate) struct OutOfSteps;

pub(crate) struct Steps {
    left: usize,
}

impl Steps {
    pub(crate) fn left(&self) -> usize {
        self.left
    }

    pub(crate) fn new(limit: usize) -> Self {
        Steps { left: limit }
    }

    pub(crate) fn take(&mut self) -> Result<(), OutOfSteps> {
        self.left = self.left.checked_sub(1).ok_or(OutOfSteps)?;
        Ok(())
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub(crate) enum Scope {
    Ground,
    Left,
    Right,
}

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
struct Scoped {
    id: Id,
    scope: Scope,
}

impl Scoped {
    fn new<T: Term>(terms: &Terms<'_, T>, id: Id, scope: Scope) -> Self {
        Scoped { id, scope: if terms.is_ground(id) { Scope::Ground } else { scope } }
    }
}

enum Building {
    Visit(Scoped),
    Build(Scoped, usize),
}

#[derive(Default)]
pub(crate) struct Substitution {
    bindings: HashMap<Scoped, Scoped>,
}

impl Substitution {
    fn resolve(&self, mut term: Scoped, steps: &mut Steps) -> Result<Scoped, OutOfSteps> {
        steps.take()?;
        while let Some(&bound) = self.bindings.get(&term) {
            steps.take()?;
            term = bound;
        }
        Ok(term)
    }

    fn occurs<T: Term>(
        &self,
        terms: &Terms<'_, T>,
        variable: Scoped,
        term: Scoped,
        steps: &mut Steps,
    ) -> Result<bool, OutOfSteps> {
        let mut visited = HashSet::default();
        let mut pending = vec![term];
        while let Some(term) = pending.pop() {
            let term = self.resolve(term, steps)?;
            if term == variable {
                return Ok(true);
            }
            if let (false, Node::Application(parts, _)) = (term.scope == Scope::Ground, terms.node(term.id)) {
                if visited.insert(term) {
                    pending.extend(parts.iter().map(|&part| Scoped::new(terms, part, term.scope)));
                }
            }
        }
        Ok(false)
    }

    pub(crate) fn unify<T: Term>(
        &mut self,
        terms: &Terms<'_, T>,
        left: Id,
        right: Id,
        steps: &mut Steps,
    ) -> Result<bool, OutOfSteps> {
        let mut unified = HashSet::default();
        let mut pending = vec![(Scoped::new(terms, left, Scope::Left), Scoped::new(terms, right, Scope::Right))];
        while let Some((a, b)) = pending.pop() {
            let (a, b) = (self.resolve(a, steps)?, self.resolve(b, steps)?);
            if a == b {
                continue;
            }
            if terms.sort(a.id) != terms.sort(b.id) {
                return Ok(false);
            }
            if a.scope == Scope::Ground && b.scope == Scope::Ground {
                return Ok(false);
            }
            let (variable, term) = match (terms.node(a.id), terms.node(b.id)) {
                (Node::Variable(..), _) => (a, b),
                (_, Node::Variable(..)) => (b, a),
                (Node::Application(x, _), Node::Application(y, _)) if x.len() == y.len() => {
                    if unified.insert((a, b)) {
                        pending.extend(x.iter().zip(y.iter()).rev().map(|(&x, &y)| {
                            (Scoped::new(terms, x, a.scope), Scoped::new(terms, y, b.scope))
                        }));
                    }
                    continue;
                }
                _ => return Ok(false),
            };
            if self.occurs(terms, variable, term, steps)? {
                return Ok(false);
            }
            self.bindings.insert(variable, term);
        }
        Ok(true)
    }

    pub(crate) fn instantiate<T: Term>(
        &self,
        terms: &mut Terms<'_, T>,
        ids: impl DoubleEndedIterator<Item = Id>,
        steps: &mut Steps,
    ) -> Result<Vec<Id>, OutOfSteps> {
        let mut variables = 0;
        let mut built = HashMap::default();
        let mut results = Vec::new();
        let mut pending: Vec<_> =
            ids.rev().map(|id| Building::Visit(Scoped::new(terms, id, Scope::Left))).collect();
        while let Some(building) = pending.pop() {
            let (term, id) = match building {
                Building::Visit(term) => {
                    let term = self.resolve(term, steps)?;
                    if term.scope == Scope::Ground {
                        results.push(term.id);
                        continue;
                    }
                    if let Some(&id) = built.get(&term) {
                        results.push(id);
                        continue;
                    }
                    if let Node::Application(parts, _) = terms.node(term.id) {
                        pending.push(Building::Build(term, parts.len()));
                        pending.extend(parts.iter().rev().map(|&part| {
                            Building::Visit(Scoped::new(terms, part, term.scope))
                        }));
                        continue;
                    }
                    variables += 1;
                    (term, terms.variable(variables - 1, terms.sort(term.id).clone()))
                }
                Building::Build(term, count) => {
                    let parts = results.split_off(results.len() - count);
                    (term, terms.application(&parts, terms.sort(term.id).clone()))
                }
            };
            results.push(id);
            built.insert(term, id);
        }
        Ok(results)
    }
}
