//! rewrite: rules applied bottom-up; _has_a_value.


use pyo3::exceptions::{PyRecursionError, PyTypeError};
use pyo3::prelude::*;

use crate::expr::{app_unchecked, expr_eq, same, Expr, Node};
use crate::functions::{domain_of_app, DomainOf};
use pyo3::types::PyTuple;
use crate::util::repr_of;

struct RuleData {
    pattern: Py<Expr>,
    replacement: Py<Expr>,
    condition: Option<Py<Expr>>,
    erased: Vec<Py<Expr>>,
}

/// A Rule, read once; or any other object with the same attributes, read when the reference
/// reads them: pattern each time the rule is tried, then condition, erased and replacement in
/// that order while the match still stands (probes p54, p60).
enum RuleSrc {
    Native(RuleData),
    Like(Py<PyAny>),
}

fn attr_missing(obj: &Bound<'_, PyAny>, attr: &str) -> PyResult<PyErr> {
    Ok(crate::util::missing_attr(obj, attr))
}

/// bindings[v] as the reference's dict of bindings gives it.
fn binding_of<'a>(py: Python<'_>, b: &'a Bindings, v: &Bound<'_, PyAny>) -> PyResult<&'a Py<Expr>> {
    if let Ok(e) = v.cast::<Expr>() {
        if let Some(val) = lookup(b, e.get()) {
            return Ok(val);
        }
    }
    // Not bound: the same error as a dict lookup (TypeError for an unhashable key).
    pyo3::types::PyDict::new(py).as_any().get_item(v)?;
    Err(pyo3::exceptions::PyKeyError::new_err((v.clone().unbind(),)))
}

type Bindings = Vec<(Py<Expr>, Py<Expr>)>;

fn lookup<'a>(b: &'a Bindings, var: &Expr) -> Option<&'a Py<Expr>> {
    let name = match &var.node {
        Node::Symbol(n, _) => n,
        _ => return None,
    };
    for (v, val) in b.iter() {
        if let Node::Symbol(n2, _) = &v.get().node {
            if n2 == name && v.get().kind.is(&var.kind) {
                return Some(val);
            }
        }
    }
    None
}

/// Whether e has a value: atoms do; an application of a declared function does when its
/// arguments do and known says its domain holds.
pub fn has_a_value(py: Python<'_>, e: &Expr, known: Option<&Bound<'_, PyAny>>) -> PyResult<bool> {
    crate::stack_guard!(has_a_value(py, e, known));
    let args = match &e.node {
        Node::App(_, a) => a,
        _ => return Ok(true),
    };
    match e.head_func() {
        None => return Ok(false),
        Some(f) if f.domain.is_none() => return Ok(false),
        _ => {}
    }
    for a in args.iter() {
        if !has_a_value(py, a.get(), known)? {
            return Ok(false);
        }
    }
    match domain_of_app(py, e)? {
        None | Some(DomainOf::NoDomain) => Ok(false),
        Some(DomainOf::True) => Ok(true),
        Some(DomainOf::Expr(d)) => {
            // A domain that is true once the arguments are put in needs no question.
            if d.is(&crate::globals::g().true_) {
                return Ok(true);
            }
            ask(py, known, &d)
        }
    }
}

fn ask(py: Python<'_>, known: Option<&Bound<'_, PyAny>>, cond: &Py<Expr>) -> PyResult<bool> {
    match known {
        None => Ok(false),
        Some(k) => {
            crate::util::note_impure();
            let r = k.call1((cond.bind(py),))?;
            Ok(r.is(&pyo3::types::PyBool::new(py, true).to_owned()))
        }
    }
}

#[pyfunction]
pub fn _has_a_value(py: Python<'_>, e: &Bound<'_, PyAny>, known: &Bound<'_, PyAny>) -> PyResult<bool> {
    let e = match e.cast::<Expr>() {
        Ok(e) => e,
        Err(_) => return Err(crate::util::missing_attr(e, "is_symbol")),
    };
    let _hint = crate::util::DepthHint::new(e.get().depth as usize);
    // known is called as it is, None included.
    has_a_value(py, e.get(), Some(known))
}

