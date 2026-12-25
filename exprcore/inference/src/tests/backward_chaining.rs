use std::{slice, thread};

use super::toy::{apply, atom, call, calls_during, doubled, nested, not, Calls, Toy};
use crate::Answer::{False, True, Unknown};
use crate::{Answer, BackwardChaining, Engine, Limits, Rule, Session};

const DEEP: usize = 100_000;
const GENEROUS: Limits = Limits { steps: 10_000_000 };

fn gt(a: &Toy, b: &Toy) -> Toy {
    call("Gt", [a, b])
}

fn ne(a: &Toy, b: &Toy) -> Toy {
    call("Ne", [a, b])
}

fn le(a: &Toy, b: &Toy) -> Toy {
    call("Le", [a, b])
}

fn add(a: &Toy, b: &Toy) -> Toy {
    call("Add", [a, b])
}

fn p(e: &Toy) -> Toy {
    call("P", [e])
}

fn q(e: &Toy) -> Toy {
    call("Q", [e])
}

fn implies(premises: &[Toy], conclusion: Toy) -> Rule<Toy> {
    let variables = ["a", "b", "c"].map(atom).to_vec();
    Rule { variables, premises: premises.to_vec(), conclusion }
}

fn engine(rules: &[Rule<Toy>]) -> BackwardChaining<Toy> {
    BackwardChaining::new(rules.to_vec(), Some(atom("Not")))
}

fn session(rules: &[Rule<Toy>], facts: &[Toy]) -> Box<dyn Session<Toy>> {
    engine(rules).assume(facts)
}

fn order_rules() -> Vec<Rule<Toy>> {
    let (a, b, zero) = (atom("a"), atom("b"), atom("0"));
    vec![
        implies(&[gt(&a, &zero)], ne(&a, &zero)),
        implies(&[gt(&a, &zero), gt(&b, &zero)], gt(&add(&a, &b), &zero)),
        implies(&[gt(&a, &b)], not(&le(&a, &b))),
    ]
}

fn transitivity() -> Rule<Toy> {
    let (a, b, c) = (atom("a"), atom("b"), atom("c"));
    implies(&[gt(&a, &b), gt(&b, &c)], gt(&a, &c))
}

#[test]
fn the_worked_example_of_positive_numbers_is_answered() {
    let (x, y, zero) = (atom("x"), atom("y"), atom("0"));
    let session = session(&order_rules(), &[gt(&x, &zero), gt(&y, &zero)]);
    assert_eq!(session.ask(&ne(&add(&x, &y), &zero)), True);
    assert_eq!(session.ask(&le(&x, &zero)), False);
    assert_eq!(session.ask(&gt(&x, &y)), Unknown);
}

#[test]
fn a_nested_session_knows_more_and_leaves_the_outer_session_unchanged() {
    let (x, y, z, zero) = (atom("x"), atom("y"), atom("z"), atom("0"));
    let outer = session(&order_rules(), &[gt(&x, &zero), gt(&y, &zero)]);
    let query = gt(&add(&x, &z), &zero);
    assert_eq!(outer.ask(&query), Unknown);
    let inner = outer.assume(&[gt(&z, &zero)]);
    assert_eq!(inner.ask(&query), True);
    assert_eq!(outer.ask(&query), Unknown);
    drop(outer);
    assert_eq!(inner.ask(&query), True);
}

#[test]
fn nested_sessions_beside_each_other_do_not_share_facts() {
    let (x, y, zero) = (atom("x"), atom("y"), atom("0"));
    let outer = session(&order_rules(), &[]);
    let (left, right) = (outer.assume(&[gt(&x, &zero)]), outer.assume(&[gt(&y, &zero)]));
    assert_eq!([ne(&x, &zero), ne(&y, &zero)].map(|e| left.ask(&e)), [True, Unknown]);
    assert_eq!([ne(&x, &zero), ne(&y, &zero)].map(|e| right.ask(&e)), [Unknown, True]);
}

