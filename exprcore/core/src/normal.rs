use std::sync::Arc;

use pyo3::exceptions::PyIndexError;
use pyo3::types::PyBool;
use rustc_hash::FxHashMap;

use super::*;

pub(crate) struct Repetition {
    written: Py<Expr>,
    written_is_base: bool,
    count_kind: KindRef,
    count_first: bool,
}

pub(crate) struct Props {
    _function: Py<Expr>,
    assoc: bool,
    comm: bool,
    identity: Option<Py<Expr>>,
    absorbing: Option<Py<Expr>>,
    repetition: Option<Repetition>,
}

pub(crate) struct Domain {
    _function: Py<Expr>,
    condition: Py<Expr>,
    has_symbols: bool,
    params: Vec<(String, KindRef)>,
}

type Table<T> = Mutex<Arc<FxHashMap<usize, T>>>;

static PROPS: LazyLock<Table<Arc<Props>>> = LazyLock::new(Default::default);
static DOMAINS: LazyLock<Table<Arc<Domain>>> = LazyLock::new(Default::default);
static EVALUATIONS: LazyLock<Table<Arc<(Py<Expr>, Py<PyAny>)>>> = LazyLock::new(Default::default);
static LAMBDAS: LazyLock<Table<Arc<Py<Expr>>>> = LazyLock::new(Default::default);
static TRUE: PyOnceLock<Py<Expr>> = PyOnceLock::new();

fn key(e: &Bound<'_, Expr>) -> usize {
    e.as_ptr() as usize
}

fn insert<T: Clone>(table: &Table<T>, py: Python<'_>, k: usize, value: T) {
    let mut guard = table.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    let mut map = (**guard).clone();
    map.insert(k, value);
    *guard = Arc::new(map);
}

fn snapshot<T>(table: &Table<T>, py: Python<'_>) -> Arc<FxHashMap<usize, T>> {
    table.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner).clone()
}

fn parts<'a>(e: &'a Expr) -> Option<(&'a Py<Expr>, &'a Py<PyTuple>)> {
    match &e.form {
        Form::Apply { head, args } => Some((head, args)),
        _ => None,
    }
}

fn args_vec<'py>(py: Python<'py>, args: &Py<PyTuple>) -> Vec<Bound<'py, Expr>> {
    let t = args.bind(py);
    t.iter().map(|a| unsafe { a.cast_into_unchecked::<Expr>() }).collect()
}

fn signature_output(e: &Expr) -> Option<KindRef> {
    e.kind.signature.as_ref().map(|s| s.output)
}

#[pyfunction(name = "_register_true")]
pub(crate) fn register_true(py: Python<'_>, t: Py<Expr>) -> PyResult<()> {
    let _ = TRUE.set(py, t);
    Ok(())
}

#[pyfunction(name = "_register_lambda_function")]
pub(crate) fn register_lambda_function(f: &Bound<'_, Expr>) -> PyResult<()> {
    insert(&LAMBDAS, f.py(), key(f), Arc::new(f.clone().unbind()));
    Ok(())
}

#[pyfunction(name = "_register_evaluation")]
pub(crate) fn register_evaluation(f: &Bound<'_, Expr>, evaluate: Py<PyAny>) -> PyResult<()> {
    insert(&EVALUATIONS, f.py(), key(f), Arc::new((f.clone().unbind(), evaluate)));
    Ok(())
}

fn has_symbols(py: Python<'_>, e: &Expr) -> bool {
    match &e.form {
        Form::Symbol { .. } => true,
        Form::Apply { head, args } => {
            has_symbols(py, head.get())
                || args.bind(py).iter().any(|a| has_symbols(py, unsafe { a.cast_unchecked::<Expr>() }.get()))
        }
        _ => false,
    }
}

#[pyfunction(name = "_register_domain")]
pub(crate) fn register_domain(f: &Bound<'_, Expr>, condition: &Bound<'_, Expr>) -> PyResult<()> {
    let py = f.py();
    let mut params = Vec::new();
    if let (Form::Declared { names: Some(names), .. }, Some(sig)) = (&f.get().form, &f.get().kind.signature) {
        for (name, kind) in names.bind(py).iter().zip(sig.inputs.iter()) {
            params.push((name.str()?.to_cow()?.into_owned(), *kind));
        }
    }
    let domain = Domain {
        _function: f.clone().unbind(),
        condition: condition.clone().unbind(),
        has_symbols: has_symbols(py, condition.get()),
        params,
    };
    insert(&DOMAINS, py, key(f), Arc::new(domain));
    Ok(())
}

