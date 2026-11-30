//! normalise: bottom-up, number evaluation, then the laws and steps of each head.


use pyo3::exceptions::{PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyList, PyTuple};

use crate::expr::{apply_checked, expr_eq, expr_repr, fits_kinds, same, Expr, Node};
use crate::functions::{domain_of_app, DomainOf};
use crate::globals::{evaluate_fn, g};
use crate::order::sort_exprs;
use crate::props::{plan_of, Plan, PlanStep};
use std::sync::Arc;
use crate::util::repr_of;

pyo3::create_exception!(exprcore, _RawResult, pyo3::exceptions::PyException);

fn attr_error(item: &Bound<'_, PyAny>, attr: &str) -> PyResult<PyErr> {
    Ok(crate::util::missing_attr(item, attr))
}

pub struct Ctx<'py> {
    pub py: Python<'py>,
    pub known: Option<Bound<'py, PyAny>>,
    memo: crate::util::PtrMap<(Py<Expr>, Py<Expr>)>,
    level: usize,
    pub raw_top: Option<Py<PyAny>>,
    pub has_value_callback: Option<Py<PyAny>>,
    has_value_memo: crate::util::PtrMap<(Py<Expr>, bool)>,
    /// Nodes normalised so far: every 4096th looks for a pending signal (C3-30).
    ticks: u32,
}

fn key(e: &Py<Expr>) -> usize {
    e.as_ptr() as usize
}

impl<'py> Ctx<'py> {
    pub fn new(py: Python<'py>, known: Option<Bound<'py, PyAny>>) -> Self {
        Ctx { py, known, memo: Default::default(), level: 0, raw_top: None, has_value_callback: None, has_value_memo: Default::default(), ticks: 0 }
    }

    pub fn norm(&mut self, e: &Py<Expr>) -> PyResult<Py<Expr>> {
        crate::stack_guard!(self.norm(e));
        let x = e.get();
        let (head, args) = match &x.node {
            Node::App(h, a) => (h, a),
            _ => return Ok(e.clone_ref(self.py)),
        };
        if let Some((_, r)) = self.memo.get(&key(e)) {
            return Ok(r.clone_ref(self.py));
        }
        self.ticks = self.ticks.wrapping_add(1);
        if self.ticks & 4095 == 0 {
            // A long normalisation stays interruptible, as the reference's Python code is.
            self.py.check_signals()?;
        }
        let before = crate::util::impure_count();
        self.level += 1;
        let result = if x.is_lambda() {
            Ok(e.clone_ref(self.py))
        } else {
            let new_head = if head.get().is_lambda() || head.get().is_atom() {
                head.clone_ref(self.py)
            } else {
                self.norm(head)?
            };
            let mut new_args = Vec::with_capacity(args.len());
            let mut raw: Option<Vec<Py<PyAny>>> = None;
            for a in args.iter() {
                match self.norm(a) {
                    Ok(r) => {
                        if let Some(rv) = raw.as_mut() {
                            rv.push(r.clone_ref(self.py).into_any());
                        }
                        new_args.push(r);
                    }
                    Err(err) if err.is_instance_of::<_RawResult>(self.py) => {
                        // An argument normalised to something that is not an expression.
                        let value = err.value(self.py).getattr("args")?.get_item(0)?.unbind();
                        let mut rv: Vec<Py<PyAny>> = new_args.iter().map(|x| x.clone_ref(self.py).into_any()).collect();
                        rv.push(value);
                        raw = Some(rv);
                    }
                    Err(err) => return Err(err),
                }
            }
            if let Some(rv) = raw {
                self.simplify_raw(e, new_head, rv)
            } else {
                self.simplify(e, new_head, new_args)
            }
        };
        self.level -= 1;
        let result = result?;
        if crate::util::impure_count() == before {
            self.memo.insert(key(e), (e.clone_ref(self.py), result.clone_ref(self.py)));
        }
        Ok(result)
    }