#[test]
fn a_variable_that_only_the_premises_mention_is_found_by_proving_them() {
    let [w, x, y, z] = ["w", "x", "y", "z"].map(atom);
    let session = session(&[transitivity()], &[gt(&y, &z), gt(&x, &y), gt(&w, &x)]);
    assert_eq!(session.ask(&gt(&w, &z)), True);
    assert_eq!(session.ask(&gt(&z, &w)), Unknown);
    assert_eq!(session.ask(&gt(&w, &w)), Unknown);
}

#[test]
fn a_cycle_of_facts_is_followed_all_the_way_round_and_no_further() {
    let [x, y, z, other] = ["x", "y", "z", "other"].map(atom);
    let session = session(&[transitivity()], &[gt(&x, &y), gt(&y, &z), gt(&z, &x)]);
    assert_eq!(session.ask(&gt(&x, &x)), True);
    assert_eq!(session.ask(&gt(&x, &z)), True);
    assert_eq!(session.ask(&gt(&x, &other)), Unknown);
    assert_eq!(session.ask(&gt(&other, &x)), Unknown);
}

#[test]
fn a_question_that_comes_up_again_gives_all_the_answers_it_gave_before() {
    let (a, x, y) = (atom("a"), atom("x"), atom("y"));
    let [goal, late, later] = ["goal", "late", "later"].map(atom);
    let rules = [
        implies(&[p(&a), call("Never", [&a])], goal.clone()),
        implies(&[late.clone(), p(&a), q(&a)], goal.clone()),
        implies(slice::from_ref(&later), late),
    ];
    assert_eq!(session(&rules, &[p(&x), p(&y), q(&y), later]).ask(&goal), True);
}

#[test]
fn a_rule_that_needs_its_own_conclusion_proves_nothing() {
    let (a, x) = (atom("a"), atom("x"));
    let circular = [implies(&[p(&a)], p(&a)), implies(&[p(&a)], q(&a)), implies(&[q(&a)], p(&a))];
    assert_eq!(session(&circular, &[]).ask(&p(&x)), Unknown);
    assert_eq!(session(&circular, &[q(&x)]).ask(&p(&x)), True);
}

#[test]
fn a_rule_with_no_premises_is_an_axiom() {
    let (a, x, y) = (atom("a"), atom("x"), atom("y"));
    let session = session(&[implies(&[], le(&a, &a))], &[]);
    assert_eq!(session.ask(&le(&add(&x, &y), &add(&x, &y))), True);
    assert_eq!(session.ask(&le(&x, &y)), Unknown);
    assert_eq!(session.ask(&not(&le(&x, &x))), False);
}

#[test]
fn an_axiom_can_prove_a_premise_without_choosing_a_value_for_its_variable() {
    let (a, b, x) = (atom("a"), atom("b"), atom("x"));
    let rules = [implies(&[], p(&a)), implies(&[p(&b)], q(&a))];
    assert_eq!(session(&rules, &[]).ask(&q(&x)), True);
}

#[test]
fn a_variable_stands_for_the_same_term_everywhere_in_one_use_of_a_rule() {
    let (a, x, y) = (atom("a"), atom("x"), atom("y"));
    let rules = [implies(&[p(&a), q(&a)], atom("both"))];
    assert_eq!(session(&rules, &[p(&x), q(&y)]).ask(&atom("both")), Unknown);
    assert_eq!(session(&rules, &[p(&x), p(&y), q(&y)]).ask(&atom("both")), True);
}

#[test]
fn a_variable_stands_for_different_terms_in_different_uses_of_a_rule() {
    let (x, y, zero) = (atom("x"), atom("y"), atom("0"));
    let sum = add(&add(&x, &y), &add(&y, &add(&x, &x)));
    let session = session(&order_rules(), &[gt(&x, &zero), gt(&y, &zero)]);
    assert_eq!(session.ask(&gt(&sum, &zero)), True);
    assert_eq!(session.ask(&gt(&add(&sum, &atom("z")), &zero)), Unknown);
}

