use std::hash::{Hash, Hasher};
use std::slice;
use std::sync::Arc;

use super::random_rules::Random;
use crate::Answer::{self, False, True, Unknown};
use crate::{BackwardChaining, Engine, Limits, Lookup, Rule, Term};

struct Data {
    name: &'static str,
    sort: &'static str,
    head_and_args: Vec<Typed>,
}

#[derive(Clone)]
struct Typed(Arc<Data>);

impl PartialEq for Typed {
    fn eq(&self, other: &Self) -> bool {
        self.0.name == other.0.name && self.0.head_and_args == other.0.head_and_args
    }
}

impl Eq for Typed {}

impl Hash for Typed {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.0.name.hash(state);
        self.0.head_and_args.hash(state);
    }
}

impl Term for Typed {
    type Sort = &'static str;

    fn head(&self) -> Option<Self> {
        self.0.head_and_args.first().cloned()
    }

    fn args(&self) -> Vec<Self> {
        self.0.head_and_args[1..].to_vec()
    }

    fn sort(&self) -> &'static str {
        self.0.sort
    }

    fn identity(&self) -> usize {
        Arc::as_ptr(&self.0) as usize
    }

    fn apply(&self, arg: &Self) -> Option<Self> {
        (self.0.sort == "Negation" && arg.0.sort == "Bool").then(|| apply(self, slice::from_ref(arg), "Bool"))
    }
}

fn atom(name: &'static str, sort: &'static str) -> Typed {
    Typed(Arc::new(Data { name, sort, head_and_args: Vec::new() }))
}

fn apply(head: &Typed, args: &[Typed], sort: &'static str) -> Typed {
    Typed(Arc::new(Data { name: "", sort, head_and_args: [slice::from_ref(head), args].concat() }))
}

fn nil(sort: &'static str) -> Typed {
    apply(&atom("nil", "Constructor"), &[], sort)
}

fn is_empty(e: &Typed) -> Typed {
    apply(&atom("is_empty", "Predicate"), slice::from_ref(e), "Bool")
}

fn goal() -> Typed {
    atom("goal", "Bool")
}

fn rule(variables: &[&Typed], premises: &[&Typed], conclusion: &Typed) -> Rule<Typed> {
    let cloned = |terms: &[&Typed]| terms.iter().copied().cloned().collect();
    Rule { variables: cloned(variables), premises: cloned(premises), conclusion: conclusion.clone() }
}

fn derived(rules: &[Rule<Typed>], facts: &[Typed], query: &Typed) -> Answer {
    BackwardChaining::new(rules.to_vec(), Some(atom("Not", "Negation"))).assume(facts).ask(query)
}

fn looked_up(facts: &[Typed], query: &Typed) -> Answer {
    Lookup::new(Some(atom("Not", "Negation"))).assume(facts).ask(query)
}

#[test]
fn facts_that_differ_only_in_their_sort_are_different_facts() {
    let not = |e: &Typed| e.0.sort.eq("Bool").then(|| apply(&atom("Not", "Negation"), slice::from_ref(e), "Bool"));
    for of in [nil, |sort| atom("empty", sort), |sort| is_empty(&nil(sort))] {
        let (ints, bools) = (of("Ints"), of("Bools"));
        for facts in [[ints.clone()], [bools.clone()]] {
            let expected = |query: &Typed| if Arc::ptr_eq(&query.0, &facts[0].0) { True } else { Unknown };
            for query in [&ints, &bools] {
                assert_eq!([looked_up(&facts, query), derived(&[], &facts, query)], [expected(query); 2]);
            }
        }
        let both = [ints.clone(), bools.clone()];
        for query in &both {
            assert_eq!([looked_up(&both, query), derived(&[], &both, query)], [True; 2]);
        }
        if let Some(negated) = not(&ints) {
            assert_eq!(derived(&[], slice::from_ref(&ints), &negated), False);
            assert_eq!(derived(&[], slice::from_ref(&bools), &negated), Unknown);
            assert_eq!(looked_up(slice::from_ref(&negated), &ints), False);
            assert_eq!(looked_up(slice::from_ref(&negated), &bools), Unknown);
        }
    }
}

#[test]
fn a_negation_whose_parts_differ_only_in_their_sorts_is_another_negation() {
    let not_for = |sort| apply(&atom("not_for", "Constructor"), &[nil(sort)], "Negation");
    let negated = not_for("Bools").apply(&goal()).unwrap();
    for (sort, expected) in [("Ints", Unknown), ("Bools", False)] {
        let engines: [Box<dyn Engine<Typed>>; 2] =
            [Box::new(Lookup::new(Some(not_for(sort)))), Box::new(BackwardChaining::new(Vec::new(), Some(not_for(sort))))];
        for engine in engines {
            assert_eq!(engine.assume(&[goal()]).ask(&negated), expected);
            assert_eq!(engine.assume(slice::from_ref(&negated)).ask(&goal()), expected);
        }
    }
}

