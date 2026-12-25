use std::hash::{BuildHasherDefault, DefaultHasher, Hasher};
use std::iter::successors;

use crate::Term;

pub(crate) type HashMap<K, V> = std::collections::HashMap<K, V, BuildHasherDefault<DefaultHasher>>;
pub(crate) type HashSet<K> = std::collections::HashSet<K, BuildHasherDefault<DefaultHasher>>;

#[derive(Clone)]
pub(crate) struct Hashed<T: Term> {
    hash: u64,
    sort: T::Sort,
    term: T,
}

impl<T: Term> Hashed<T> {
    pub(crate) fn new(term: T) -> Self {
        let mut hasher = DefaultHasher::new();
        term.hash(&mut hasher);
        Hashed { hash: hasher.finish(), sort: term.sort(), term }
    }

    pub(crate) fn sort(&self) -> &T::Sort {
        &self.sort
    }

    fn is_same_term(&self, other: &Self) -> bool {
        self.hash == other.hash && self.sort == other.sort && self.term == other.term
    }
}

#[derive(Clone)]
struct Entry<T: Term, V> {
    key: Hashed<T>,
    value: V,
    next_with_the_same_hash: Option<usize>,
}

#[derive(Clone)]
pub(crate) struct ComparedInOrder<T: Term, V> {
    entries: Vec<Entry<T, V>>,
    first_with_hash: HashMap<u64, usize>,
}

impl<T: Term, V> Default for ComparedInOrder<T, V> {
    fn default() -> Self {
        ComparedInOrder { entries: Vec::new(), first_with_hash: HashMap::default() }
    }
}

impl<T: Term, V> ComparedInOrder<T, V> {
    fn places(&self, hash: u64) -> impl Iterator<Item = usize> + '_ {
        successors(self.first_with_hash.get(&hash).copied(), |&place| self.entries[place].next_with_the_same_hash)
    }

    pub(crate) fn get(&self, key: &Hashed<T>) -> Option<&V> {
        let mut entries = self.places(key.hash).map(|place| &self.entries[place]);
        entries.find(|entry| entry.key.is_same_term(key)).map(|entry| &entry.value)
    }

    pub(crate) fn insert_new(&mut self, key: Hashed<T>, value: V) {
        let hash = key.hash;
        let place = self.entries.len();
        let last = self.places(hash).last();
        match last {
            Some(last) => self.entries[last].next_with_the_same_hash = Some(place),
            None => {
                self.first_with_hash.insert(hash, place);
            }
        }
        self.entries.push(Entry { key, value, next_with_the_same_hash: None });
    }

    pub(crate) fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    pub(crate) fn terms(&self) -> impl Iterator<Item = &T> {
        self.entries.iter().map(|entry| &entry.key.term)
    }
}
