use std::hash::{BuildHasherDefault, DefaultHasher, Hash, Hasher};
use std::iter::successors;

pub(crate) type HashMap<K, V> = std::collections::HashMap<K, V, BuildHasherDefault<DefaultHasher>>;
pub(crate) type HashSet<K> = std::collections::HashSet<K, BuildHasherDefault<DefaultHasher>>;

pub(crate) struct Hashed<T> {
    hash: u64,
    term: T,
}

impl<T: Hash> Hashed<T> {
    pub(crate) fn new(term: T) -> Self {
        let mut hasher = DefaultHasher::new();
        term.hash(&mut hasher);
        Hashed { hash: hasher.finish(), term }
    }
}

#[derive(Clone)]
struct Entry<T, V> {
    term: T,
    value: V,
    next_with_the_same_hash: Option<usize>,
}

#[derive(Clone)]
pub(crate) struct ComparedInOrder<T, V> {
    entries: Vec<Entry<T, V>>,
    first_with_hash: HashMap<u64, usize>,
}

impl<T, V> Default for ComparedInOrder<T, V> {
    fn default() -> Self {
        ComparedInOrder { entries: Vec::new(), first_with_hash: HashMap::default() }
    }
}

impl<T: PartialEq, V> ComparedInOrder<T, V> {
    fn places(&self, hash: u64) -> impl Iterator<Item = usize> + '_ {
        successors(self.first_with_hash.get(&hash).copied(), |&place| self.entries[place].next_with_the_same_hash)
    }

    pub(crate) fn get(&self, key: &Hashed<T>) -> Option<&V> {
        let mut entries = self.places(key.hash).map(|place| &self.entries[place]);
        entries.find(|entry| entry.term == key.term).map(|entry| &entry.value)
    }

    pub(crate) fn insert_new(&mut self, Hashed { hash, term }: Hashed<T>, value: V) {
        let place = self.entries.len();
        let last = self.places(hash).last();
        match last {
            Some(last) => self.entries[last].next_with_the_same_hash = Some(place),
            None => {
                self.first_with_hash.insert(hash, place);
            }
        }
        self.entries.push(Entry { term, value, next_with_the_same_hash: None });
    }

    pub(crate) fn terms(&self) -> impl Iterator<Item = &T> {
        self.entries.iter().map(|entry| &entry.term)
    }
}