    /// Arguments of which some normalised to values that are not expressions: the reference carries
    /// them on. A flat head looks at each (is_atom), number evaluation reads them in order
    /// (is_literal), sorting compares them, and building the result converts what is left.
    fn simplify_raw(&mut self, original: &Py<Expr>, head: Py<Expr>, items: Vec<Py<PyAny>>) -> PyResult<Py<Expr>> {
        let py = self.py;
        let h = head.get();
        let plan = h.func().map(|i| plan_of(py, i));
        if let Some(p) = &plan {
            if p.flat {
                for a in &items {
                    let a = a.bind(py);
                    if a.cast::<Expr>().is_err() {
                        return Err(attr_error(a, "is_atom")?);
                    }
                }
            }
        }
        if h.is_constant() && !items.is_empty() {
            let list = PyList::new(py, items.iter().map(|a| a.bind(py)))?;
            let r = evaluate_fn(py)?.call1((head.bind(py), list))?;
            if !r.is_none() {
                return Ok(r.cast_into::<Expr>()?.unbind());
            }
        }
        let plan = match plan {
            Some(p) => p,
            None => return apply_checked(head.bind(py), items.iter().map(|a| a.bind(py).clone()), items.len()),
        };
        let n = items.len();
        let mut state = State::list(items);
        if !(plan.flat || n == 2) {
            if plan.unordered {
                state.sort(py)?;
            }
            return self.finish(original, &head, &plan, state);
        }
        if plan.steps.iter().all(|s| s.is_none()) && crate::props::no_steps_can_appear() {
            if plan.unordered {
                state.sort(py)?;
            }
            check_seen_hashable(py, &state.items)?;
            if plan.unordered {
                state.sort(py)?;
            }
            return self.finish(original, &head, &plan, state);
        }
        let state = self.run_steps(&head, &plan, state)?;
        self.finish(original, &head, &plan, state)
    }

    fn rebuild(&self, original: &Py<Expr>, head: Py<Expr>, args: Vec<Py<Expr>>) -> PyResult<Py<Expr>> {
        let o = original.get();
        if let Node::App(oh, oa) = &o.node {
            if oh.is(&head) && oa.len() == args.len() && oa.iter().zip(args.iter()).all(|(a, b)| a.is(b)) {
                return Ok(original.clone_ref(self.py));
            }
        }
        // An argument may have become an expression of another kind (a step can return
        // anything): the head is called again, as in the reference, and says so.
        crate::expr::app_kinds_checked(self.py, head, args)
    }

    fn simplify(&mut self, original: &Py<Expr>, head: Py<Expr>, args: Vec<Py<Expr>>) -> PyResult<Py<Expr>> {
        let py = self.py;
        let h = head.get();
        if h.is_constant() && !args.is_empty() && args.iter().all(|a| a.get().is_literal()) {
            let list = PyList::new(py, args.iter().map(|a| a.bind(py)))?;
            let r = evaluate_fn(py)?.call1((head.bind(py), list))?;
            if !r.is_none() {
                return Ok(r.cast_into::<Expr>()?.unbind());
            }
        }
        let info = match h.func() {
            Some(i) => i,
            None => return self.rebuild(original, head, args),
        };
        let plan = plan_of(py, info);
        let n = args.len();
        if !(plan.flat || n == 2) {
            let mut args = args;
            if plan.unordered {
                sort_exprs(py, &mut args)?;
            }
            return self.rebuild(original, head, args);
        }
        let mut args = args;
        if plan.flat {
            if args.iter().any(|a| a.get().head().map(|ah| same(ah.get(), h)).unwrap_or(false)) {
                let mut flat = Vec::with_capacity(args.len() * 2);
                for a in &args {
                    match &a.get().node {
                        Node::App(ah, aa) if same(ah.get(), h) => flat.extend(aa.iter().map(|x| x.clone_ref(py))),
                        _ => flat.push(a.clone_ref(py)),
                    }
                }
                args = flat;
            }
        }
        if plan.steps.iter().all(|s| s.is_none()) && crate::props::no_steps_can_appear() {
            if plan.unordered {
                sort_exprs(py, &mut args)?;
            }
            if args.iter().any(|a| a.get().unhashable) {
                return Err(PyTypeError::new_err("cannot use 'tuple' as a set element (unhashable literal in expression)"));
            }
            if plan.unordered {
                sort_exprs(py, &mut args)?;
            }
            return self.finish(original, &head, &plan, State::from_exprs(py, args));
        }
        let state = self.run_steps(&head, &plan, State::from_exprs(py, args))?;
        self.finish(original, &head, &plan, state)
    }

    fn finish(&mut self, original: &Py<Expr>, head: &Py<Expr>, plan: &Plan, state: State) -> PyResult<Py<Expr>> {
        let py = self.py;
        match state.items.len() {
            0 => {
                if let Some(id) = &plan.identity {
                    return Ok(id.clone_ref(py));
                }
                apply_checked(head.bind(py), std::iter::empty(), 0)
            }
            1 => {
                let item = state.items[0].bind(py);
                match item.cast::<Expr>() {
                    Ok(e) => Ok(e.clone().unbind()),
                    Err(_) => {
                        // The one argument is returned as it is, even when a step made it a value
                        // that is not an expression; whoever looks at it next fails.
                        if self.level == 1 {
                            self.raw_top = Some(item.clone().unbind());
                            return Ok(original.clone_ref(py));
                        }
                        Err(_RawResult::new_err((item.clone().unbind(),)))
                    }
                }
            }
            n => {
                // (apply_property_steps does not flatten its result, so it does not look.)
                if plan.flat && self.has_value_callback.is_none() {
                    for i in &state.items {
                        let i = i.bind(py);
                        if i.cast::<Expr>().is_err() {
                            return Err(crate::util::missing_attr(i, "is_atom"));
                        }
                    }
                }
                if state.items.iter().all(|i| i.bind(py).cast::<Expr>().is_ok()) {
                    let exprs: Vec<Py<Expr>> =
                        state.items.iter().map(|i| i.bind(py).cast::<Expr>().unwrap().clone().unbind()).collect();
                    if fits_kinds(head.get(), &exprs) {
                        return self.rebuild(original, head.clone_ref(py), exprs);
                    }
                }
                apply_checked(head.bind(py), state.items.iter().map(|i| i.bind(py).clone()), n)
            }
        }
    }