#[pyfunction(name = "_register_properties")]
#[pyo3(signature = (f, assoc, comm, identity, absorbing, repetition))]
pub(crate) fn register_properties(
    f: &Bound<'_, Expr>,
    assoc: bool,
    comm: bool,
    identity: Option<Py<Expr>>,
    absorbing: Option<Py<Expr>>,
    repetition: Option<&Bound<'_, Expr>>,
) -> PyResult<()> {
    let py = f.py();
    let repetition = match repetition {
        None => None,
        Some(template) => {
            let (_, targs) = parts(template.get()).ok_or_else(|| PyTypeError::new_err("bad repetition"))?;
            let t = args_vec(py, targs);
            let (count, base, written) = (&t[0], &t[1], &t[2]);
            let written_is_base = structural_eq(written, base)?;
            let count_first = match parts(written.get()) {
                Some((_, wargs)) => structural_eq(&args_vec(py, wargs)[0], count)?,
                None => false,
            };
            Some(Repetition {
                written: written.clone().unbind(),
                written_is_base,
                count_kind: count.get().kind,
                count_first,
            })
        }
    };
    let props = Props { _function: f.clone().unbind(), assoc, comm, identity, absorbing, repetition };
    insert(&PROPS, py, key(f), Arc::new(props));
    Ok(())
}

#[derive(Clone)]
enum Count<'py> {
    Int(i64),
    Obj(Bound<'py, PyAny>),
}

impl<'py> Count<'py> {
    fn from_value(value: Bound<'py, PyAny>) -> Self {
        if value.is_exact_instance_of::<PyInt>() {
            if let Ok(n) = value.extract::<i64>() {
                return Count::Int(n);
            }
        }
        Count::Obj(value)
    }

    fn object(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        Ok(match self {
            Count::Int(n) => n.into_pyobject(py)?.into_any(),
            Count::Obj(o) => o.clone(),
        })
    }

    fn add(&self, other: &Self, py: Python<'py>) -> PyResult<Self> {
        if let (Count::Int(a), Count::Int(b)) = (self, other) {
            if let Some(c) = a.checked_add(*b) {
                return Ok(Count::Int(c));
            }
        }
        Ok(Count::from_value(self.object(py)?.add(other.object(py)?)?))
    }

    fn equals(&self, other: &Self, py: Python<'py>) -> PyResult<bool> {
        if let (Count::Int(a), Count::Int(b)) = (self, other) {
            return Ok(a == b);
        }
        self.object(py)?.eq(other.object(py)?)
    }
}

struct Copies<'py> {
    count: Count<'py>,
    base: Bound<'py, Expr>,
    arg: Bound<'py, Expr>,
}

struct Frame<'py> {
    node: Bound<'py, Expr>,
    head: Option<Bound<'py, Expr>>,
    raw_args: Vec<Bound<'py, Expr>>,
    args: Vec<Bound<'py, Expr>>,
    generation: u64,
}

pub(crate) struct Normaliser<'py> {
    py: Python<'py>,
    ask: Option<Bound<'py, PyAny>>,
    truth: Bound<'py, Expr>,
    props: Arc<FxHashMap<usize, Arc<Props>>>,
    domains: Arc<FxHashMap<usize, Arc<Domain>>>,
    evaluations: Arc<FxHashMap<usize, Arc<(Py<Expr>, Py<PyAny>)>>>,
    lambdas: Arc<FxHashMap<usize, Arc<Py<Expr>>>>,
    memo: FxHashMap<usize, (Bound<'py, Expr>, Bound<'py, Expr>)>,
    holds_cache: FxHashMap<isize, Vec<(Bound<'py, Expr>, bool)>>,
    generation: u64,
    kind_values: Vec<(usize, i64, Count<'py>)>,
    counted: FxHashMap<(usize, usize), (Bound<'py, Expr>, Count<'py>, Bound<'py, Expr>)>,
    clean: FxHashMap<usize, (Bound<'py, Expr>, Vec<(Bound<'py, Expr>, isize)>)>,
}

struct Entry<'py> {
    arg: Bound<'py, Expr>,
    base: Bound<'py, Expr>,
    hash: isize,
}

fn sort_exprs<'py>(items: &mut [Bound<'py, Expr>]) -> PyResult<()> {
    sort_by_expr(items, |e| e)
}

fn sort_by_expr<'py, T>(items: &mut [T], get: impl Fn(&T) -> &Bound<'py, Expr>) -> PyResult<()> {
    if items.len() < 2 {
        return Ok(());
    }
    let mut error: Option<PyErr> = None;
    items.sort_by(|a, b| {
        if error.is_some() {
            return cmp::Ordering::Equal;
        }
        let (a, b) = (get(a), get(b));
        if !same_kind(a.get().kind, b.get().kind) {
            error = Some(different_kinds_are_not_ordered(a, b));
            return cmp::Ordering::Equal;
        }
        match compare_expressions(a, b) {
            Ok(o) => o,
            Err(e) => {
                error = Some(e);
                cmp::Ordering::Equal
            }
        }
    });
    match error {
        Some(e) => Err(e),
        None => Ok(()),
    }
}

