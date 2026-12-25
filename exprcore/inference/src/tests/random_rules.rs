use std::collections::HashSet;

use super::toy::{atom, call, not, Toy};
use crate::Answer::{False, True, Unknown};
use crate::{BackwardChaining, Engine, Limits, Lookup, Rule};

const CONSTANTS: usize = 3;
const VARIABLES: usize = 3;
const PREDICATES: usize = 3;

type Literal = (bool, usize, [usize; 2]);

pub(super) struct Random(pub(super) u64);

impl Random {
    pub(super) fn below(&mut self, limit: usize) -> usize {
        self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        ((self.0 >> 33) % limit as u64) as usize
    }

    fn literal(&mut self, arguments: usize) -> Literal {
        (self.below(4) == 0, self.below(PREDICATES), [self.below(arguments), self.below(arguments)])
    }

    fn literals(&mut self, most: usize, arguments: usize) -> Vec<Literal> {
        (0..self.below(most + 1)).map(|_| self.literal(arguments)).collect()
    }
}

fn term((is_negated, predicate, arguments): Literal) -> Toy {
    let [x, y] = arguments.map(|i| atom(["x", "y", "z", "a", "b", "c"][i]));
    let e = call(["P", "Q", "R"][predicate], [&x, &y]);
    if is_negated { not(&e) } else { e }
}

fn at((is_negated, predicate, arguments): Literal, values: [usize; VARIABLES]) -> Literal {
    (is_negated, predicate, arguments.map(|i| if i < CONSTANTS { i } else { values[i - CONSTANTS] }))
}

fn forward_closure(rules: &[(Vec<Literal>, Literal)], facts: &[Literal]) -> HashSet<Literal> {
    let mut known: HashSet<_> = facts.iter().copied().collect();
    loop {
        let before = known.len();
        for (premises, conclusion) in rules {
            for i in 0..CONSTANTS.pow(VARIABLES as u32) {
                let values = [i % CONSTANTS, i / CONSTANTS % CONSTANTS, i / CONSTANTS / CONSTANTS];
                if premises.iter().all(|&premise| known.contains(&at(premise, values))) {
                    known.insert(at(*conclusion, values));
                }
            }
        }
        if known.len() == before {
            return known;
        }
    }
}

#[test]
fn answers_agree_with_forward_chaining_on_random_rules() {
    let mut random = Random(1);
    let mut counts = [0; 3];
    for _ in 0..400 {
        let rules: Vec<_> = (0..1 + random.below(5))
            .map(|_| (random.literals(3, CONSTANTS + VARIABLES), random.literal(CONSTANTS + VARIABLES)))
            .collect();
        let facts = random.literals(4, CONSTANTS);
        let known = forward_closure(&rules, &facts);
        let variables = ["a", "b", "c"].map(atom).to_vec();
        let as_rules = rules.iter().map(|(premises, conclusion)| Rule {
            variables: variables.clone(),
            premises: premises.iter().copied().map(term).collect(),
            conclusion: term(*conclusion),
        });
        let engine = BackwardChaining::new(as_rules.collect(), Some(atom("Not")))
            .with_limits(Limits { steps: 1_000_000 });
        let session = engine.assume(&facts.iter().copied().map(term).collect::<Vec<_>>());
        for i in 0..2 * PREDICATES * CONSTANTS * CONSTANTS {
            let (is_negated, i) = (i % 2 == 1, i / 2);
            let (predicate, i) = (i % PREDICATES, i / PREDICATES);
            let query = (is_negated, predicate, [i % CONSTANTS, i / CONSTANTS]);
            let opposite = (!is_negated, predicate, query.2);
            let expected = match (known.contains(&query), known.contains(&opposite)) {
                (true, _) => True,
                (false, true) => False,
                (false, false) => Unknown,
            };
            assert_eq!(session.ask(&term(query)), expected);
            counts[expected as usize] += 1;
        }
    }
    assert!(counts.iter().all(|&count| count > 1_000), "{counts:?}");
}

fn endless_rules(random: &mut Random) -> Vec<Rule<Toy>> {
    let deeper = |(is_negated, predicate, arguments): Literal| {
        let [x, y] = arguments.map(|i| call("f", [&atom(["x", "y", "z", "a", "b", "c"][i])]));
        let e = call(["P", "Q", "R"][predicate], [&x, &y]);
        if is_negated { not(&e) } else { e }
    };
    let variables = ["a", "b", "c"].map(atom).to_vec();
    (0..1 + random.below(5))
        .map(|_| {
            let mut premises: Vec<_> = random.literals(2, CONSTANTS + VARIABLES).into_iter().map(term).collect();
            let conclusion = random.literal(CONSTANTS + VARIABLES);
            premises.insert(random.below(premises.len() + 1), deeper(conclusion));
            Rule { variables: variables.clone(), premises, conclusion: term(conclusion) }
        })
        .collect()
}

#[test]
fn backward_chaining_answers_whatever_a_lookup_answers_with_any_rules() {
    let mut random = Random(2);
    let mut counts = [0; 3];
    for _ in 0..200 {
        let rules = endless_rules(&mut random);
        let facts: Vec<_> = random.literals(6, CONSTANTS).into_iter().map(term).collect();
        let negation = Some(atom("Not"));
        let lookup = Lookup::new(negation.clone()).assume(&facts);
        let another = term(random.literal(CONSTANTS));
        let queries: Vec<_> = facts.iter().cloned().chain(facts.iter().map(not)).chain([another]).collect();
        for steps in [4, 5, 50, 2_000] {
            let engine = BackwardChaining::new(rules.clone(), negation.clone()).with_limits(Limits { steps });
            let session = engine.assume(&facts);
            for query in &queries {
                let expected = lookup.ask(query);
                let found = session.ask(query);
                let is_as_much = expected == Unknown || found == expected || (expected == False && found == True);
                assert!(is_as_much, "{expected:?} {found:?}");
                counts[expected as usize] += 1;
            }
        }
    }
    assert!(counts.iter().all(|&count| count > 100), "{counts:?}");
}