    fn run_steps(&mut self, head: &Py<Expr>, plan: &Arc<Plan>, state: State) -> PyResult<State> {
        // The reference's schedule: sort, then rounds of steps. A round changed the arguments when
        // its end differs (==) from its start; after such a round the arguments are sorted and
        // must not repeat; after the last round they are sorted once more. Steps are looked up as
        // they run, so a step registered meanwhile takes part.
        let py = self.py;
        let info = head.get().func().unwrap();
        let mut state = state;
        if plan.unordered {
            state.sort(py)?;
        }
        // The states seen so far, as the reference keeps them: a set of tuples.
        let first = state.key(py)?;
        let mut seen: Vec<(u64, Vec<Py<PyAny>>)> = vec![(seen_hash(py, &first)?, first)];
        loop {
            // The list a round starts from is the one the first step is given.
            // A step may declare properties while it runs: look the plan up again only then.
            let mut epoch = crate::props::EPOCH.load(std::sync::atomic::Ordering::SeqCst);
            let mut current = if epoch == plan.epoch { plan.clone() } else { plan_of(py, info) };
            // Only the user's steps can see that list; with built-in steps alone it is made
            // when (if ever) a user step appears in the middle of the round.
            if current.has_user {
                state.materialise(py)?;
            }
            let mut start = state.clone_ref(py);
            let mut changed = false;
            let mut i = 0;
            loop {
                let now = crate::props::EPOCH.load(std::sync::atomic::Ordering::SeqCst);
                if now != epoch {
                    epoch = now;
                    current = plan_of(py, info);
                    if current.has_user && !changed && start.raw.is_none() {
                        state.materialise(py)?;
                        start = state.clone_ref(py);
                    }
                }
                if i >= current.steps.len() {
                    break;
                }
                if let Some(step) = &current.steps[i] {
                    if let Some(new) = self.apply_step(head, plan, step, &mut state)? {
                        state = new;
                        changed = true;
                    }
                }
                i += 1;
            }
            if start.equals(py, &state)? {
                if plan.unordered {
                    state.sort(py)?;
                }
                return Ok(state);
            }
            if plan.unordered {
                state.sort(py)?;
            }
            let key = state.key(py)?;
            let h = seen_hash(py, &key)?;
            for (sh, s) in &seen {
                if *sh == h && items_eq(py, s, &key)? {
                    return Err(PyRuntimeError::new_err(format!(
                        "the steps for {} never stop changing {}",
                        expr_repr(py, head.get())?,
                        state.repr(py)?
                    )));
                }
            }
            // Adding it hashes it once more.
            seen_hash(py, &key)?;
            seen.push((h, key));
        }
    }

    /// The new state, or None when the step's result is rejected.
    fn apply_step(&mut self, head: &Py<Expr>, plan: &Plan, step: &PlanStep, state: &mut State) -> PyResult<Option<State>> {
        let py = self.py;
        match step {
            PlanStep::Identity(id) => {
                // The reference removes the identity through its per-argument machinery.
                self.per_argument(plan, state, None, None, Some(id))
            }
            PlanStep::Absorbing(ab) => {
                let mut present = false;
                let mut others = Vec::new();
                for i in &state.items {
                    if py_eq_expr(py, i.bind(py), ab.get())? {
                        present = true;
                    } else {
                        others.push(i.clone_ref(py));
                    }
                }
                if !present {
                    // The reference hands back what it was given.
                    return Ok(None);
                }
                for o in &others {
                    if !self.item_has_value(o.bind(py))? {
                        return Ok(None);
                    }
                }
                Ok(Some(State::list(vec![ab.clone_ref(py).into_any()])))
            }
            PlanStep::Idempotent => self.per_argument(plan, state, None, None, None),
            PlanStep::User { func, per_argument, value } => {
                if *per_argument {
                    self.per_argument(plan, state, Some(func), value.as_ref(), None)
                } else {
                    self.whole_list(head, plan, func, value.as_ref(), state)
                }
            }
        }
    }