impl<'py> Normaliser<'py> {
    pub(crate) fn new(py: Python<'py>, ask: Option<Bound<'py, PyAny>>) -> PyResult<Self> {
        let truth = TRUE
            .get(py)
            .ok_or_else(|| PyValueError::new_err("normalise is not set up"))?
            .bind(py)
            .clone();
        Ok(Normaliser {
            py,
            ask,
            truth,
            props: snapshot(&PROPS, py),
            domains: snapshot(&DOMAINS, py),
            evaluations: snapshot(&EVALUATIONS, py),
            lambdas: snapshot(&LAMBDAS, py),
            memo: FxHashMap::default(),
            holds_cache: FxHashMap::default(),
            generation: 0,
            kind_values: Vec::new(),
            counted: FxHashMap::default(),
            clean: FxHashMap::default(),
        })
    }

    fn user_code_ran(&mut self) {
        self.generation += 1;
        self.memo.clear();
    }

    fn props_of(&self, head: &Bound<'py, Expr>) -> Option<&Arc<Props>> {
        self.props.get(&key(head))
    }

    fn is_lambda(&self, e: &Expr) -> bool {
        match parts(e) {
            Some((head, _)) => self.lambdas.contains_key(&(head.as_ptr() as usize)),
            None => false,
        }
    }

    fn quick(&self, e: &Bound<'py, Expr>) -> Option<Bound<'py, Expr>> {
        let inner = e.get();
        if !matches!(inner.form, Form::Apply { .. }) || self.is_lambda(inner) {
            return Some(e.clone());
        }
        self.memo.get(&key(e)).map(|(_, v)| v.clone())
    }

    fn new_frame(&self, node: Bound<'py, Expr>) -> Frame<'py> {
        let (_, args) = parts(node.get()).unwrap();
        let raw_args = args_vec(self.py, args);
        let n = raw_args.len();
        Frame { node, head: None, raw_args, args: Vec::with_capacity(n), generation: self.generation }
    }

    pub(crate) fn walk(&mut self, root: &Bound<'py, Expr>) -> PyResult<Bound<'py, Expr>> {
        if let Some(done) = self.quick(root) {
            return Ok(done);
        }
        let mut stack = vec![self.new_frame(root.clone())];
        loop {
            let top = stack.last_mut().unwrap();
            let child = if top.head.is_none() {
                let (head, _) = parts(top.node.get()).unwrap();
                Some(head.bind(self.py).clone())
            } else if top.args.len() < top.raw_args.len() {
                Some(top.raw_args[top.args.len()].clone())
            } else {
                None
            };
            let value = match child {
                Some(child) => match self.quick(&child) {
                    Some(done) => done,
                    None => {
                        let frame = self.new_frame(child);
                        stack.push(frame);
                        continue;
                    }
                },
                None => {
                    let frame = stack.pop().unwrap();
                    let value = self.finish(&frame)?;
                    if frame.generation == self.generation {
                        self.memo.insert(key(&frame.node), (frame.node.clone(), value.clone()));
                    }
                    if stack.is_empty() {
                        return Ok(value);
                    }
                    value
                }
            };
            let top = stack.last_mut().unwrap();
            if top.head.is_none() {
                top.head = Some(value);
            } else {
                top.args.push(value);
            }
        }
    }

    fn flattened(&self, head: &Bound<'py, Expr>, args: Vec<Bound<'py, Expr>>) -> PyResult<Vec<Bound<'py, Expr>>> {
        let mut nested = false;
        for arg in &args {
            if let Some((h, _)) = parts(arg.get()) {
                if structural_eq(h.bind(self.py), head)? {
                    nested = true;
                    break;
                }
            }
        }
        if !nested {
            return Ok(args);
        }
        let mut out = Vec::with_capacity(args.len() + 4);
        for arg in args {
            match parts(arg.get()) {
                Some((h, inner)) if structural_eq(h.bind(self.py), head)? => {
                    out.extend(args_vec(self.py, inner));
                }
                _ => out.push(arg),
            }
        }
        Ok(out)
    }

    fn finish(&mut self, frame: &Frame<'py>) -> PyResult<Bound<'py, Expr>> {
        let head = frame.head.clone().unwrap();
        let mut args = frame.args.clone();
        if self.props_of(&head).is_some_and(|p| p.assoc) {
            if let Some(done) = self.incremental(&head, &args, &frame.node)? {
                return Ok(done);
            }
            args = self.flattened(&head, args)?;
        }
        self.at_node(&head, args, Some(&frame.node))
    }

    fn at_node(
        &mut self,
        head: &Bound<'py, Expr>,
        args: Vec<Bound<'py, Expr>>,
        orig: Option<&Bound<'py, Expr>>,
    ) -> PyResult<Bound<'py, Expr>> {
        if let Some(literal) = self.evaluate(head, &args)? {
            return Ok(literal);
        }
        self.combine(head, args, orig)
    }

    fn evaluate(&mut self, head: &Bound<'py, Expr>, args: &[Bound<'py, Expr>]) -> PyResult<Option<Bound<'py, Expr>>> {
        let py = self.py;
        let Some(entry) = self.evaluations.get(&key(head)) else { return Ok(None) };
        let function = &entry.1;
        if !args.iter().all(|a| matches!(a.get().form, Form::Literal { .. })) {
            return Ok(None);
        }
        let function = function.clone_ref(py);
        let result = function.bind(py).call1(PyTuple::new(py, args)?)?;
        if result.is_none() {
            return Ok(None);
        }
        let output = signature_output(head.get());
        match result.cast_exact::<Expr>() {
            Ok(e) if output.is_some_and(|o| same_kind(e.get().kind, o)) => Ok(Some(e.clone())),
            _ => {
                let output = match output {
                    Some(o) => kind_object(py, o)?.bind(py).repr()?.to_string(),
                    None => "None".to_string(),
                };
                Err(PyTypeError::new_err(format!(
                    "evaluate of {} returned {}, which is not a {} expression",
                    head.repr()?,
                    result.repr()?,
                    output
                )))
            }
        }
    }

