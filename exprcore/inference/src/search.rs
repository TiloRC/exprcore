use std::collections::{HashMap, HashSet, VecDeque};
use std::iter::once;

use crate::backward_chaining::{Facts, Limits, Rules};
use crate::terms::{Id, Terms};
use crate::unification::{OutOfSteps, Steps, Substitution};

struct Goal {
    term: Id,
    depth: usize,
    answers: Vec<Id>,
    waiting: Vec<usize>,
    is_settled: bool,
}

struct Derivation {
    goal: usize,
    conclusion: Id,
    premises: Vec<Id>,
}

enum Task {
    Open { goal: usize },
    Resume { derivation: usize, answer: Id },
}

pub(crate) struct Search<'s, 't, T> {
    terms: &'s mut Terms<'t, T>,
    rules: &'s Rules,
    facts: &'s Facts,
    depth_limit: usize,
    steps: Steps,
    goals: Vec<Goal>,
    goal_for: HashMap<Id, usize>,
    answered: HashSet<(usize, Id)>,
    derivations: Vec<Derivation>,
    tasks: VecDeque<Task>,
}

impl<'s, 't, T> Search<'s, 't, T> {
    pub(crate) fn new(terms: &'s mut Terms<'t, T>, rules: &'s Rules, facts: &'s Facts, limits: Limits) -> Self {
        Search {
            terms,
            rules,
            facts,
            depth_limit: limits.depth,
            steps: Steps::new(limits.steps),
            goals: Vec::new(),
            goal_for: HashMap::new(),
            answered: HashSet::new(),
            derivations: Vec::new(),
            tasks: VecDeque::new(),
        }
    }

    pub(crate) fn derives(mut self, query: Id) -> bool {
        let root = self.goal(query, 0);
        while !self.goals[root].is_settled {
            let Some(task) = self.tasks.pop_front() else {
                return false;
            };
            let done = match task {
                Task::Open { goal } => self.open(goal),
                Task::Resume { derivation, answer } => self.resume(derivation, answer),
            };
            if done.is_err() {
                break;
            }
        }
        self.goals[root].is_settled
    }

    fn goal(&mut self, term: Id, depth: usize) -> usize {
        let goal = self.goals.len();
        self.goals.push(Goal { term, depth, answers: Vec::new(), waiting: Vec::new(), is_settled: false });
        self.goal_for.insert(term, goal);
        self.tasks.push_back(Task::Open { goal });
        goal
    }

    fn open(&mut self, goal: usize) -> Result<(), OutOfSteps> {
        self.steps.take()?;
        let (rules, facts, term) = (self.rules, self.facts, self.goals[goal].term);
        if facts.known.contains(&term) {
            return self.answer(goal, term);
        }
        if !self.terms.is_ground(term) {
            for position in facts.index.may_unify(self.terms, term) {
                let fact = facts.facts[position];
                if Substitution::default().unify(self.terms, term, fact, &mut self.steps)? {
                    self.answer(goal, fact)?;
                }
            }
        }
        for position in rules.by_conclusion.may_unify(self.terms, term) {
            if self.goals[goal].is_settled {
                break;
            }
            let rule = &rules.rules[position];
            let mut substitution = Substitution::default();
            if substitution.unify(self.terms, rule.conclusion, term, &mut self.steps)? {
                let parts = once(rule.conclusion).chain(rule.premises.iter().copied());
                let parts = substitution.instantiate(self.terms, parts, &mut self.steps)?;
                self.advance(goal, parts)?;
            }
        }
        Ok(())
    }

    fn resume(&mut self, derivation: usize, answer: Id) -> Result<(), OutOfSteps> {
        let Derivation { goal, conclusion, premises } = &self.derivations[derivation];
        let goal = *goal;
        if self.goals[goal].is_settled {
            return Ok(());
        }
        let mut substitution = Substitution::default();
        if substitution.unify(self.terms, premises[0], answer, &mut self.steps)? {
            let parts = once(*conclusion).chain(premises[1..].iter().copied());
            let parts = substitution.instantiate(self.terms, parts, &mut self.steps)?;
            self.advance(goal, parts)?;
        }
        Ok(())
    }

    fn advance(&mut self, goal: usize, mut parts: Vec<Id>) -> Result<(), OutOfSteps> {
        let premises = parts.split_off(1);
        let conclusion = parts[0];
        let Some(&premise) = premises.first() else {
            return self.answer(goal, conclusion);
        };
        let premise = Substitution::default().instantiate(self.terms, once(premise), &mut self.steps)?[0];
        let depth = self.goals[goal].depth + 1;
        let awaited = match self.goal_for.get(&premise) {
            Some(&awaited) => awaited,
            None if depth > self.depth_limit => return Ok(()),
            None => self.goal(premise, depth),
        };
        let derivation = self.derivations.len();
        self.derivations.push(Derivation { goal, conclusion, premises });
        self.goals[awaited].waiting.push(derivation);
        for &answer in &self.goals[awaited].answers {
            self.steps.take()?;
            self.tasks.push_back(Task::Resume { derivation, answer });
        }
        Ok(())
    }

    fn answer(&mut self, goal: usize, answer: Id) -> Result<(), OutOfSteps> {
        if !self.answered.insert((goal, answer)) {
            return Ok(());
        }
        let goal = &mut self.goals[goal];
        goal.answers.push(answer);
        goal.is_settled |= answer == goal.term;
        for &derivation in &goal.waiting {
            self.steps.take()?;
            self.tasks.push_back(Task::Resume { derivation, answer });
        }
        Ok(())
    }
}