    fn per_argument(
        &mut self,
        plan: &Plan,
        state: &State,
        func: Option<&Py<PyAny>>,
        value: Option<&Py<PyAny>>,
        identity: Option<&Py<Expr>>,
    ) -> PyResult<Option<State>> {
        let py = self.py;
        if func.is_none() {
            if let Some(id) = identity {
                // Without the identity among them (and with equality that runs no Python code)
                // nothing changes: no need to group.
                if id.get().plain {
                    let mut all_plain = true;
                    let mut found = false;
                    for i in &state.items {
                        match i.bind(py).cast::<Expr>() {
                            Ok(e) if e.get().plain => {
                                if e.get().hash == id.get().hash && expr_eq(py, e.get(), id.get())? {
                                    found = true;
                                    break;
                                }
                            }
                            _ => {
                                all_plain = false;
                                break;
                            }
                        }
                    }
                    if all_plain && !found {
                        return Ok(Some(State::list(state.items.iter().map(|i| i.clone_ref(py)).collect())));
                    }
                }
            }
        }
        // Groups: (representative, copies).
        let mut groups: Vec<(Py<PyAny>, usize)> = Vec::new();
        if plan.unordered {
            // Groups found by hash first, then by equality, in order of first appearance.
            let mut index = crate::util::HashIndex::with_capacity_and_hasher(state.items.len(), Default::default());
            let mut next: Vec<usize> = Vec::with_capacity(state.items.len());
            let mut unhashed: Vec<usize> = Vec::new();
            'outer: for i in &state.items {
                let ib = i.bind(py);
                let h = match ib.cast::<Expr>() {
                    Ok(e) if !e.get().unhashable => Some(e.get().hash),
                    _ => None,
                };
                match h {
                    Some(h) => {
                        let mut gi = index.get(&h).map(|v| v.0).unwrap_or(usize::MAX);
                        while gi != usize::MAX {
                            if py_eq(py, groups[gi].0.bind(py), ib)? {
                                groups[gi].1 += 1;
                                continue 'outer;
                            }
                            gi = next[gi];
                        }
                    }
                    None => {
                        for &gi in &unhashed {
                            if py_eq(py, groups[gi].0.bind(py), ib)? {
                                groups[gi].1 += 1;
                                continue 'outer;
                            }
                        }
                        // Compare with every group, as equality may not follow the hash.
                        for gi in 0..groups.len() {
                            if py_eq(py, groups[gi].0.bind(py), ib)? {
                                groups[gi].1 += 1;
                                continue 'outer;
                            }
                        }
                    }
                }
                groups.push((i.clone_ref(py), 1));
                let g = groups.len() - 1;
                match h {
                    Some(h) => crate::util::chain_push(&mut index, &mut next, h, g),
                    None => {
                        next.push(usize::MAX);
                        unhashed.push(g);
                    }
                }
            }
        } else {
            for i in &state.items {
                if let Some(last) = groups.last_mut() {
                    if py_eq(py, last.0.bind(py), i.bind(py))? {
                        last.1 += 1;
                        continue;
                    }
                }
                groups.push((i.clone_ref(py), 1));
            }
        }
        let mut out = Vec::with_capacity(state.items.len());
        let mut counts_changed = false;
        let mut rebuilt: Vec<(Py<PyAny>, usize)> = Vec::with_capacity(groups.len());
        for (arg, copies) in groups {
            let mut zero = false;
            let new_count: usize = match func {
                None if identity.is_some() => {
                    if py_eq_expr(py, arg.bind(py), identity.unwrap().get())? {
                        zero = true;
                        0
                    } else {
                        copies
                    }
                }
                None => copies.min(1),
                Some(f) => {
                    crate::util::note_impure();
                    let r = match value {
                        None => f.bind(py).call1((arg.bind(py), copies))?,
                        Some(v) => f.bind(py).call1((arg.bind(py), copies, v.bind(py)))?,
                    };
                    zero = r.is_instance_of::<pyo3::types::PyInt>() && r.eq(0)?;
                    match r.extract::<i64>() {
                        Ok(k) if r.is_exact_instance_of::<pyo3::types::PyInt>() && k < (1 << 24) => k.max(0) as usize,
                        _ => {
                            // Do what [arg] * r does, errors included.
                            let l = PyList::new(py, [arg.bind(py)])?;
                            let m = l.as_any().mul(&r)?;
                            m.len()?
                        }
                    }
                }
            };
            // Only an argument given no copies at all is held back when it may have no value.
            let keep = if new_count == 0 && zero && !self.item_has_value(arg.bind(py))? { copies } else { new_count };
            counts_changed |= keep != copies;
            rebuilt.push((arg, keep));
        }
        if !counts_changed {
            // A copy of the arguments as they were.
            return Ok(Some(State::list(state.items.iter().map(|i| i.clone_ref(py)).collect())));
        }
        for (arg, keep) in rebuilt {
            for _ in 0..keep {
                out.push(arg.clone_ref(py));
            }
        }
        Ok(Some(State::list(out)))
    }

    fn whole_list(
        &mut self,
        head: &Py<Expr>,
        plan: &Plan,
        func: &Py<PyAny>,
        value: Option<&Py<PyAny>>,
        state: &mut State,
    ) -> PyResult<Option<State>> {
        let py = self.py;
        state.materialise(py)?;
        let arg = state.object(py)?;
        crate::util::note_impure();
        let f = func.bind(py);
        let r = match value {
            None => f.call1((head.bind(py), arg))?,
            Some(v) => f.call1((head.bind(py), arg, v.bind(py)))?,
        };
        let mut items = Vec::new();
        for item in r.try_iter()? {
            items.push(item?.unbind());
        }
        if plan.flat {
            let h = head.get();
            // Only what the step added is looked at: an argument it was given passes as it is.
            let given = |me: &Self, i: &Py<PyAny>| -> PyResult<bool> {
                for o in &state.items {
                    if py_eq(me.py, i.bind(me.py), o.bind(me.py))? {
                        return Ok(true);
                    }
                }
                Ok(false)
            };
            for i in &items {
                if i.bind(py).cast::<Expr>().is_err() {
                    if given(self, i)? {
                        continue;
                    }
                    // The reference has made a set of the result by then (C3-25).
                    pyo3::types::PySet::new(py, items.iter().map(|i| i.bind(py)))?;
                    return Err(attr_error(i.bind(py), "is_atom")?);
                }
                if let Ok(e) = i.bind(py).cast::<Expr>() {
                    if let Some(eh) = e.get().head() {
                        if expr_eq(py, eh.get(), h)? && !given(self, i)? {
                            pyo3::types::PySet::new(py, items.iter().map(|i| i.bind(py)))?;
                            let hr = expr_repr(py, h)?;
                            let er = expr_repr(py, e.get())?;
                            let fname = f.getattr("__name__").and_then(|n| Ok(n.to_string())).unwrap_or_else(|_| repr_of(f).unwrap_or_default());
                            return Err(PyValueError::new_err(format!(
                                "the step {} put {} among the arguments of {}: {} is associative, so the step has to put the arguments of {} there instead",
                                fname, er, hr, hr, er
                            )));
                        }
                    }
                }
            }
        }
        // The result is iterated once more to find the arguments that vanish; an iterator was used
        // up by the check above on a flat head.
        let used_up = match r.try_iter() {
            Ok(it) => it.is(&r),
            Err(_) => false,
        };
        let seen_items: &[Py<PyAny>] = if plan.flat && used_up { &[] } else { &items };
        // The list the step was given may have been changed in place.
        state.reread(py)?;
        // Arguments that vanish must have a value. The reference takes set(old) - set(new): with
        // values that are not expressions (or unhashable ones) a Python set does exactly that, in
        // the set's order; with expressions only, the old order is kept.
        let pure = |v: &[Py<PyAny>]| v.iter().all(|i| matches!(i.bind(py).cast::<Expr>(), Ok(e) if !e.get().unhashable));
        if !(pure(&state.items) && pure(seen_items)) {
            let old_set = pyo3::types::PySet::new(py, state.items.iter().map(|i| i.bind(py)))?;
            let new_set = pyo3::types::PySet::new(py, seen_items.iter().map(|i| i.bind(py)))?;
            let vanished = old_set.as_any().sub(new_set.as_any())?;
            for old in vanished.try_iter()? {
                let old = old?;
                if !self.item_has_value(&old)? {
                    return Ok(None);
                }
            }
            if r.is_exact_instance_of::<PyList>() {
                return Ok(Some(State { items, raw: Some(r.unbind()) }));
            }
            return Ok(Some(State { items: if used_up { vec![] } else { items }, raw: Some(r.unbind()) }));
        }
        let mut index = crate::util::HashIndex::with_capacity_and_hasher(seen_items.len(), Default::default());
        let mut next: Vec<usize> = Vec::with_capacity(seen_items.len());
        let mut all_hashed = true;
        for (k, i) in seen_items.iter().enumerate() {
            match i.bind(py).cast::<Expr>() {
                Ok(e) if !e.get().unhashable => crate::util::chain_push(&mut index, &mut next, e.get().hash, k),
                _ => {
                    next.push(usize::MAX);
                    all_hashed = false
                }
            }
        }
        for old in &state.items {
            let ob = old.bind(py);
            let mut found = false;
            let hashed = match ob.cast::<Expr>() {
                Ok(e) if !e.get().unhashable && all_hashed => Some(e.get().hash),
                _ => None,
            };
            match hashed {
                Some(h) => {
                    let mut k = index.get(&h).map(|v| v.0).unwrap_or(usize::MAX);
                    while k != usize::MAX {
                        if py_eq(py, ob, seen_items[k].bind(py))? {
                            found = true;
                            break;
                        }
                        k = next[k];
                    }
                }
                None => {
                    for i in seen_items {
                        if py_eq(py, ob, i.bind(py))? {
                            found = true;
                            break;
                        }
                    }
                }
            }
            if !found && !self.item_has_value(old.bind(py))? {
                return Ok(None);
            }
        }
        if r.is_exact_instance_of::<PyList>() {
            return Ok(Some(State { items, raw: Some(r.unbind()) }));
        }
        // Anything else is kept as it is; an iterator has been used up by the checks above.
        Ok(Some(State { items: if used_up { vec![] } else { items }, raw: Some(r.unbind()) }))
    }


    fn item_has_value(&mut self, item: &Bound<'py, PyAny>) -> PyResult<bool> {
        if let Some(cb) = &self.has_value_callback {
            crate::util::note_impure();
            return cb.bind(self.py).call1((item,))?.is_truthy();
        }
        match item.cast::<Expr>() {
            Ok(e) => self.has_value(&e.clone().unbind()),
            // As the reference: a symbol or a literal has a value (probe p49; what it reads
            // after is_literal is not known, so a value that is neither has none).
            Err(_) => {
                if item.getattr("is_symbol")?.is_truthy()? {
                    return Ok(true);
                }
                Ok(item.getattr("is_literal")?.is_truthy()?)
            }
        }
    }

    /// Whether the expression has a value, asking known about normalised domains.
    pub fn has_value(&mut self, e: &Py<Expr>) -> PyResult<bool> {
        crate::stack_guard!(self.has_value(e));
        let x = e.get();
        let args = match &x.node {
            Node::App(_, a) => a,
            _ => return Ok(true),
        };
        if let Some((_, v)) = self.has_value_memo.get(&key(e)) {
            return Ok(*v);
        }
        let before = crate::util::impure_count();
        let r = self.has_value_inner(x, args)?;
        if crate::util::impure_count() == before {
            self.has_value_memo.insert(key(e), (e.clone_ref(self.py), r));
        }
        Ok(r)
    }

    fn has_value_inner(&mut self, x: &Expr, args: &[Py<Expr>]) -> PyResult<bool> {
        let py = self.py;
        match x.head_func() {
            None => return Ok(false),
            Some(f) if f.domain.is_none() => return Ok(false),
            _ => {}
        }
        for a in args {
            if !self.has_value(a)? {
                return Ok(false);
            }
        }
        match domain_of_app(py, x)? {
            None | Some(DomainOf::NoDomain) => Ok(false),
            Some(DomainOf::True) => Ok(true),
            Some(DomainOf::Expr(d)) => {
                let nd = match self.norm(&d) {
                    Err(err) if err.is_instance_of::<_RawResult>(py) => {
                        let v = err.value(py).getattr("args")?.get_item(0)?;
                        return Err(attr_error(&v, "is_atom")?);
                    }
                    other => other?,
                };
                if nd.is(&g().true_) {
                    return Ok(true);
                }
                self.ask_known(&nd)
            }
        }
    }

    pub fn ask_known(&self, cond: &Py<Expr>) -> PyResult<bool> {
        match &self.known {
            None => Ok(false),
            Some(k) => {
                crate::util::note_impure();
                let r = k.call1((cond.bind(self.py),))?;
                Ok(r.is(&pyo3::types::PyBool::new(self.py, true).to_owned()))
            }
        }
    }
}