    fn build(
        &self,
        head: &Bound<'py, Expr>,
        args: Vec<Bound<'py, Expr>>,
        orig: Option<&Bound<'py, Expr>>,
    ) -> PyResult<Bound<'py, Expr>> {
        if let Some(orig) = orig {
            if let Some((h, oargs)) = parts(orig.get()) {
                let oargs = oargs.bind(self.py);
                if h.is(head)
                    && oargs.len() == args.len()
                    && oargs.iter().zip(args.iter()).all(|(a, b)| a.is(b))
                {
                    return Ok(orig.clone());
                }
            }
        }
        apply(head, &PyTuple::new(self.py, args)?)
    }

    fn combine(
        &mut self,
        head: &Bound<'py, Expr>,
        mut args: Vec<Bound<'py, Expr>>,
        orig: Option<&Bound<'py, Expr>>,
    ) -> PyResult<Bound<'py, Expr>> {
        let py = self.py;
        let Some(props) = self.props_of(head).cloned() else {
            return self.build(head, args, orig);
        };
        if props.comm {
            sort_exprs(&mut args)?;
        }
        if !props.assoc && args.len() != 2 {
            return self.build(head, args, orig);
        }
        if let Some(absorbing) = &props.absorbing {
            let absorbing = absorbing.bind(py);
            if contains(&args, absorbing)? {
                let mut others: Vec<Bound<'py, Expr>> = Vec::new();
                for arg in &args {
                    if arg.get().hash.is_none() {
                        return Err(PyTypeError::new_err("unhashable literal in expression"));
                    }
                    if !contains(&others, arg)? {
                        others.push(arg.clone());
                    }
                }
                let mut all = true;
                for other in &others {
                    if structural_eq(other, absorbing)? {
                        continue;
                    }
                    if !self.has_value(other)? {
                        all = false;
                        break;
                    }
                }
                if all {
                    return Ok(absorbing.clone());
                }
            }
        }
        if let Some(identity) = &props.identity {
            let identity = identity.bind(py);
            if contains(&args, identity)? && self.has_value(identity)? {
                let mut kept = Vec::with_capacity(args.len());
                for arg in args {
                    if !structural_eq(&arg, identity)? {
                        kept.push(arg);
                    }
                }
                args = kept;
            }
        }
        if let Some(repetition) = &props.repetition {
            args = self.copies_combined(&props, repetition, args)?;
            if props.comm {
                sort_exprs(&mut args)?;
            }
        }
        if args.is_empty() {
            if let Some(identity) = &props.identity {
                return Ok(identity.bind(py).clone());
            }
        }
        if args.len() == 1 {
            return Ok(args.pop().unwrap());
        }
        let result = self.build(head, args, orig)?;
        if props.comm && props.assoc {
            if let Some(repetition) = &props.repetition {
                self.note_if_clean(&props, repetition, &result)?;
            }
        }
        Ok(result)
    }

    fn counted_memo(&mut self, arg: &Bound<'py, Expr>, repetition: &Repetition) -> PyResult<(Count<'py>, Bound<'py, Expr>)> {
        let k = (key(arg), repetition.written.as_ptr() as usize);
        if let Some((_, count, base)) = self.counted.get(&k) {
            return Ok((count.clone(), base.clone()));
        }
        let (count, base) = self.count_and_base(arg, repetition)?;
        self.counted.insert(k, (arg.clone(), count.clone(), base.clone()));
        Ok((count, base))
    }

    fn excluded(&self, props: &Props, e: &Bound<'py, Expr>) -> PyResult<bool> {
        let py = self.py;
        for element in [&props.absorbing, &props.identity].into_iter().flatten() {
            if structural_eq(e, element.bind(py))? {
                return Ok(true);
            }
        }
        Ok(false)
    }

    fn entries_if_clean(
        &mut self,
        props: &Props,
        repetition: &Repetition,
        args: &[Bound<'py, Expr>],
    ) -> PyResult<Option<Vec<Entry<'py>>>> {
        let mut entries = Vec::with_capacity(args.len());
        for arg in args {
            if self.excluded(props, arg)? {
                return Ok(None);
            }
            let (_, base) = self.counted_memo(arg, repetition)?;
            let Some(hash) = base.get().hash else { return Ok(None) };
            entries.push(Entry { arg: arg.clone(), base, hash });
        }
        let mut order: Vec<usize> = (0..entries.len()).collect();
        order.sort_unstable_by_key(|&i| entries[i].hash);
        for w in order.windows(2) {
            let (a, b) = (&entries[w[0]], &entries[w[1]]);
            if a.hash == b.hash && structural_eq(&a.base, &b.base)? {
                return Ok(None);
            }
        }
        Ok(Some(entries))
    }

    fn note_if_clean(&mut self, props: &Props, repetition: &Repetition, result: &Bound<'py, Expr>) -> PyResult<()> {
        if self.clean.contains_key(&key(result)) {
            return Ok(());
        }
        let Some((_, rargs)) = parts(result.get()) else { return Ok(()) };
        let rargs = args_vec(self.py, rargs);
        if let Some(entries) = self.entries_if_clean(props, repetition, &rargs)? {
            let bases = entries.into_iter().map(|e| (e.base, e.hash)).collect();
            self.clean.insert(key(result), (result.clone(), bases));
        }
        Ok(())
    }

    fn incremental(
        &mut self,
        head: &Bound<'py, Expr>,
        args: &[Bound<'py, Expr>],
        orig: &Bound<'py, Expr>,
    ) -> PyResult<Option<Bound<'py, Expr>>> {
        let py = self.py;
        if args.len() != 2 {
            return Ok(None);
        }
        let Some(props) = self.props_of(head).cloned() else { return Ok(None) };
        let Some(repetition) = &props.repetition else { return Ok(None) };
        if !(props.comm && props.assoc) {
            return Ok(None);
        }
        let (r_first, r, t) = if self.clean.contains_key(&key(&args[0])) {
            (true, &args[0], &args[1])
        } else if self.clean.contains_key(&key(&args[1])) {
            (false, &args[1], &args[0])
        } else {
            return Ok(None);
        };
        let Some((rhead, rargs)) = parts(r.get()) else { return Ok(None) };
        if !rhead.is(head) {
            return Ok(None);
        }
        if let Some((thead, _)) = parts(t.get()) {
            if structural_eq(thead.bind(py), head)? {
                return Ok(None);
            }
        }
        let rargs = args_vec(py, rargs);
        let t_literal = matches!(t.get().form, Form::Literal { .. });
        if t_literal
            && self.evaluations.contains_key(&key(head))
            && rargs.iter().all(|a| matches!(a.get().form, Form::Literal { .. }))
        {
            return Ok(None);
        }
        if let Some(absorbing) = &props.absorbing {
            if structural_eq(t, absorbing.bind(py))? {
                return Ok(None);
            }
        }
        if let Some(identity) = &props.identity {
            let identity = identity.bind(py).clone();
            if structural_eq(t, &identity)? {
                if self.has_value(&identity)? {
                    return Ok(Some(r.clone()));
                }
                return Ok(None);
            }
        }
        let (t_count, t_base) = self.counted_memo(t, repetition)?;
        let Some(t_hash) = t_base.get().hash else { return Ok(None) };
        let bases = self.clean.get(&key(r)).unwrap().1.clone();
        let mut matched = None;
        for (j, (base, hash)) in bases.iter().enumerate() {
            if *hash == t_hash && structural_eq(base, &t_base)? {
                matched = Some(j);
                break;
            }
        }
        let mut entries: Vec<Entry<'py>> = rargs
            .iter()
            .zip(bases)
            .map(|(arg, (base, hash))| Entry { arg: arg.clone(), base, hash })
            .collect();
        match matched {
            None => {
                let position = insertion_point(&entries, t, r_first)?;
                entries.insert(position, Entry { arg: t.clone(), base: t_base, hash: t_hash });
            }
            Some(j) => {
                let other = entries.remove(j);
                let (o_count, _) = self.counted_memo(&other.arg, repetition)?;
                let order = compare_checked(&other.arg, t)?;
                let other_first = order.is_lt() || (order.is_eq() && r_first);
                let o = Copies { count: o_count, base: other.base.clone(), arg: other.arg.clone() };
                let n = Copies { count: t_count, base: t_base.clone(), arg: t.clone() };
                let members = if other_first { [o, n] } else { [n, o] };
                let mut out = Vec::new();
                self.combined(repetition, &members, &mut out)?;
                let mut clean = true;
                for w in out {
                    let position = insertion_point(&entries, &w, true)?;
                    let mut entry = Entry { arg: w.clone(), base: w.clone(), hash: 0 };
                    if clean {
                        if self.excluded(&props, &w)? {
                            clean = false;
                        } else {
                            let (_, base) = self.counted_memo(&w, repetition)?;
                            match base.get().hash {
                                None => clean = false,
                                Some(hash) => {
                                    for e in &entries {
                                        if e.hash == hash && structural_eq(&e.base, &base)? {
                                            clean = false;
                                            break;
                                        }
                                    }
                                    entry.base = base;
                                    entry.hash = hash;
                                }
                            }
                        }
                    }
                    entries.insert(position, entry);
                }
                if entries.is_empty() {
                    if let Some(identity) = &props.identity {
                        return Ok(Some(identity.bind(py).clone()));
                    }
                }
                if entries.len() == 1 {
                    return Ok(Some(entries.pop().unwrap().arg));
                }
                let args: Vec<Bound<'py, Expr>> = entries.iter().map(|e| e.arg.clone()).collect();
                let result = self.build(head, args, Some(orig))?;
                if clean && !self.clean.contains_key(&key(&result)) {
                    let bases = entries.into_iter().map(|e| (e.base, e.hash)).collect();
                    self.clean.insert(key(&result), (result.clone(), bases));
                }
                return Ok(Some(result));
            }
        }
        let args: Vec<Bound<'py, Expr>> = entries.iter().map(|e| e.arg.clone()).collect();
        let result = self.build(head, args, Some(orig))?;
        if !self.clean.contains_key(&key(&result)) {
            let bases = entries.into_iter().map(|e| (e.base, e.hash)).collect();
            self.clean.insert(key(&result), (result.clone(), bases));
        }
        Ok(Some(result))
    }

    fn kind_value(&mut self, kind: KindRef, n: i64) -> PyResult<Count<'py>> {
        let id = kind as *const KindData as usize;
        if let Some((_, _, v)) = self.kind_values.iter().find(|(k, m, _)| *k == id && *m == n) {
            return Ok(v.clone());
        }
        let py = self.py;
        let int = n.into_pyobject(py)?.into_any();
        let expr = match literal_if_accepted(kind, &int)? {
            Some(e) => e,
            None => kind_object(py, kind)?.bind(py).call1((int,))?.cast_into::<Expr>()?,
        };
        let value = match &expr.get().form {
            Form::Literal { value } => Count::from_value(value.bind(py).clone()),
            _ => Count::Obj(py.None().into_bound(py)),
        };
        self.kind_values.push((id, n, value.clone()));
        Ok(value)
    }

    fn count_literal(&self, kind: KindRef, count: &Count<'py>) -> PyResult<Bound<'py, Expr>> {
        let py = self.py;
        let value = count.object(py)?;
        match literal_if_accepted(kind, &value)? {
            Some(e) => Ok(e),
            None => Ok(kind_object(py, kind)?.bind(py).call1((value,))?.cast_into::<Expr>()?),
        }
    }

    fn count_and_base(
        &mut self,
        arg: &Bound<'py, Expr>,
        repetition: &Repetition,
    ) -> PyResult<(Count<'py>, Bound<'py, Expr>)> {
        let py = self.py;
        if repetition.written_is_base {
            return Ok((Count::Int(1), arg.clone()));
        }
        let one = self.kind_value(repetition.count_kind, 1)?;
        let written = repetition.written.bind(py);
        let (whead, _) = parts(written.get()).unwrap();
        let whead = whead.bind(py);
        let Some((ahead, aargs)) = parts(arg.get()) else { return Ok((one, arg.clone())) };
        if !structural_eq(ahead.bind(py), whead)? {
            return Ok((one, arg.clone()));
        }
        let fargs = args_vec(py, aargs);
        let fprops = self.props_of(whead).cloned();
        let (fcomm, fassoc) = fprops.map_or((false, false), |p| (p.comm, p.assoc));
        let is_count = |a: &Bound<'py, Expr>| {
            matches!(a.get().form, Form::Literal { .. }) && same_kind(a.get().kind, repetition.count_kind)
        };
        let place = if fcomm {
            match fargs.iter().position(is_count) {
                Some(p) => p,
                None => return Ok((one, arg.clone())),
            }
        } else if repetition.count_first {
            if fargs.is_empty() {
                return Err(PyIndexError::new_err("list index out of range"));
            }
            0
        } else {
            if fargs.is_empty() {
                return Err(PyIndexError::new_err("list index out of range"));
            }
            fargs.len() - 1
        };
        let literal = &fargs[place];
        if !is_count(literal) {
            return Ok((one, arg.clone()));
        }
        let Form::Literal { value } = &literal.get().form else { unreachable!() };
        let value = Count::from_value(value.bind(py).clone());
        let mut rest = fargs.clone();
        rest.remove(place);
        if rest.len() == 1 {
            return Ok((value, rest.pop().unwrap()));
        }
        if rest.len() > 1 && fassoc {
            return Ok((value, apply(whead, &PyTuple::new(py, rest)?)?));
        }
        Ok((one, arg.clone()))
    }

    fn copies_combined(
        &mut self,
        props: &Props,
        repetition: &Repetition,
        mut args: Vec<Bound<'py, Expr>>,
    ) -> PyResult<Vec<Bound<'py, Expr>>> {
        loop {
            let mut counted = Vec::with_capacity(args.len());
            for arg in &args {
                let (count, base) = self.counted_memo(arg, repetition)?;
                counted.push(Copies { count, base, arg: arg.clone() });
            }
            if props.comm {
                sort_by_expr(&mut counted, |c| &c.base)?;
            }
            let mut combined = Vec::with_capacity(counted.len());
            let mut start = 0;
            while start < counted.len() {
                let mut end = start + 1;
                while end < counted.len() && structural_eq(&counted[end].base, &counted[start].base)? {
                    end += 1;
                }
                self.combined(repetition, &counted[start..end], &mut combined)?;
                start = end;
            }
            if props.comm || combined.len() == args.len() {
                return Ok(combined);
            }
            args = combined;
        }
    }

    fn combined(
        &mut self,
        repetition: &Repetition,
        same_base: &[Copies<'py>],
        out: &mut Vec<Bound<'py, Expr>>,
    ) -> PyResult<()> {
        let py = self.py;
        if same_base.len() == 1 {
            out.push(same_base[0].arg.clone());
            return Ok(());
        }
        let base = &same_base[0].base;
        if repetition.written_is_base {
            out.push(base.clone());
            return Ok(());
        }
        let mut defined: Vec<Count<'py>> = Vec::new();
        let mut left_alone = Vec::new();
        for copies in same_base {
            if self.defined_at(repetition, &copies.count, base)? {
                defined.push(copies.count.clone());
            } else {
                left_alone.push(copies.arg.clone());
            }
        }
        let all_args = |out: &mut Vec<Bound<'py, Expr>>| out.extend(same_base.iter().map(|c| c.arg.clone()));
        if defined.len() < 2 {
            all_args(out);
            return Ok(());
        }
        let mut count = defined[0].clone();
        for c in &defined[1..] {
            count = count.add(c, py)?;
        }
        if !self.defined_at(repetition, &count, base)? {
            all_args(out);
            return Ok(());
        }
        let zero = self.kind_value(repetition.count_kind, 0)?;
        if count.equals(&zero, py)? {
            let copy = self.written_as_is(repetition, &count, base)?;
            if self.has_value(&copy)? {
                out.extend(left_alone);
                return Ok(());
            }
        }
        let written = self.written(repetition, &count, base)?;
        out.push(written);
        out.extend(left_alone);
        Ok(())
    }

    fn written_as_is(
        &self,
        repetition: &Repetition,
        count: &Count<'py>,
        base: &Bound<'py, Expr>,
    ) -> PyResult<Bound<'py, Expr>> {
        let py = self.py;
        let literal = self.count_literal(repetition.count_kind, count)?;
        let (whead, _) = parts(repetition.written.get()).unwrap();
        let args = if repetition.count_first { [literal.into_any(), base.clone().into_any()] } else {
            [base.clone().into_any(), literal.into_any()]
        };
        apply(whead.bind(py), &PyTuple::new(py, args)?)
    }

    fn defined_at(&mut self, repetition: &Repetition, count: &Count<'py>, base: &Bound<'py, Expr>) -> PyResult<bool> {
        let py = self.py;
        let (whead, _) = parts(repetition.written.get()).unwrap();
        let Some(domain) = self.domains.get(&(whead.as_ptr() as usize)).cloned() else {
            return Ok(false);
        };
        if !domain.has_symbols {
            self.count_literal(repetition.count_kind, count)?;
            return self.holds_or_true(domain.condition.bind(py));
        }
        let copy = self.written_as_is(repetition, count, base)?;
        let condition = self.domain_of(&domain, &copy)?;
        self.holds_or_true(&condition)
    }

    fn written(&mut self, repetition: &Repetition, count: &Count<'py>, base: &Bound<'py, Expr>) -> PyResult<Bound<'py, Expr>> {
        let one = self.kind_value(repetition.count_kind, 1)?;
        if count.equals(&one, self.py)? {
            return Ok(base.clone());
        }
        let copy = self.written_as_is(repetition, count, base)?;
        let (head, cargs) = parts(copy.get()).unwrap();
        let head = head.bind(self.py).clone();
        let mut args = args_vec(self.py, cargs);
        if self.props_of(&head).is_some_and(|p| p.assoc) {
            args = self.flattened(&head, args)?;
        }
        self.at_node(&head, args, Some(&copy))
    }

    fn domain_of(&self, domain: &Domain, e: &Bound<'py, Expr>) -> PyResult<Bound<'py, Expr>> {
        let py = self.py;
        let condition = domain.condition.bind(py);
        if !domain.has_symbols {
            return Ok(condition.clone());
        }
        let (_, args) = parts(e.get()).unwrap();
        let args = args_vec(py, args);
        let n = domain.params.len().min(args.len());
        self.replace(condition, &domain.params[..n], &args)
    }

    fn replace(&self, e: &Bound<'py, Expr>, params: &[(String, KindRef)], args: &[Bound<'py, Expr>]) -> PyResult<Bound<'py, Expr>> {
        let py = self.py;
        match &e.get().form {
            Form::Symbol { name } => {
                let name = name.bind(py).to_cow()?;
                for (i, (p, kind)) in params.iter().enumerate().rev() {
                    if *p == name && same_kind(*kind, e.get().kind) {
                        return Ok(args[i].clone());
                    }
                }
                Ok(e.clone())
            }
            Form::Apply { head, args: eargs } => {
                let head = self.replace(head.bind(py), params, args)?;
                let mut new_args = Vec::with_capacity(eargs.bind(py).len());
                for a in args_vec(py, eargs) {
                    new_args.push(self.replace(&a, params, args)?);
                }
                apply(&head, &PyTuple::new(py, new_args)?)
            }
            _ => Ok(e.clone()),
        }
    }

    fn holds_or_true(&mut self, condition: &Bound<'py, Expr>) -> PyResult<bool> {
        if condition.is(&self.truth) {
            return Ok(true);
        }
        self.holds(condition)
    }

    fn holds(&mut self, condition: &Bound<'py, Expr>) -> PyResult<bool> {
        let cache_key = if self.ask.is_none() { condition.get().hash } else { None };
        if let Some(h) = cache_key {
            if let Some(entries) = self.holds_cache.get(&h) {
                for (c, result) in entries {
                    if structural_eq(c, condition)? {
                        return Ok(*result);
                    }
                }
            }
        }
        let walked = self.walk(condition)?;
        let result = if walked.is(&self.truth) {
            true
        } else if let Some(ask) = self.ask.clone() {
            let answer = ask.call1((walked,));
            self.user_code_ran();
            answer?.is(PyBool::new(self.py, true))
        } else {
            false
        };
        if let Some(h) = cache_key {
            self.holds_cache.entry(h).or_default().push((condition.clone(), result));
        }
        Ok(result)
    }

    fn has_value(&mut self, e: &Bound<'py, Expr>) -> PyResult<bool> {
        if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" in normalise".as_ptr()) } != 0 {
            return Err(PyErr::fetch(self.py));
        }
        let result = self.has_value_inner(e);
        unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
        result
    }

    fn has_value_inner(&mut self, e: &Bound<'py, Expr>) -> PyResult<bool> {
        let py = self.py;
        let Some((head, args)) = parts(e.get()) else { return Ok(true) };
        if self.is_lambda(e.get()) {
            let args = args_vec(py, args);
            return self.has_value(args.last().unwrap());
        }
        if !matches!(head.get().form, Form::Declared { .. }) {
            return Ok(false);
        }
        let Some(domain) = self.domains.get(&(head.as_ptr() as usize)).cloned() else { return Ok(false) };
        let condition = self.domain_of(&domain, e)?;
        for arg in args_vec(py, args) {
            if !self.has_value(&arg)? {
                return Ok(false);
            }
        }
        self.holds_or_true(&condition)
    }
}