#[test]
fn a_variable_of_a_rule_is_an_ordinary_term_in_a_fact_or_a_query() {
    let (a, b, x) = (atom("a"), atom("b"), atom("x"));
    let session = session(&[implies(&[p(&a)], q(&a))], &[p(&a)]);
    assert_eq!(session.ask(&q(&a)), True);
    assert_eq!(session.ask(&p(&x)), Unknown);
    assert_eq!(session.ask(&q(&x)), Unknown);
    assert_eq!(session.ask(&q(&b)), Unknown);
}

#[test]
fn a_symbol_is_a_variable_only_in_the_rules_that_list_it() {
    let (a, x) = (atom("a"), atom("x"));
    let about_a_itself = Rule { variables: vec![], premises: vec![], conclusion: p(&a) };
    let session = session(&[about_a_itself, implies(&[p(&a)], q(&a))], &[]);
    assert_eq!(session.ask(&q(&a)), True);
    assert_eq!(session.ask(&q(&x)), Unknown);
}

#[test]
fn a_variable_can_be_the_head_of_an_application_or_a_whole_conclusion() {
    let (a, b, x, h) = (atom("a"), atom("b"), atom("x"), atom("h"));
    let rules = [implies(&[call("Even", [&a])], apply(&a, [&b])), implies(&[atom("absurd")], a)];
    let session = session(&rules, &[call("Even", [&h])]);
    assert_eq!(session.ask(&apply(&h, [&x])), True);
    assert_eq!(session.ask(&call("k", [&x])), Unknown);
    assert_eq!(session.assume(&[atom("absurd")]).ask(&call("k", [&x])), True);
}

fn rule_about(variables: &[&Toy], premises: &[&Toy], conclusion: &Toy) -> Rule<Toy> {
    Rule {
        variables: variables.iter().copied().cloned().collect(),
        premises: premises.iter().copied().cloned().collect(),
        conclusion: conclusion.clone(),
    }
}

#[test]
fn a_variable_that_is_a_whole_premise_or_a_whole_conclusion_stands_only_for_terms_of_its_sort() {
    let [item, fact, other_fact, goal, other_goal] = ["i:Item", "x:Item", "x:Other", "g:Item", "g:Other"].map(atom);
    let everything = session(&[rule_about(&[&item], &[], &item)], &[]);
    assert_eq!([&goal, &other_goal].map(|e| everything.ask(e)), [True, Unknown]);
    let from_a_fact = engine(&[rule_about(&[&item], &[&item], &other_goal)]);
    assert_eq!([&fact, &other_fact].map(|e| from_a_fact.assume(slice::from_ref(e)).ask(&other_goal)), [True, Unknown]);
}

#[test]
fn a_variable_in_an_argument_stands_only_for_terms_of_its_sort() {
    let [item, fact, other_fact] = ["i:Item", "x:Item", "x:Other"].map(atom);
    let applied = call("f:Item", [&other_fact]);
    let session = session(&[rule_about(&[&item], &[&p(&item)], &q(&item))], &[p(&fact), p(&other_fact), p(&applied)]);
    assert_eq!([&fact, &other_fact, &applied].map(|e| session.ask(&q(e))), [True, Unknown, True]);
}

#[test]
fn a_variable_keeps_its_sort_when_it_is_bound_to_another_variable() {
    let [i, j, k] = ["i:Item", "j:Item", "k:Other"].map(atom);
    let [fact, other_fact, goal] = ["x:Item", "x:Other", "goal"].map(atom);
    let same = |a, b| call("Same", [a, b]);
    let reflexive = |e| rule_about(&[e], &[], &same(e, e));
    let through = rule_about(&[&i, &j], &[&same(&i, &j), &p(&j)], &goal);
    let mixed = rule_about(&[&i, &k], &[&same(&i, &k)], &goal);
    for (rules, expected) in [
        ([reflexive(&i), through.clone()], [True, Unknown]),
        ([reflexive(&k), through], [Unknown, Unknown]),
        ([reflexive(&i), mixed.clone()], [Unknown, Unknown]),
        ([reflexive(&k), mixed], [Unknown, Unknown]),
    ] {
        assert_eq!([&fact, &other_fact].map(|e| session(&rules, &[p(e)]).ask(&goal)), expected);
    }
}