fn flatten_into(py: Python<'_>, h: &Expr, args: &[Py<Expr>], out: &mut Vec<Py<Expr>>) {
    crate::stack_guard_plain!(flatten_into(py, h, args, out));
    for a in args {
        let ax = a.get();
        if let Node::App(ah, aa) = &ax.node {
            if same(ah.get(), h) {
                flatten_into(py, h, aa, out);
                continue;
            }
        }
        out.push(a.clone_ref(py));
    }
}

/// hash(tuple(items)) as a set of states needs it: expressions by their own hash, other values
/// by Python's (called as the reference's set calls it); unhashable ones fail as there.
fn seen_hash(py: Python<'_>, items: &[Py<PyAny>]) -> PyResult<u64> {
    let mut h: u64 = 0x345678;
    for i in items {
        let i = i.bind(py);
        let v = match i.cast::<Expr>() {
            Ok(e) => {
                if e.get().unhashable {
                    return Err(PyTypeError::new_err("cannot use 'tuple' as a set element (unhashable literal in expression)"));
                }
                e.get().hash
            }
            Err(_) => match i.hash() {
                Ok(v) => v as u64,
                Err(err) if err.is_instance_of::<PyTypeError>(py) => {
                    let msg = err.value(py).str()?.to_string();
                    return Err(PyTypeError::new_err(format!("cannot use 'tuple' as a set element ({})", msg)));
                }
                Err(err) => return Err(err),
            },
        };
        h = crate::util::mix(h, v);
    }
    Ok(h)
}