pub fn substitute(py: Python<'_>, e: &Py<Expr>, b: &Bindings) -> PyResult<Py<Expr>> {
    crate::stack_guard!(substitute(py, e, b));
    let x = e.get();
    match &x.node {
        Node::Symbol(..) => Ok(match lookup(b, x) {
            Some(v) => v.clone_ref(py),
            None => e.clone_ref(py),
        }),
        Node::App(h, args) => {
            let nh = substitute(py, h, b)?;
            let mut changed = !nh.is(h);
            let mut na = Vec::with_capacity(args.len());
            for a in args.iter() {
                let s = substitute(py, a, b)?;
                changed |= !s.is(a);
                na.push(s);
            }
            if !changed {
                return Ok(e.clone_ref(py));
            }
            crate::expr::app_kinds_checked(py, nh, na)
        }
        _ => Ok(e.clone_ref(py)),
    }
}

struct Rewriter<'py> {
    py: Python<'py>,
    rules: Vec<RuleSrc>,
    pending: Vec<Py<PyAny>>,
    known: Option<Bound<'py, PyAny>>,
    depth: usize,
    limit: usize,
    memo: crate::util::PtrMap<(Py<Expr>, Py<Expr>)>,
}

enum Found {
    No,
    Yes(Py<Expr>),
}

impl<'py> Rewriter<'py> {
    fn rewrite(&mut self, e: &Py<Expr>) -> PyResult<Py<Expr>> {
        crate::stack_guard!(self.rewrite(e));
        let py = self.py;
        let x = e.get();
        let (head, args) = match &x.node {
            Node::App(h, a) => (h, a),
            _ => return Ok(e.clone_ref(py)),
        };
        if x.is_lambda() {
            return Ok(e.clone_ref(py));
        }
        let k = e.as_ptr() as usize;
        if let Some((_, r)) = self.memo.get(&k) {
            return Ok(r.clone_ref(py));
        }
        let before = crate::util::impure_count();
        self.depth += 1;
        if self.depth > self.limit {
            self.depth -= 1;
            return Err(PyRecursionError::new_err("maximum recursion depth exceeded"));
        }
        let result = (|| {
            let nh = if head.get().is_lambda() { head.clone_ref(py) } else { self.rewrite(head)? };
            let mut changed = !nh.is(head);
            let mut na = Vec::with_capacity(args.len());
            for a in args.iter() {
                let r = self.rewrite(a)?;
                changed |= !r.is(a);
                na.push(r);
            }
            // A rule may have put an expression of another kind in: the head says so.
            let node = if changed { crate::expr::app_kinds_checked(py, nh, na)? } else { e.clone_ref(py) };
            match self.try_rules(&node)? {
                Found::No => Ok(node),
                Found::Yes(new) => {
                    // A rewrite that keeps growing must stay interruptible (C3-30).
                    py.check_signals()?;
                    self.rewrite(&new)
                }
            }
        })();
        self.depth -= 1;
        let result = result?;
        if crate::util::impure_count() == before {
            self.memo.insert(k, (e.clone_ref(py), result.clone_ref(py)));
        }
        Ok(result)
    }