#[test]
fn questions_that_differ_only_in_the_sort_of_a_variable_are_answered_apart() {
    let [item, other, fact, goal, never] = ["i:Item", "i:Other", "x:Other", "goal", "never"].map(atom);
    let rules = [rule_about(&[&item], &[&p(&item), &never], &goal), rule_about(&[&other], &[&p(&other)], &goal)];
    assert_eq!(session(&rules, &[p(&fact)]).ask(&goal), True);
}

#[test]
fn the_negation_is_derived_only_for_a_query_that_it_applies_to() {
    let [v, item, absurd] = ["v", "x:Item", "absurd"].map(atom);
    let session = session(&[rule_about(&[&v], &[&absurd], &not(&v)), implies(&[], absurd.clone())], &[]);
    assert_eq!(session.ask(&atom("x")), False);
    assert_eq!(session.ask(&item), Unknown);
    let everything = engine(&[rule_about(&[&v], &[], &v)]).assume(&[]);
    assert_eq!([atom("x"), item].map(|e| everything.ask(&e)), [True, Unknown]);
}

#[test]
fn a_variable_is_never_matched_with_a_term_that_contains_it() {
    let (a, b) = (atom("a"), atom("b"));
    let same = call("Same", [&a, &a]);
    let around_itself = call("Same", [&b, &call("f", [&b])]);
    let round_about = call("Pair", [&call("f", [&a]), &call("f", [&b]), &a, &b]);
    let rules = [
        implies(&[], same),
        implies(&[around_itself], atom("infinite")),
        implies(&[], call("Pair", [&a, &b, &b, &a])),
        implies(&[round_about], atom("infinite")),
        implies(&[atom("finite")], atom("infinite")),
    ];
    assert_eq!(session(&rules, &[]).ask(&atom("infinite")), Unknown);
    assert_eq!(session(&rules, &[atom("finite")]).ask(&atom("infinite")), True);
}

#[test]
fn a_query_is_false_where_its_negation_is_derivable() {
    let (a, x) = (atom("a"), atom("x"));
    let rules = [implies(&[p(&a)], not(&q(&a)))];
    let session = session(&rules, &[p(&x)]);
    assert_eq!(session.ask(&q(&x)), False);
    assert_eq!(session.ask(&not(&q(&x))), True);
    assert_eq!(session.ask(&not(&p(&x))), False);
    assert_eq!(session.ask(&not(&not(&p(&x)))), Unknown);
    let without_negation = BackwardChaining::new(rules.to_vec(), None).assume(&[p(&x)]);
    assert_eq!(without_negation.ask(&q(&x)), Unknown);
    assert_eq!(without_negation.ask(&not(&p(&x))), Unknown);
}

#[test]
fn a_derivable_query_is_true_even_where_its_negation_is_derivable_too() {
    let (a, x, y) = (atom("a"), atom("x"), atom("y"));
    let rules = [implies(&[p(&a)], q(&a)), implies(&[p(&a)], not(&q(&a)))];
    for rules in [rules.to_vec(), rules.iter().rev().cloned().collect()] {
        let session = session(&rules, &[p(&x)]);
        assert_eq!(session.ask(&not(&q(&x))), True);
        assert_eq!(session.ask(&q(&x)), True);
        assert_eq!(session.ask(&q(&y)), Unknown);
    }
}

