use std::hash::{DefaultHasher, Hash, Hasher};

#[derive(Clone)]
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

    pub(crate) fn term(&self) -> &T {
        &self.term
    }
}

impl<T: PartialEq> PartialEq for Hashed<T> {
    fn eq(&self, other: &Self) -> bool {
        self.hash == other.hash && self.term == other.term
    }
}

impl<T: Eq> Eq for Hashed<T> {}

impl<T> Hash for Hashed<T> {
    fn hash<H: Hasher>(&self, state: &mut H) {
        state.write_u64(self.hash);
    }
}