    fn try_rules(&mut self, node: &Py<Expr>) -> PyResult<Found> {
        let py = self.py;
        // Rules are read when first needed: rewriting an atom never looks at them.
        if !self.pending.is_empty() {
            let pending = std::mem::take(&mut self.pending);
            for r in pending {
                self.rules.push(rule_data(py, r.bind(py))?);
            }
        }
        let x = node.get();
        let (head, args) = match &x.node {
            Node::App(h, a) => (h, a),
            _ => return Ok(Found::No),
        };
        let flat = match head.get().func() {
            Some(f) => f.flat.load(std::sync::atomic::Ordering::SeqCst),
            None => false,
        };
        let flat_args: Vec<Py<Expr>> = if flat {
            let mut out = Vec::new();
            flatten(py, head.get(), args, &mut out);
            out
        } else {
            args.iter().map(|a| a.clone_ref(py)).collect()
        };
        // Flattening changed the node when some argument has the head itself (Mul(Mul(x), y) has as
        // many arguments as Mul(x, y)), C3-28.
        let flattened = flat && args.iter().any(|a| a.get().head().map(|ah| same(ah.get(), head.get())).unwrap_or(false));
        let matched_node = if flattened {
            app_unchecked(py, head.clone_ref(py), flat_args.iter().map(|a| a.clone_ref(py)).collect())?
        } else {
            node.clone_ref(py)
        };
        for ri in 0..self.rules.len() {
            let pat = self.pattern_of(ri)?;
            let p = pat.get();
            let (phead, pargs) = match &p.node {
                Node::App(h, a) => (h, a),
                Node::Symbol(..) => {
                    // A pattern that is a symbol matches the whole expression.
                    let mut b: Bindings = Vec::new();
                    let mut found: Option<Py<Expr>> = None;
                    let head_c = head.clone_ref(py);
                    self.match_expr(&pat, node, &mut b, &mut |me: &mut Self, b2: &mut Bindings| {
                        match me.accept(ri, b2, node, &head_c, &[], &[], true)? {
                            Some(r) => {
                                found = r;
                                Ok(true)
                            }
                            None => Ok(false),
                        }
                    })?;
                    if let Some(r) = found {
                        return Ok(Found::Yes(r));
                    }
                    continue;
                }
                _ => continue,
            };
            let mut b: Bindings = Vec::new();
            let mut found: Option<Py<Expr>> = None;
            let n = flat_args.len();
            // How the arguments may be matched follows the pattern's head: a symbol (or anything
            // but a declared function) matches them in order and all of them.
            let (pflat, punordered) = match phead.get().func() {
                Some(f) => (
                    f.flat.load(std::sync::atomic::Ordering::SeqCst),
                    f.unordered.load(std::sync::atomic::Ordering::SeqCst),
                ),
                None => (false, false),
            };
            let partial = pflat && punordered && !pargs.is_empty() && pargs.len() < n;
            if pargs.len() == n || partial {
                let any_order = punordered || partial;
                let total = pargs.len() == n;
                let head_c = head.clone_ref(py);
                let pargs_v: Vec<Py<Expr>> = pargs.iter().map(|a| a.clone_ref(py)).collect();
                self.match_expr(phead, &head_c, &mut b, &mut |me: &mut Self, b: &mut Bindings| {
                    let mut used = vec![false; n];
                    let mut chosen: Vec<usize> = Vec::new();
                    me.match_args(&pargs_v, 0, &flat_args, any_order, &mut used, &mut chosen, b,
                        &mut |me2: &mut Self, b2: &mut Bindings, ch: &[usize]| -> PyResult<bool> {
                            match me2.accept(ri, b2, &matched_node, &head_c, &flat_args, ch, total)? {
                                Some(r) => {
                                    // The first match that passes decides: if it changes nothing,
                                    // the rule does not apply.
                                    found = r;
                                    Ok(true)
                                }
                                None => Ok(false),
                            }
                        })
                })?;
                if let Some(r) = found {
                    return Ok(Found::Yes(r));
                }
            }
        }
        Ok(Found::No)
    }

    /// The result of the rule under the bindings, or None when it does not apply.
    #[allow(clippy::too_many_arguments)]
    fn accept(
        &mut self,
        ri: usize,
        b: &Bindings,
        node: &Py<Expr>,
        head: &Py<Expr>,
        args: &[Py<Expr>],
        chosen: &[usize],
        total: bool,
    ) -> PyResult<Option<Option<Py<Expr>>>> {
        let py = self.py;
        let like = match &self.rules[ri] {
            RuleSrc::Native(_) => None,
            RuleSrc::Like(o) => Some(o.clone_ref(py)),
        };
        match &like {
            None => {
                let RuleSrc::Native(rule) = &self.rules[ri] else { unreachable!() };
                if let Some(c) = &rule.condition {
                    let c = substitute(py, c, b)?;
                    if !c.is(&crate::globals::g().true_) && !ask(py, self.known.as_ref(), &c)? {
                        return Ok(None);
                    }
                }
                let erased: Vec<Py<Expr>> = rule.erased.iter().map(|e| e.clone_ref(py)).collect();
                for v in &erased {
                    let val = binding_of(py, b, v.bind(py).as_any())?.clone_ref(py);
                    if !has_a_value(py, val.get(), self.known.as_ref())? {
                        return Ok(None);
                    }
                }
            }
            Some(o) => {
                let o = o.bind(py);
                crate::util::note_impure();
                let c = o.getattr("condition")?;
                if !c.is_none() {
                    let c = match c.cast::<Expr>() {
                        Ok(c) => c.clone().unbind(),
                        Err(_) => return Err(attr_missing(&c, "is_symbol")?),
                    };
                    let c = substitute(py, &c, b)?;
                    if !c.is(&crate::globals::g().true_) && !ask(py, self.known.as_ref(), &c)? {
                        return Ok(None);
                    }
                }
                let erased = o.getattr("erased")?;
                for v in erased.try_iter()? {
                    let v = v?;
                    let val = binding_of(py, b, &v)?.clone_ref(py);
                    if !has_a_value(py, val.get(), self.known.as_ref())? {
                        return Ok(None);
                    }
                }
            }
        }
        let replacement = match &like {
            None => {
                let RuleSrc::Native(rule) = &self.rules[ri] else { unreachable!() };
                rule.replacement.clone_ref(py)
            }
            Some(o) => {
                let r = o.bind(py).getattr("replacement")?;
                match r.cast::<Expr>() {
                    Ok(r) => r.clone().unbind(),
                    Err(_) => return Err(attr_missing(&r, "is_symbol")?),
                }
            }
        };
        let rep = substitute(py, &replacement, b)?;
        let result = if total {
            rep
        } else {
            let at = *chosen.iter().min().unwrap();
            let mut list: Vec<Py<Expr>> = Vec::with_capacity(args.len());
            for (i, a) in args.iter().enumerate() {
                if i == at {
                    list.push(rep.clone_ref(py));
                }
                if !chosen.contains(&i) {
                    list.push(a.clone_ref(py));
                }
            }
            // The result is flattened one level, the replacement included.
            let mut out = Vec::with_capacity(list.len());
            for x in list {
                match &x.get().node {
                    Node::App(rh, ra) if same(rh.get(), head.get()) => {
                        for y in ra.iter() {
                            out.push(y.clone_ref(py));
                        }
                    }
                    _ => out.push(x),
                }
            }
            crate::expr::app_kinds_checked(py, head.clone_ref(py), out)?
        };
        if expr_eq(py, result.get(), node.get())? {
            return Ok(Some(None));
        }
        Ok(Some(Some(result)))
    }