/// The reference starts its step loop with a set holding the arguments as a tuple, even when
/// the head has no steps: unhashable arguments fail there.
fn check_seen_hashable(py: Python<'_>, items: &[Py<PyAny>]) -> PyResult<()> {
    for i in items {
        if let Ok(e) = i.bind(py).cast::<Expr>() {
            if e.get().unhashable {
                return Err(PyTypeError::new_err("cannot use 'tuple' as a set element (unhashable literal in expression)"));
            }
        } else {
            seen_hash(py, items)?;
            return Ok(());
        }
    }
    Ok(())
}

fn py_eq(py: Python<'_>, a: &Bound<'_, PyAny>, b: &Bound<'_, PyAny>) -> PyResult<bool> {
    if a.is(b) {
        return Ok(true);
    }
    match (a.cast::<Expr>(), b.cast::<Expr>()) {
        (Ok(x), Ok(y)) => expr_eq(py, x.get(), y.get()),
        _ => a.eq(b),
    }
}

fn py_eq_expr(py: Python<'_>, a: &Bound<'_, PyAny>, b: &Expr) -> PyResult<bool> {
    match a.cast::<Expr>() {
        Ok(x) => expr_eq(py, x.get(), b),
        Err(_) => Ok(false),
    }
}

/// The arguments between steps: a list unless a step returned another object, kept in `raw`.
pub struct State {
    pub items: Vec<Py<PyAny>>,
    pub raw: Option<Py<PyAny>>,
}

