use std::collections::VecDeque;
use std::iter::once;

use crate::backward_chaining::{Facts, Rules};
use crate::hashed::{HashMap, HashSet};
use crate::terms::{Id, Terms};
use crate::unification::{OutOfSteps, Steps, Substitution};
use crate::Term;

struct Goal {
    term: Id,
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

pub(crate) struct Search<'s, 't, T: Term> {
    terms: &'s mut Terms<'t, T>,
    rules: &'s Rules,
    facts: &'s Facts,
    steps: &'s mut Steps,
    goals: Vec<Goal>,
    goal_for: HashMap<Id, usize>,
    answered: HashSet<(usize, Id)>,
    derivations: Vec<Derivation>,
    tasks: VecDeque<Task>,
}

impl<'s, 't, T: Term> Search<'s, 't, T> {
    pub(crate) fn new(terms: &'s mut Terms<'t, T>, rules: &'s Rules, facts: &'s Facts, steps: &'s mut Steps) -> Self {
        Search {
            terms,
            rules,
            facts,
            steps,
            goals: Vec::new(),
            goal_for: HashMap::default(),
            answered: HashSet::default(),
            derivations: Vec::new(),
            tasks: VecDeque::new(),
        }
    }

    pub(crate) fn derives(mut self, query: Id) -> Result<bool, OutOfSteps> {
        let root = self.goal(query);
        while !self.goals[root].is_settled {
            let Some(task) = self.tasks.pop_front() else {
                return Ok(false);
            };
            let done = match task {
                Task::Open { goal } => self.open(goal),
                Task::Resume { derivation, answer } => self.resume(derivation, answer),
            };
            if !self.goals[root].is_settled {
                done?;
            }
        }
        Ok(true)
    }

    fn goal(&mut self, term: Id) -> usize {
        let goal = self.goals.len();
        self.goals.push(Goal { term, answers: Vec::new(), waiting: Vec::new(), is_settled: false });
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
                if Substitution::default().unify(self.terms, term, fact, self.steps)? {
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
            if substitution.unify(self.terms, rule.conclusion, term, self.steps)? {
                let parts = once(rule.conclusion).chain(rule.premises.iter().copied());
                let parts = substitution.instantiate(self.terms, parts, self.steps)?;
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
        if substitution.unify(self.terms, premises[0], answer, self.steps)? {
            let parts = once(*conclusion).chain(premises[1..].iter().copied());
            let parts = substitution.instantiate(self.terms, parts, self.steps)?;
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
        let premise = Substitution::default().instantiate(self.terms, once(premise), self.steps)?[0];
        let awaited = match self.goal_for.get(&premise) {
            Some(&awaited) => awaited,
            None => self.goal(premise),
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