fn compare_checked<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<cmp::Ordering> {
    if !same_kind(a.get().kind, b.get().kind) {
        return Err(different_kinds_are_not_ordered(a, b));
    }
    compare_expressions(a, b)
}

fn insertion_point<'py>(entries: &[Entry<'py>], t: &Bound<'py, Expr>, r_first: bool) -> PyResult<usize> {
    let (mut lo, mut hi) = (0, entries.len());
    while lo < hi {
        let mid = (lo + hi) / 2;
        let order = compare_checked(&entries[mid].arg, t)?;
        if order.is_lt() || (order.is_eq() && r_first) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    Ok(lo)
}

fn contains<'py>(items: &[Bound<'py, Expr>], x: &Bound<'py, Expr>) -> PyResult<bool> {
    for item in items {
        if structural_eq(item, x)? {
            return Ok(true);
        }
    }
    Ok(false)
}

#[pyfunction(name = "_normalise")]
#[pyo3(signature = (e, ask=None))]
pub(crate) fn normalise_py<'py>(e: &Bound<'py, PyAny>, ask: Option<Bound<'py, PyAny>>) -> PyResult<Bound<'py, Expr>> {
    let Ok(e) = e.cast_exact::<Expr>() else {
        return Err(PyTypeError::new_err(format!("normalise expects an expression, got {}", e.repr()?)));
    };
    let ask = match ask {
        Some(a) if a.is_truthy()? => Some(a),
        _ => None,
    };
    let mut normaliser = Normaliser::new(e.py(), ask)?;
    normaliser.walk(e)
}