    fn pattern_of(&self, ri: usize) -> PyResult<Py<Expr>> {
        let py = self.py;
        match &self.rules[ri] {
            RuleSrc::Native(r) => Ok(r.pattern.clone_ref(py)),
            RuleSrc::Like(o) => {
                crate::util::note_impure();
                let p = o.bind(py).getattr("pattern")?;
                match p.cast::<Expr>() {
                    Ok(p) => Ok(p.clone().unbind()),
                    Err(_) => Err(attr_missing(&p, "head")?),
                }
            }
        }
    }

    /// Match pattern against e; k is called for each way of matching and returns true to stop.
    fn match_expr(
        &mut self,
        pat: &Py<Expr>,
        e: &Py<Expr>,
        b: &mut Bindings,
        k: &mut dyn FnMut(&mut Self, &mut Bindings) -> PyResult<bool>,
    ) -> PyResult<bool> {
        crate::stack_guard!(self.match_expr(pat, e, b, k));
        let py = self.py;
        let p = pat.get();
        let x = e.get();
        match &p.node {
            Node::Symbol(..) => {
                if !p.kind.is(&x.kind) {
                    return Ok(false);
                }
                if let Some(v) = lookup(b, p) {
                    if !expr_eq(py, v.get(), x)? {
                        return Ok(false);
                    }
                    return k(self, b);
                }
                b.push((pat.clone_ref(py), e.clone_ref(py)));
                let r = k(self, b)?;
                b.pop();
                Ok(r)
            }
            Node::Literal(_) | Node::Constant(_) => {
                if expr_eq(py, p, x)? {
                    k(self, b)
                } else {
                    Ok(false)
                }
            }
            Node::App(ph, pa) => {
                let (xh, xa) = match &x.node {
                    Node::App(h, a) => (h, a),
                    _ => return Ok(false),
                };
                if pa.len() != xa.len() {
                    return Ok(false);
                }
                let unordered = match ph.get().func() {
                    Some(f) => f.unordered.load(std::sync::atomic::Ordering::SeqCst),
                    None => false,
                };
                let xa: Vec<Py<Expr>> = xa.iter().map(|a| a.clone_ref(py)).collect();
                let pa: Vec<Py<Expr>> = pa.iter().map(|a| a.clone_ref(py)).collect();
                let ph = ph.clone_ref(py);
                let xh = xh.clone_ref(py);
                self.match_expr(&ph, &xh, b, &mut |me: &mut Self, b: &mut Bindings| {
                    let n = xa.len();
                    let mut used = vec![false; n];
                    let mut chosen = Vec::new();
                    me.match_args(&pa, 0, &xa, unordered, &mut used, &mut chosen, b, &mut |me2, b2, _| k(me2, b2))
                })
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn match_args(
        &mut self,
        pats: &[Py<Expr>],
        i: usize,
        exprs: &[Py<Expr>],
        any_order: bool,
        used: &mut Vec<bool>,
        chosen: &mut Vec<usize>,
        b: &mut Bindings,
        k: &mut dyn FnMut(&mut Self, &mut Bindings, &[usize]) -> PyResult<bool>,
    ) -> PyResult<bool> {
        crate::stack_guard!(self.match_args(pats, i, exprs, any_order, used, chosen, b, k));
        if i == pats.len() {
            let c = chosen.clone();
            return k(self, b, &c);
        }
        if !any_order {
            chosen.push(i);
            let r = self.match_expr(&pats[i], &exprs[i], b, &mut |me, b2| {
                let mut used2 = Vec::new();
                let mut chosen2: Vec<usize> = (0..=i).collect();
                me.match_args(pats, i + 1, exprs, false, &mut used2, &mut chosen2, b2, k)
            })?;
            chosen.pop();
            return Ok(r);
        }
        for j in 0..exprs.len() {
            if used[j] {
                continue;
            }
            used[j] = true;
            chosen.push(j);
            let mut used_c = used.clone();
            let mut chosen_c = chosen.clone();
            let r = self.match_expr(&pats[i], &exprs[j], b, &mut |me, b2| {
                me.match_args(pats, i + 1, exprs, true, &mut used_c, &mut chosen_c, b2, k)
            })?;
            chosen.pop();
            used[j] = false;
            if r {
                return Ok(true);
            }
        }
        Ok(false)
    }
}

fn flatten(py: Python<'_>, h: &Expr, args: &[Py<Expr>], out: &mut Vec<Py<Expr>>) {
    for a in args {
        if let Node::App(ah, aa) = &a.get().node {
            if same(ah.get(), h) {
                // One level only, as the reference does.
                for x in aa.iter() {
                    out.push(x.clone_ref(py));
                }
                continue;
            }
        }
        out.push(a.clone_ref(py));
    }
}

/// An unchanged object of the Rule class is read once; anything else (a subclass, a Rule with an
/// attribute deleted or set to something else, a look-alike) is read as the reference reads it.
fn rule_data(py: Python<'_>, r: &Bound<'_, PyAny>) -> PyResult<RuleSrc> {
    if r.get_type().is(crate::rules::rule_class(py)?) {
        if let Some(d) = native_fields(r) {
            return Ok(RuleSrc::Native(d));
        }
    }
    Ok(RuleSrc::Like(r.clone().unbind()))
}

fn native_fields(r: &Bound<'_, PyAny>) -> Option<RuleData> {
    let pattern = r.getattr("pattern").ok()?.cast_into::<Expr>().ok()?.unbind();
    let replacement = r.getattr("replacement").ok()?.cast_into::<Expr>().ok()?.unbind();
    let c = r.getattr("condition").ok()?;
    let condition = if c.is_none() { None } else { Some(c.cast_into::<Expr>().ok()?.unbind()) };
    let e = r.getattr("erased").ok()?.cast_into_exact::<PyTuple>().ok()?;
    let mut erased = Vec::with_capacity(e.len());
    for v in e.iter() {
        erased.push(v.cast_into::<Expr>().ok()?.unbind());
    }
    Some(RuleData { pattern, replacement, condition, erased })
}

#[pyfunction]
#[pyo3(signature = (e, rules, known = None))]
pub fn rewrite(
    py: Python<'_>,
    e: &Bound<'_, PyAny>,
    rules: &Bound<'_, PyAny>,
    known: Option<&Bound<'_, PyAny>>,
) -> PyResult<Py<Expr>> {
    let e = match e.cast::<Expr>() {
        Ok(e) => e.clone().unbind(),
        Err(_) => return Err(PyTypeError::new_err(format!("rewrite expects an expression, got {}", repr_of(e)?))),
    };
    let _hint = crate::util::DepthHint::new(e.get().depth as usize);
    let mut rs: Vec<Py<PyAny>> = Vec::new();
    for r in rules.try_iter()? {
        rs.push(r?.unbind());
    }
    let known = match known {
        Some(k) if k.is_truthy()? => Some(k.clone()),
        _ => None,
    };
    // A rule that keeps applying to its own result ends in RecursionError after about as many
    // nested applications as the reference (which follows sys.getrecursionlimit()); a deep input
    // adds its own depth, so it never fails for depth alone.
    let recursion_limit: usize = py.import("sys")?.call_method0("getrecursionlimit")?.extract()?;
    let limit = recursion_limit.saturating_add(e.get().depth as usize);
    let mut rw = Rewriter { py, rules: Vec::new(), pending: rs, known, depth: 0, limit, memo: Default::default() };
    rw.rewrite(&e)
}