#[test]
fn a_term_is_a_variable_of_a_rule_only_where_all_its_parts_have_the_sorts_of_the_listed_one() {
    let tag = |sort| apply(&atom("Tag", "Constructor"), &[nil(sort)], "Elem");
    let pair = |a: &Typed, b: &Typed| apply(&atom("Pair", "Predicate"), &[a.clone(), b.clone()], "Bool");
    let z = atom("z", "Elem");
    let axiom = rule(&[&tag("Ints")], &[], &pair(&tag("Ints"), &tag("Bools")));
    assert_eq!(derived(slice::from_ref(&axiom), &[], &pair(&z, &z)), Unknown);
    assert_eq!(derived(slice::from_ref(&axiom), &[], &pair(&z, &tag("Bools"))), True);
    assert_eq!(derived(slice::from_ref(&axiom), &[], &pair(&z, &tag("Ints"))), Unknown);
}

#[test]
fn an_unused_rule_about_a_term_does_not_change_the_sort_of_an_equal_looking_fact() {
    let x = atom("x", "Ints");
    let from_ints = rule(&[&x], &[&x], &goal());
    let unused = rule(&[], &[&nil("Ints")], &atom("unused", "Bool"));
    for rules in [vec![from_ints.clone()], vec![unused.clone(), from_ints.clone()], vec![from_ints, unused]] {
        assert_eq!(derived(&rules, &[nil("Bools")], &goal()), Unknown);
        assert_eq!(derived(&rules, &[nil("Bools"), nil("Ints")], &goal()), True);
    }
}

#[test]
fn an_application_matches_only_an_application_of_its_sort() {
    let (x, a) = (atom("x", "Element"), atom("a", "Element"));
    let annotated = |e: &Typed, sort| apply(&atom("annotated", "Constructor"), slice::from_ref(e), sort);
    let whole = rule(&[&x], &[&annotated(&x, "A")], &goal());
    let inside = rule(&[&x], &[&is_empty(&annotated(&x, "A"))], &goal());
    for sort in ["A", "B"] {
        let expected = if sort == "A" { True } else { Unknown };
        assert_eq!(derived(slice::from_ref(&whole), &[annotated(&a, sort)], &goal()), expected);
        assert_eq!(derived(slice::from_ref(&inside), &[is_empty(&annotated(&a, sort))], &goal()), expected);
        let conclusion = rule(&[&x], &[], &annotated(&x, "A"));
        assert_eq!(derived(&[conclusion], &[], &annotated(&a, sort)), expected);
        let between_rules = [rule(&[&x], &[], &annotated(&x, sort)), whole.clone()];
        assert_eq!(derived(&between_rules, &[], &goal()), expected);
    }
}

#[test]
fn questions_that_differ_only_in_the_sort_of_an_application_are_answered_apart() {
    let never = atom("never", "Bool");
    let rules = [rule(&[], &[&nil("Ints"), &never], &goal()), rule(&[], &[&nil("Bools")], &goal())];
    assert_eq!(derived(&rules, &[nil("Bools")], &goal()), True);
    assert_eq!(derived(&rules, &[nil("Ints")], &goal()), Unknown);
}

#[test]
fn a_negation_of_another_sort_is_not_the_negation_of_a_query() {
    let other = apply(&atom("Not", "Negation"), &[goal()], "Other");
    let of_another_head = apply(&atom("Not", "Other"), &[goal()], "Bool");
    for negated in [other, of_another_head] {
        for (fact, query) in [(&negated, &goal()), (&goal(), &negated)] {
            let facts = slice::from_ref(fact);
            assert_eq!([looked_up(facts, query), derived(&[], facts, query)], [Unknown; 2]);
        }
    }
}