#[test]
fn an_answer_does_not_depend_on_what_was_asked_before() {
    let [w, x, y, z, zero] = ["w", "x", "y", "z", "0"].map(atom);
    let rules: Vec<_> = order_rules().into_iter().chain([transitivity()]).collect();
    let facts = [gt(&w, &x), gt(&x, &y), gt(&y, &zero), gt(&z, &z)];
    let terms = [&w, &x, &y, &z, &zero, &add(&w, &y), &add(&z, &x)];
    let queries: Vec<_> =
        terms.iter().flat_map(|a| terms.iter().flat_map(|b| [gt(a, b), ne(a, b), le(a, b), not(&gt(a, b))])).collect();
    for steps in [0, 5, 20, 40, 80, 160, 320, 5_000] {
        let engine = engine(&rules).with_limits(Limits { steps });
        let fresh: Vec<_> = queries.iter().map(|query| engine.assume(&facts).ask(query)).collect();
        let (forwards, backwards) = (engine.assume(&facts), engine.assume(&facts[..2]).assume(&facts[2..]));
        for _ in 0..2 {
            assert_eq!(queries.iter().map(|query| forwards.ask(query)).collect::<Vec<_>>(), fresh);
            let mut answers: Vec<_> = queries.iter().rev().map(|query| backwards.ask(query)).collect();
            answers.reverse();
            assert_eq!(answers, fresh);
        }
    }
}

#[test]
fn a_rule_set_that_asks_ever_larger_questions_reaches_a_limit() {
    let (a, x) = (atom("a"), atom("x"));
    let rules = [implies(&[p(&call("f", [&a]))], p(&a))];
    assert_eq!(session(&rules, &[]).ask(&p(&x)), Unknown);
    assert_eq!(session(&rules, &[p(&nested(50, &x))]).ask(&p(&x)), True);
}

#[test]
fn a_rule_set_that_finds_ever_more_answers_reaches_a_limit() {
    let (a, x) = (atom("a"), atom("x"));
    let rules = [implies(&[p(&a)], p(&call("f", [&a]))), implies(&[p(&a), q(&a)], atom("goal"))];
    assert_eq!(session(&rules, &[p(&x)]).ask(&atom("goal")), Unknown);
    assert_eq!(session(&rules, &[p(&x), q(&nested(20, &x))]).ask(&atom("goal")), True);
}

#[test]
fn an_endless_rule_does_not_hide_an_answer_that_another_rule_gives() {
    let (a, x) = (atom("a"), atom("x"));
    let rules = [implies(&[p(&call("f", [&a]))], p(&a)), implies(&[q(&a)], p(&a))];
    assert_eq!(session(&rules, &[q(&x)]).ask(&p(&x)), True);
}

#[test]
fn a_query_whose_search_never_ends_is_false_where_its_negation_is_a_fact() {
    let (a, x) = (atom("a"), atom("x"));
    let endless = [implies(&[p(&call("f", [&a]))], p(&a)), implies(&[not(&p(&a))], q(&a))];
    let session = session(&endless, &[not(&p(&x))]);
    assert_eq!(session.ask(&p(&x)), False);
    assert_eq!(session.ask(&not(&q(&x))), False);
    assert_eq!(session.ask(&p(&atom("y"))), Unknown);
}

#[test]
fn an_endless_search_for_one_negation_leaves_steps_for_the_other() {
    let (a, x) = (atom("a"), atom("x"));
    let not_not = |e| not(&not(e));
    let endless = [
        implies(&[not_not(&p(&call("f", [&a])))], not_not(&p(&a))),
        implies(&[not(&p(&call("f", [&a])))], not(&p(&a))),
    ];
    for steps in [4, 5, 100, 100_000] {
        let session = engine(&endless).with_limits(Limits { steps }).assume(&[p(&x)]);
        assert_eq!(session.ask(&not(&p(&x))), False);
    }
}

fn answers_by_steps(rules: &[Rule<Toy>], facts: &[Toy], query: &Toy) -> Vec<Answer> {
    (0..300).map(|steps| engine(rules).with_limits(Limits { steps }).assume(facts).ask(query)).collect()
}