fn items_eq(py: Python<'_>, a: &[Py<PyAny>], b: &[Py<PyAny>]) -> PyResult<bool> {
    if a.len() != b.len() {
        return Ok(false);
    }
    for (x, y) in a.iter().zip(b.iter()) {
        if !py_eq(py, x.bind(py), y.bind(py))? {
            return Ok(false);
        }
    }
    Ok(true)
}

impl State {
    fn list(items: Vec<Py<PyAny>>) -> State {
        State { items, raw: None }
    }
    fn from_exprs(_py: Python<'_>, v: Vec<Py<Expr>>) -> State {
        State { items: v.into_iter().map(|e| e.into_any()).collect(), raw: None }
    }
    fn clone_ref(&self, py: Python<'_>) -> State {
        State { items: self.items.iter().map(|i| i.clone_ref(py)).collect(), raw: self.raw.as_ref().map(|r| r.clone_ref(py)) }
    }
    /// Give the state a Python object of its own (a list) if it has none.
    fn materialise(&mut self, py: Python<'_>) -> PyResult<()> {
        if self.raw.is_none() {
            self.raw = Some(PyList::new(py, self.items.iter().map(|i| i.bind(py)))?.into_any().unbind());
        }
        Ok(())
    }
    /// Read the items again from the state's list, which a step may have changed in place.
    fn reread(&mut self, py: Python<'_>) -> PyResult<()> {
        if let Some(r) = &self.raw {
            if let Ok(l) = r.bind(py).cast::<PyList>() {
                self.items = l.iter().map(|i| i.unbind()).collect();
            }
        }
        Ok(())
    }
    /// What a whole-list step is given.
    fn object<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        match &self.raw {
            Some(r) => Ok(r.bind(py).clone()),
            None => Ok(PyList::new(py, self.items.iter().map(|i| i.bind(py)))?.into_any()),
        }
    }
    /// tuple(state), as the reference remembers states.
    fn key(&mut self, py: Python<'_>) -> PyResult<Vec<Py<PyAny>>> {
        self.reread(py)?;
        Ok(self.items.iter().map(|i| i.clone_ref(py)).collect())
    }
    /// start == end, with Python's ==.
    fn equals(&self, py: Python<'_>, other: &State) -> PyResult<bool> {
        let plain_list = |s: &State| match &s.raw {
            None => true,
            Some(r) => r.bind(py).is_exact_instance_of::<PyList>(),
        };
        if let (Some(a), Some(b)) = (&self.raw, &other.raw) {
            if a.is(b) {
                return Ok(true);
            }
        }
        if plain_list(self) && plain_list(other) {
            let mut a = self.clone_ref(py);
            let mut b = other.clone_ref(py);
            a.reread(py)?;
            b.reread(py)?;
            return items_eq(py, &a.items, &b.items);
        }
        if let (Some(a), Some(b)) = (&self.raw, &other.raw) {
            if a.bind(py).is_exact_instance_of::<PyTuple>() && b.bind(py).is_exact_instance_of::<PyTuple>() {
                return items_eq(py, &self.items, &other.items);
            }
        }
        self.object(py)?.eq(other.object(py)?)
    }
    fn sort(&mut self, py: Python<'_>) -> PyResult<()> {
        self.reread(py)?;
        let all_exprs = self.items.iter().all(|i| i.bind(py).cast::<Expr>().is_ok());
        if all_exprs {
            let mut exprs = Vec::with_capacity(self.items.len());
            for i in &self.items {
                exprs.push(i.bind(py).cast::<Expr>()?.clone().unbind());
            }
            sort_exprs(py, &mut exprs)?;
            self.items = exprs.into_iter().map(|e| e.into_any()).collect();
        } else {
            // sorted() of what is there, comparisons and errors included.
            crate::util::note_impure();
            let list = PyList::new(py, self.items.iter().map(|i| i.bind(py)))?;
            let kw = pyo3::types::PyDict::new(py);
            kw.set_item("key", crate::globals::cmp_key(py)?)?;
            list.call_method("sort", (), Some(&kw))?;
            self.items = list.iter().map(|i| i.unbind()).collect();
        }
        self.raw = None;
        Ok(())
    }
    fn repr(&self, py: Python<'_>) -> PyResult<String> {
        repr_of(&self.object(py)?)
    }
}

