use crate::Term;

fn is_same<T: Term>(a: &T, b: &T) -> bool {
    a.sort() == b.sort() && a == b
}

fn negated<T: Term>(negation: &T, term: &T) -> Option<T> {
    if !is_same(&term.head()?, negation) {
        return None;
    }
    let [arg] = <[T; 1]>::try_from(term.args()).ok()?;
    (negation.apply(&arg)?.sort() == term.sort()).then_some(arg)
}

pub(crate) fn opposites<T: Term>(negation: Option<&T>, query: &T) -> Vec<T> {
    let Some(negation) = negation else {
        return Vec::new();
    };
    negation.apply(query).into_iter().chain(negated(negation, query)).collect()
}