fn assert_unknown_until_it_is(answer: Answer, answers: &[Answer]) -> usize {
    let first = answers.iter().position(|&found| found != Unknown).unwrap();
    assert!(first > 0);
    assert!(answers[first..].iter().all(|&found| found == answer), "{answers:?}");
    first
}

fn a_long_way_to_p() -> [Rule<Toy>; 3] {
    let [a, end, start] = ["a", "end", "start"].map(atom);
    [
        implies(&[q(&call("f", [&a]))], p(&a)),
        implies(&[call("Link", [&a, &end])], q(&call("f", [&a]))),
        implies(slice::from_ref(&start), call("Link", [&a, &end])),
    ]
}

#[test]
fn where_a_query_and_its_negation_both_follow_the_answer_can_depend_on_the_steps() {
    let (x, start) = (atom("x"), atom("start"));
    let answers = answers_by_steps(&a_long_way_to_p(), &[start.clone(), not(&p(&x))], &p(&x));
    let first_true = answers.iter().position(|&answer| answer == True).unwrap();
    assert_eq!(assert_unknown_until_it_is(False, &answers[..first_true]), 1);
    assert!(answers[first_true..].iter().all(|&answer| answer == True));
}

#[test]
fn where_the_facts_and_rules_can_all_hold_more_steps_only_turn_unknown_into_an_answer() {
    let (x, start) = (atom("x"), atom("start"));
    let rules = a_long_way_to_p();
    assert_unknown_until_it_is(True, &answers_by_steps(&rules, slice::from_ref(&start), &p(&x)));
    assert_unknown_until_it_is(False, &answers_by_steps(&rules, slice::from_ref(&start), &not(&p(&x))));
    assert_unknown_until_it_is(False, &answers_by_steps(&rules, &[not(&p(&x))], &p(&x)));
}

#[test]
fn the_search_for_a_query_takes_at_most_half_of_the_steps_and_only_where_there_is_a_negation() {
    let (x, start) = (atom("x"), atom("start"));
    let first = |negation: Option<Toy>| {
        (0..300).position(|steps| {
            let engine = BackwardChaining::new(a_long_way_to_p().to_vec(), negation.clone());
            engine.with_limits(Limits { steps }).assume(slice::from_ref(&start)).ask(&p(&x)) == True
        })
    };
    let alone = first(None).unwrap();
    assert_eq!(first(Some(atom("Not"))), Some(2 * alone));
}

#[test]
fn a_query_that_the_negation_does_not_apply_to_gets_all_of_the_steps() {
    let (a, start, goal) = (atom("a"), atom("start:Item"), atom("goal:Item"));
    let rules = [implies(slice::from_ref(&start), goal.clone()), implies(slice::from_ref(&a), atom("other"))];
    for steps in 0..50 {
        let [with, without] = [Some(atom("Not")), None].map(|negation| {
            let engine = BackwardChaining::new(rules.to_vec(), negation).with_limits(Limits { steps });
            engine.assume(slice::from_ref(&start)).ask(&goal)
        });
        assert_eq!(with, without);
        assert!(steps < 20 || with == True);
    }
}

#[test]
fn the_searches_for_the_negation_get_the_steps_that_the_search_for_the_query_leaves() {
    let (x, start) = (atom("x"), atom("start"));
    let first = |query: &Toy| {
        let answers = answers_by_steps(&a_long_way_to_p(), slice::from_ref(&start), query);
        answers.iter().position(|&answer| answer != Unknown).unwrap()
    };
    let (of_the_query, of_the_negation) = (first(&p(&x)), first(&not(&p(&x))));
    assert!(of_the_query / 2 < of_the_negation && of_the_negation < of_the_query, "{of_the_query} {of_the_negation}");
}

#[test]
fn an_answer_found_within_a_number_of_steps_is_found_within_any_larger_number() {
    let (x, y, zero) = (atom("x"), atom("y"), atom("0"));
    let query = ne(&add(&x, &y), &zero);
    assert_unknown_until_it_is(True, &answers_by_steps(&order_rules(), &[gt(&x, &zero), gt(&y, &zero)], &query));
}

