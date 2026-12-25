use std::collections::HashSet;

use super::toy::{atom, call, not, Toy};
use crate::Answer::{False, True, Unknown};
use crate::{BackwardChaining, Engine, Limits, Rule};

const CONSTANTS: usize = 3;
const VARIABLES: usize = 3;
const PREDICATES: usize = 3;

type Literal = (bool, usize, [usize; 2]);

struct Random(u64);

impl Random {
    fn below(&mut self, limit: usize) -> usize {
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
            .with_limits(Limits { depth: 1_000, steps: 1_000_000 });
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