/// apply_property_steps(head, args, has_a_value): the steps of the head on the arguments, with
/// has_a_value deciding whether an argument may be dropped.
#[pyfunction]
pub fn apply_property_steps(
    py: Python<'_>,
    head: &Bound<'_, PyAny>,
    args: &Bound<'_, PyAny>,
    has_a_value: &Bound<'_, PyAny>,
) -> PyResult<Py<PyAny>> {
    let h = match head.cast::<Expr>() {
        Ok(h) if h.get().kind.get().is_function() => h.clone(),
        _ => return Err(crate::util::missing_attr(head, "properties")),
    };
    // The reference iterates args, then takes len(args) (an iterator has none); the values need not be
    // expressions: they are carried on and the head converts or refuses them at the end.
    let items: Vec<Py<PyAny>> = args.try_iter()?.map(|i| i.map(|i| i.unbind())).collect::<PyResult<_>>()?;
    args.len()?;
    let depth = items.iter().filter_map(|i| i.bind(py).cast::<Expr>().ok().map(|e| e.get().depth as usize)).max().unwrap_or(0);
    let _hint = crate::util::DepthHint::new(depth + 1);
    let mut ctx = Ctx::new(py, None);
    ctx.has_value_callback = Some(has_a_value.clone().unbind());
    ctx.level = 1;
    let hp = h.clone().unbind();
    let n = items.len();
    let info = match h.get().func() {
        Some(i) => i,
        None => return Ok(apply_checked(&h, items.iter().map(|e| e.bind(py).clone()), n)?.into_any()),
    };
    let plan = plan_of(py, info);
    if !(plan.flat || n == 2) {
        let mut state = State::list(items);
        if plan.unordered {
            state.sort(py)?;
        }
        return Ok(apply_checked(&h, state.items.iter().map(|e| e.bind(py).clone()), n)?.into_any());
    }
    let state = ctx.run_steps(&hp, &plan, State::list(items))?;
    let r = ctx.finish(&hp, &hp, &plan, state)?;
    Ok(match ctx.raw_top.take() {
        Some(raw) => raw,
        None => r.into_any(),
    })
}

#[pyfunction]
#[pyo3(signature = (e, known = None))]
pub fn normalise(py: Python<'_>, e: &Bound<'_, PyAny>, known: Option<&Bound<'_, PyAny>>) -> PyResult<Py<PyAny>> {
    let e = match e.cast::<Expr>() {
        Ok(e) => e.clone().unbind(),
        Err(_) => {
            return Err(PyTypeError::new_err(format!("normalise expects an expression, got {}", repr_of(e)?)))
        }
    };
    let _hint = crate::util::DepthHint::new(e.get().depth as usize);
    let known = match known {
        Some(k) if k.is_truthy()? => Some(k.clone()),
        _ => None,
    };
    fn run(ctx: &mut Ctx<'_>, e: &Py<Expr>) -> PyResult<Py<PyAny>> {
        let r = ctx.norm(e)?;
        Ok(match ctx.raw_top.take() {
            Some(raw) => raw,
            None => r.into_any(),
        })
    }
    let mut ctx = Ctx::new(py, known);
    run(&mut ctx, &e)
}