#[test]
fn deep_facts_and_queries_are_answered() {
    let (a, x, y) = (atom("a"), nested(DEEP, &atom("x")), nested(DEEP, &atom("y")));
    let session = session(&[implies(&[p(&a)], q(&a))], &[p(&x), not(&p(&y))]);
    assert_eq!([p(&x), q(&x), p(&y), q(&y), not(&q(&x))].map(|e| session.ask(&e)), [True, True, False, Unknown, False]);
}

#[test]
fn deep_terms_inside_a_rule_are_matched() {
    let (a, x, y) = (atom("a"), atom("x"), atom("y"));
    let rules = [
        implies(&[p(&nested(DEEP, &a))], q(&nested(DEEP, &a))),
        implies(&[q(&a), call("Same", [&a, &nested(DEEP, &a)])], atom("infinite")),
        implies(&[], call("Same", [&a, &a])),
    ];
    let facts = [p(&nested(DEEP, &x))];
    let session = engine(&rules).with_limits(GENEROUS).assume(&facts);
    assert_eq!(session.ask(&q(&nested(DEEP, &x))), True);
    assert_eq!(session.ask(&q(&nested(DEEP, &y))), Unknown);
    assert_eq!(session.ask(&atom("infinite")), Unknown);
    assert_eq!(engine(&rules).assume(&facts).ask(&q(&nested(DEEP, &x))), Unknown);
}

#[test]
fn a_deep_derivation_is_followed() {
    let (x, zero) = (atom("x"), atom("0"));
    let sum = (0..DEEP).fold(x.clone(), |e, _| add(&e, &x));
    let engine = engine(&order_rules()).with_limits(GENEROUS);
    assert_eq!(engine.assume(&[gt(&x, &zero)]).ask(&gt(&sum, &zero)), True);
    assert_eq!(session(&order_rules(), &[gt(&x, &zero)]).ask(&gt(&sum, &zero)), Unknown);
}

#[test]
fn a_term_with_shared_parts_is_not_expanded() {
    let (a, b, x) = (atom("a"), atom("b"), atom("x"));
    let shared = |e| doubled(200, e);
    let rules = [implies(&[p(&shared(&a)), p(&b)], q(&shared(&a))), implies(&[], call("Same", [&a, &a]))];
    let session = session(&rules, &[p(&shared(&x))]);
    assert_eq!(session.ask(&p(&shared(&x))), True);
    assert_eq!(session.ask(&q(&shared(&x))), True);
    assert_eq!(session.ask(&call("Same", [&shared(&x), &shared(&x)])), True);
    assert_eq!(session.ask(&call("Same", [&shared(&x), &shared(&b)])), Unknown);
}

#[test]
fn many_nested_sessions_can_be_opened() {
    let x = atom("x");
    let engine = engine(&[]);
    let session = (0..2_000).fold(engine.assume(&[p(&x)]), |session, _| session.assume(&[]));
    assert_eq!(session.ask(&p(&x)), True);
}

#[test]
fn a_question_reads_each_distinct_part_of_the_query_once() {
    let (x, y, zero) = (atom("x"), atom("y"), atom("0"));
    let session = session(&order_rules(), &[gt(&x, &zero), gt(&y, &zero)]);
    let query = ne(&add(&x, &y), &zero);
    let calls = calls_during(|| assert_eq!(session.ask(&query), True));
    assert_eq!(calls, Calls { head: 9, args: 3, eq: 6, hash: 6 });
}

#[test]
fn a_session_answers_from_several_threads() {
    let (x, y, zero) = (atom("x"), atom("y"), atom("0"));
    let session = session(&order_rules(), &[gt(&x, &zero), gt(&y, &zero)]);
    thread::scope(|scope| {
        for _ in 0..4 {
            scope.spawn(|| assert_eq!(session.ask(&ne(&add(&x, &y), &zero)), True));
        }
    });
}
