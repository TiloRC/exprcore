use std::cell::Cell;
use std::collections::HashMap;
use std::hash::{Hash, Hasher};
use std::sync::{LazyLock, Mutex};

use crate::Term;

#[derive(Clone, PartialEq, Eq, Hash)]
enum Shape {
    Atom(String),
    Application(Vec<usize>),
}

#[derive(Default)]
struct Arena {
    shapes: Vec<Shape>,
    places: HashMap<Shape, usize>,
}

static ARENA: LazyLock<Mutex<Arena>> = LazyLock::new(Mutex::default);

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub(super) struct Calls {
    pub(super) head: usize,
    pub(super) args: usize,
    pub(super) eq: usize,
    pub(super) hash: usize,
}

thread_local! {
    static CALLS: Cell<Calls> = const { Cell::new(Calls { head: 0, args: 0, eq: 0, hash: 0 }) };
}

fn count(add: impl Fn(&mut Calls)) {
    let mut calls = CALLS.get();
    add(&mut calls);
    CALLS.set(calls);
}

pub(super) fn calls_during(action: impl FnOnce()) -> Calls {
    CALLS.set(Calls::default());
    action();
    CALLS.get()
}

#[derive(Clone, Debug, Eq)]
pub(super) struct Toy(usize);

impl PartialEq for Toy {
    fn eq(&self, other: &Self) -> bool {
        count(|calls| calls.eq += 1);
        self.0 == other.0
    }
}

impl Hash for Toy {
    fn hash<H: Hasher>(&self, state: &mut H) {
        count(|calls| calls.hash += 1);
        self.0.hash(state);
    }
}

fn place(shape: Shape) -> Toy {
    let mut arena = ARENA.lock().unwrap();
    if let Some(&place) = arena.places.get(&shape) {
        return Toy(place);
    }
    let place = arena.shapes.len();
    arena.shapes.push(shape.clone());
    arena.places.insert(shape, place);
    Toy(place)
}

fn shape(term: &Toy) -> Shape {
    ARENA.lock().unwrap().shapes[term.0].clone()
}

impl Term for Toy {
    type Sort = String;

    fn head(&self) -> Option<Self> {
        count(|calls| calls.head += 1);
        match shape(self) {
            Shape::Atom(_) => None,
            Shape::Application(parts) => Some(Toy(parts[0])),
        }
    }

    fn args(&self) -> Vec<Self> {
        count(|calls| calls.args += 1);
        match shape(self) {
            Shape::Atom(_) => Vec::new(),
            Shape::Application(parts) => parts[1..].iter().copied().map(Toy).collect(),
        }
    }

    fn sort(&self) -> String {
        let mut term = self.clone();
        loop {
            match shape(&term) {
                Shape::Atom(name) => return name.split_once(':').map_or("", |(_, sort)| sort).to_string(),
                Shape::Application(parts) => term = Toy(parts[0]),
            }
        }
    }

    fn identity(&self) -> usize {
        self.0
    }

    fn apply(&self, arg: &Self) -> Option<Self> {
        (self.sort() == arg.sort()).then(|| apply(self, [arg]))
    }
}

pub(super) fn atom(name: &str) -> Toy {
    place(Shape::Atom(name.to_string()))
}

pub(super) fn apply<const N: usize>(head: &Toy, args: [&Toy; N]) -> Toy {
    place(Shape::Application([head].into_iter().chain(args).map(|part| part.0).collect()))
}

pub(super) fn call<const N: usize>(head: &str, args: [&Toy; N]) -> Toy {
    apply(&atom(head), args)
}

pub(super) fn not(e: &Toy) -> Toy {
    call("Not", [e])
}

pub(super) fn nested(depth: usize, innermost: &Toy) -> Toy {
    let f = atom("f");
    (0..depth).fold(innermost.clone(), |e, _| apply(&f, [&e]))
}

pub(super) fn doubled(times: usize, innermost: &Toy) -> Toy {
    let g = atom("g");
    (0..times).fold(innermost.clone(), |e, _| apply(&g, [&e, &e]))
}