#[test]
fn a_compound_term_that_a_rule_lists_as_a_variable_is_one_wherever_it_occurs() {
    let var = |name, sort| apply(&atom("Var", "Constructor"), &[atom(name, "Name")], sort);
    let (x, y, a) = (var("x", "Ints"), var("y", "Ints"), atom("a", "Ints"));
    let all_are_empty = rule(&[&x], &[], &is_empty(&x));
    assert_eq!(derived(slice::from_ref(&all_are_empty), &[], &is_empty(&a)), True);
    assert_eq!(derived(slice::from_ref(&all_are_empty), &[], &is_empty(&atom("a", "Bools"))), Unknown);
    let whole = rule(&[&x], &[&x], &goal());
    assert_eq!(derived(slice::from_ref(&whole), slice::from_ref(&a), &goal()), True);
    assert_eq!(derived(slice::from_ref(&whole), &[atom("a", "Bools")], &goal()), Unknown);
    let not_listed = rule(&[&x], &[], &is_empty(&y));
    assert_eq!(derived(slice::from_ref(&not_listed), &[], &is_empty(&a)), Unknown);
    let of_another_sort = rule(&[&x], &[], &is_empty(&var("x", "Bools")));
    assert_eq!(derived(&[of_another_sort], &[], &is_empty(&atom("a", "Bools"))), Unknown);
    let around = apply(&atom("Around", "Constructor"), slice::from_ref(&x), "Ints");
    let both = rule(&[&x, &around], &[&is_empty(&around)], &goal());
    assert_eq!(derived(&[both], &[is_empty(&a)], &goal()), True);
}

const PLACEHOLDERS: [[&str; 2]; 4] = [["x", "Bool"], ["x", "Ints"], ["y", "Bool"], ["y", "Ints"]];

fn placeholder(number: usize) -> [Typed; 2] {
    let [name, sort] = PLACEHOLDERS[number];
    let compound = apply(&atom("Placeholder", "Constructor"), &[atom(name, sort)], sort);
    [compound, atom(["x of Bool", "x of Ints", "y of Bool", "y of Ints"][number], sort)]
}

fn random_term(random: &mut Random, depth: usize, has_variables: bool) -> [Typed; 2] {
    let of_sort = random.below(2);
    let sort = ["Bool", "Ints"][of_sort];
    if depth == 0 || random.below(3) == 0 {
        let choice = random.below(if has_variables { 3 } else { 1 });
        return match choice {
            0 => [atom("c", sort), atom(["c of Bool", "c of Ints"][of_sort], sort)],
            _ => placeholder(2 * (choice - 1) + of_sort),
        };
    }
    let args: Vec<_> = (0..random.below(3)).map(|_| random_term(random, depth - 1, has_variables)).collect();
    let head = |i: usize| atom([["f", "f"], ["f of Bool", "f of Ints"]][i][of_sort], "Constructor");
    [0, 1].map(|i| apply(&head(i), &args.iter().map(|arg| arg[i].clone()).collect::<Vec<_>>(), sort))
}

#[test]
fn terms_that_differ_only_in_their_sorts_are_told_apart_as_well_as_terms_with_other_names() {
    let mut random = Random(3);
    let mut counts = [0; 3];
    for _ in 0..3_000 {
        let rules: Vec<_> = (0..1 + random.below(4))
            .map(|_| {
                let premises: Vec<_> = (0..random.below(3)).map(|_| random_term(&mut random, 2, true)).collect();
                (premises, random_term(&mut random, 2, true))
            })
            .collect();
        let facts: Vec<_> = (0..random.below(5)).map(|_| random_term(&mut random, 2, false)).collect();
        let queries: Vec<_> = (0..6).map(|_| random_term(&mut random, 2, false)).chain(facts.iter().cloned()).collect();
        let answers = [0, 1].map(|i| {
            let variables: Vec<_> = (0..PLACEHOLDERS.len()).map(|number| placeholder(number)[i].clone()).collect();
            let rules = rules.iter().map(|(premises, conclusion)| Rule {
                variables: variables.clone(),
                premises: premises.iter().map(|premise| premise[i].clone()).collect(),
                conclusion: conclusion[i].clone(),
            });
            let not = atom("Not", "Negation");
            let engine = BackwardChaining::new(rules.collect(), Some(not.clone())).with_limits(Limits { steps: 1_000 });
            let facts: Vec<_> = facts.iter().map(|fact| fact[i].clone()).collect();
            let sessions = [engine.assume(&facts), Lookup::new(Some(not.clone())).assume(&facts)];
            let asked = queries.iter().flat_map(|query| not.apply(&query[i]).into_iter().chain([query[i].clone()]));
            asked.map(|query| sessions.each_ref().map(|session| session.ask(&query))).collect::<Vec<_>>()
        });
        assert_eq!(answers[0], answers[1]);
        for &[derived, looked_up] in &answers[0] {
            assert!(looked_up == Unknown || derived == looked_up || derived == True, "{derived:?} {looked_up:?}");
            counts[derived as usize] += 1;
        }
    }
    assert!(counts.iter().all(|&count| count > 1_000), "{counts:?}");
}
