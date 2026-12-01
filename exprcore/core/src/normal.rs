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
    repetition: Option<Arc<Repetition>>,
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
static TRUE: Mutex<Option<Py<Expr>>> = Mutex::new(None);

fn key(e: &Bound<'_, Expr>) -> usize {
    e.as_ptr() as usize
}

static VERSION: AtomicUsize = AtomicUsize::new(0);

fn insert<T: Clone>(table: &Table<T>, py: Python<'_>, k: usize, value: T) {
    VERSION.fetch_add(1, Ordering::Relaxed);
    let mut guard = table.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner);
    Arc::make_mut(&mut *guard).insert(k, value);
}

fn clear<T: Clone>(table: &Table<T>, py: Python<'_>) {
    VERSION.fetch_add(1, Ordering::Relaxed);
    *table.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner) = Arc::default();
}

#[pyfunction(name = "_reset_native_table")]
pub(crate) fn reset_native_table(py: Python<'_>, name: &str) -> PyResult<()> {
    match name {
        "properties" => clear(&PROPS, py),
        "domains" => clear(&DOMAINS, py),
        "evaluations" => clear(&EVALUATIONS, py),
        "lambdas" => clear(&LAMBDAS, py),
        _ => return Err(PyValueError::new_err(format!("no native table {name}"))),
    }
    Ok(())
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
    *TRUE.lock_py_attached(py).unwrap_or_else(PoisonError::into_inner) = Some(t);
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
            Some(Arc::new(Repetition {
                written: written.clone().unbind(),
                written_is_base,
                count_kind: count.get().kind,
                count_first,
            }))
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
    raw_args: Bound<'py, PyTuple>,
    args: Vec<Val<'py>>,
    generation: u64,
}

enum Val<'py> {
    Done(Bound<'py, Expr>),
    Sum(Box<Pending<'py>>),
}

struct Taken<'py> {
    entries: Vec<Entry<'py>>,
    literals: usize,
    hashes: FxHashMap<isize, u32>,
}

struct Pending<'py> {
    head: Bound<'py, Expr>,
    entries: Vec<Entry<'py>>,
    orig: Bound<'py, Expr>,
    mode: usize,
    literals: usize,
    hashes: FxHashMap<isize, u32>,
}

pub(crate) struct Normaliser<'py> {
    py: Python<'py>,
    ask: Option<Bound<'py, PyAny>>,
    truth: Bound<'py, Expr>,
    version: usize,
    props: Arc<FxHashMap<usize, Arc<Props>>>,
    domains: Arc<FxHashMap<usize, Arc<Domain>>>,
    evaluations: Arc<FxHashMap<usize, Arc<(Py<Expr>, Py<PyAny>)>>>,
    lambdas: Arc<FxHashMap<usize, Arc<Py<Expr>>>>,
    memo: [FxHashMap<usize, (Bound<'py, Expr>, Bound<'py, Expr>)>; 2],
    mode: usize,
    choice: Option<Choice>,
    chosen: FxHashMap<usize, Option<Arc<Props>>>,
    holds_cache: FxHashMap<isize, Vec<(Bound<'py, Expr>, bool)>>,
    answers: FxHashMap<isize, Vec<(Bound<'py, Expr>, bool)>>,
    valued: FxHashMap<usize, (Bound<'py, Expr>, bool)>,
    generation: u64,
    kind_values: Vec<(usize, i64, Count<'py>)>,
    counted: FxHashMap<(usize, usize, usize), (Bound<'py, Expr>, Count<'py>, Bound<'py, Expr>)>,
    clean: FxHashMap<(usize, usize), (Bound<'py, Expr>, Option<Vec<Entry<'py>>>)>,
    plain: FxHashMap<usize, (Bound<'py, Expr>, bool)>,
    evaluated: FxHashMap<u64, Vec<(Bound<'py, Expr>, Vec<Bound<'py, Expr>>, Option<Bound<'py, Expr>>)>>,
}

pub(crate) struct Choice {
    properties: Option<(bool, Vec<(String, Option<Vec<Py<Expr>>>)>)>,
    functions: Option<(bool, Vec<(Py<Expr>, Option<Vec<String>>)>)>,
}

const NAMES: [&str; 5] = ["is_associative", "is_commutative", "identity_element", "absorbing_element", "repetition"];

struct Entry<'py> {
    arg: Bound<'py, Expr>,
    base: Bound<'py, Expr>,
    hash: isize,
}

fn sort_exprs<'py>(items: &mut [Bound<'py, Expr>]) -> PyResult<()> {
    if items.len() > 8 && sort_symbols(items)? {
        return Ok(());
    }
    sort_by_expr(items, |e| e)
}

fn sort_symbols<'py>(items: &mut [Bound<'py, Expr>]) -> PyResult<bool> {
    let kind = items[0].get().kind;
    let mut names = Vec::with_capacity(items.len());
    for item in items.iter() {
        match &item.get().form {
            Form::Symbol { name } if same_kind(item.get().kind, kind) => names.push(name.bind(item.py()).clone()),
            _ => return Ok(false),
        }
    }
    let texts = names.iter().map(|n| n.to_cow()).collect::<PyResult<Vec<_>>>()?;
    if texts.windows(2).all(|w| w[0] <= w[1]) {
        return Ok(true);
    }
    let mut order: Vec<usize> = (0..items.len()).collect();
    order.sort_by(|&a, &b| texts[a].cmp(&texts[b]));
    let sorted: Vec<Bound<'py, Expr>> = order.iter().map(|&i| items[i].clone()).collect();
    items.clone_from_slice(&sorted);
    Ok(true)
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
    pub(crate) fn new(py: Python<'py>, ask: Option<Bound<'py, PyAny>>, choice: Option<Choice>) -> PyResult<Self> {
        let version = VERSION.load(Ordering::Relaxed);
        let truth = TRUE
            .lock_py_attached(py)
            .unwrap_or_else(PoisonError::into_inner)
            .as_ref()
            .ok_or_else(|| PyValueError::new_err("normalise is not set up"))?
            .bind(py)
            .clone();
        Ok(Normaliser {
            py,
            ask,
            truth,
            version,
            props: snapshot(&PROPS, py),
            domains: snapshot(&DOMAINS, py),
            evaluations: snapshot(&EVALUATIONS, py),
            lambdas: snapshot(&LAMBDAS, py),
            memo: [FxHashMap::default(), FxHashMap::default()],
            mode: usize::from(choice.is_some()),
            choice,
            chosen: FxHashMap::default(),
            holds_cache: FxHashMap::default(),
            answers: FxHashMap::default(),
            valued: FxHashMap::default(),
            generation: 0,
            kind_values: Vec::new(),
            counted: FxHashMap::default(),
            clean: FxHashMap::default(),
            evaluated: FxHashMap::default(),
            plain: FxHashMap::default(),
        })
    }

    fn user_code_ran(&mut self) {
        self.generation += 1;
        self.memo[0].clear();
        self.memo[1].clear();
    }

    fn props_of(&mut self, head: &Bound<'py, Expr>) -> PyResult<Option<Arc<Props>>> {
        let every = self.props.get(&key(head)).cloned();
        if self.mode == 0 {
            return Ok(every);
        }
        if let Some(chosen) = self.chosen.get(&key(head)) {
            return Ok(chosen.clone());
        }
        let chosen = match every {
            None => None,
            Some(p) => {
                let mut allowed = [false; 5];
                for (i, name) in NAMES.iter().enumerate() {
                    allowed[i] = self.allows(head, name)?;
                }
                let py = self.py;
                let q = Props {
                    _function: p._function.clone_ref(py),
                    assoc: p.assoc && allowed[0],
                    comm: p.comm && allowed[1],
                    identity: p.identity.as_ref().filter(|_| allowed[2]).map(|e| e.clone_ref(py)),
                    absorbing: p.absorbing.as_ref().filter(|_| allowed[3]).map(|e| e.clone_ref(py)),
                    repetition: p.repetition.as_ref().filter(|_| allowed[4]).cloned(),
                };
                if !q.assoc && !q.comm && q.identity.is_none() && q.absorbing.is_none() && q.repetition.is_none() {
                    None
                } else {
                    Some(Arc::new(q))
                }
            }
        };
        self.chosen.insert(key(head), chosen.clone());
        Ok(chosen)
    }

    fn allows(&self, function: &Bound<'py, Expr>, name: &str) -> PyResult<bool> {
        let py = self.py;
        let choice = self.choice.as_ref().unwrap();
        if let Some((keep, items)) = &choice.properties {
            let mut mentioned = false;
            if let Some((_, narrowed)) = items.iter().find(|(n, _)| n == name) {
                mentioned = match narrowed {
                    None => true,
                    Some(functions) => {
                        let mut found = false;
                        for f in functions {
                            if structural_eq(f.bind(py), function)? {
                                found = true;
                                break;
                            }
                        }
                        found
                    }
                };
            }
            if mentioned != *keep {
                return Ok(false);
            }
        }
        if let Some((keep, items)) = &choice.functions {
            let mut mentioned = false;
            for (f, narrowed) in items {
                if structural_eq(f.bind(py), function)? {
                    mentioned = match narrowed {
                        None => true,
                        Some(names) => names.iter().any(|n| n == name),
                    };
                    break;
                }
            }
            if mentioned != *keep {
                return Ok(false);
            }
        }
        Ok(true)
    }

    fn evaluates(&self, function: &Bound<'py, Expr>) -> PyResult<bool> {
        if self.mode == 0 {
            return Ok(true);
        }
        let Some((keep, items)) = &self.choice.as_ref().unwrap().functions else { return Ok(true) };
        let py = self.py;
        for (f, narrowed) in items {
            if structural_eq(f.bind(py), function)? {
                return Ok(if *keep { true } else { narrowed.is_some() });
            }
        }
        Ok(!*keep)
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
        self.memo[self.mode].get(&key(e)).map(|(_, v)| v.clone())
    }

    fn new_frame(&self, node: Bound<'py, Expr>) -> Frame<'py> {
        let (_, args) = parts(node.get()).unwrap();
        let raw_args = args.bind(self.py).clone();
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
                Some(unsafe { top.raw_args.get_item_unchecked(top.args.len()).cast_into_unchecked::<Expr>() })
            } else {
                None
            };
            let value = match child {
                Some(child) => match self.quick(&child) {
                    Some(done) => Val::Done(done),
                    None => {
                        let frame = self.new_frame(child);
                        stack.push(frame);
                        continue;
                    }
                },
                None => {
                    let mut frame = stack.pop().unwrap();
                    let mut value = self.finish(&mut frame)?;
                    if stack.is_empty() {
                        return self.materialise(value);
                    }
                    let unshared = matches!(&value, Val::Sum(p) if p.orig.is(&frame.node))
                        && unsafe { pyo3::ffi::Py_REFCNT(frame.node.as_ptr()) } == 3;
                    if !unshared {
                        let done = self.materialise(value)?;
                        let held = 2 + isize::from(done.is(&frame.node));
                        let shared = unsafe { pyo3::ffi::Py_REFCNT(frame.node.as_ptr()) } > held;
                        if shared && frame.generation == self.generation {
                            self.memo[self.mode].insert(key(&frame.node), (frame.node.clone(), done.clone()));
                        }
                        value = Val::Done(done);
                    }
                    value
                }
            };
            let top = stack.last_mut().unwrap();
            if top.head.is_none() {
                top.head = Some(self.materialise(value)?);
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

    fn refresh(&mut self) -> bool {
        let version = VERSION.load(Ordering::Relaxed);
        if version == self.version {
            return false;
        }
        let py = self.py;
        self.version = version;
        self.props = snapshot(&PROPS, py);
        self.domains = snapshot(&DOMAINS, py);
        self.evaluations = snapshot(&EVALUATIONS, py);
        self.lambdas = snapshot(&LAMBDAS, py);
        self.chosen.clear();
        self.holds_cache.clear();
        self.answers.clear();
        self.valued.clear();
        true
    }

    fn materialise(&mut self, value: Val<'py>) -> PyResult<Bound<'py, Expr>> {
        match value {
            Val::Done(done) => Ok(done),
            Val::Sum(pending) => {
                let Pending { head, entries, orig, mode, .. } = *pending;
                let result = self.build_entries(&head, &entries, &orig)?;
                self.clean.entry((key(&result), mode)).or_insert_with(|| (result.clone(), Some(entries)));
                Ok(result)
            }
        }
    }

    fn finish(&mut self, frame: &mut Frame<'py>) -> PyResult<Val<'py>> {
        let head = frame.head.clone().unwrap();
        if head.get().hash.is_none() {
            return Err(PyTypeError::new_err("cannot use 'exprcore.Expr' as a dict key (unhashable literal in expression)"));
        }
        let mut vals = std::mem::take(&mut frame.args);
        let assoc = self.props_of(&head)?.is_some_and(|p| p.assoc);
        if assoc {
            if let Some(done) = self.incremental(&head, &mut vals, &frame.node)? {
                return Ok(done);
            }
        }
        let mut args = Vec::with_capacity(vals.len());
        for v in vals {
            args.push(self.materialise(v)?);
        }
        if assoc {
            args = self.flattened(&head, args)?;
        }
        Ok(Val::Done(self.at_node(&head, args, Some(&frame.node))?))
    }

    fn at_node(
        &mut self,
        head: &Bound<'py, Expr>,
        args: Vec<Bound<'py, Expr>>,
        orig: Option<&Bound<'py, Expr>>,
    ) -> PyResult<Bound<'py, Expr>> {
        if self.evaluates(head)? {
            if let Some(literal) = self.evaluate(head, &args)? {
                return Ok(literal);
            }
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
        let mut cache_key = if args.iter().all(is_plain) { Some(mix(0, key(head))) } else { None };
        for a in args {
            cache_key = match (cache_key, a.get().hash) {
                (Some(h), Some(ah)) => Some(mix(h, ah as usize)),
                _ => None,
            };
        }
        if let Some(h) = cache_key {
            if let Some(seen) = self.evaluated.get(&h) {
                for (f, fargs, result) in seen {
                    if f.is(head) && fargs.len() == args.len() {
                        let mut same = true;
                        for (x, y) in fargs.iter().zip(args) {
                            if !structural_eq(x, y)? {
                                same = false;
                                break;
                            }
                        }
                        if same {
                            return Ok(result.clone());
                        }
                    }
                }
            }
        }
        let function = function.clone_ref(py);
        let result = function.bind(py).call1(PyTuple::new(py, args)?);
        let _ = self.refresh();
        let result = result?;
        let remember = |this: &mut Self, value: Option<Bound<'py, Expr>>| {
            if let Some(h) = cache_key {
                this.evaluated.entry(h).or_default().push((head.clone(), args.to_vec(), value));
            }
        };
        if result.is_none() {
            remember(self, None);
            return Ok(None);
        }
        let output = signature_output(head.get());
        match result.cast_exact::<Expr>() {
            Ok(e) if output.is_some_and(|o| same_kind(e.get().kind, o)) => {
                remember(self, Some(e.clone()));
                Ok(Some(e.clone()))
            }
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
        let Some(props) = self.props_of(head)? else {
            return self.build(head, args, orig);
        };
        if props.comm {
            sort_exprs(&mut args)?;
        }
        if !props.assoc && args.len() != 2 {
            return self.build(head, args, orig);
        }
        let (mut args, literals_folded) = self.literals_folded(head, &props, args)?;
        if self.absorbed(&props, &args)? {
            return Ok(props.absorbing.as_ref().unwrap().bind(py).clone());
        }
        args = self.without_identity(&props, args)?;
        if let Some(repetition) = &props.repetition {
            let before = args.clone();
            args = self.copies_combined_beside_literals(&props, repetition, args, literals_folded)?;
            if props.comm {
                sort_exprs(&mut args)?;
            }
            let (folded, copies_folded) = self.literals_folded(head, &props, args)?;
            args = folded;
            if literals_folded && !copies_folded {
                args = self.copies_combined(&props, repetition, args)?;
                if props.comm {
                    sort_exprs(&mut args)?;
                }
            }
            if !same_list(&args, &before)? && self.absorbed(&props, &args)? {
                return Ok(props.absorbing.as_ref().unwrap().bind(py).clone());
            }
            args = self.without_identity(&props, args)?;
        }
        if args.is_empty() {
            if let Some(identity) = &props.identity {
                return Ok(identity.bind(py).clone());
            }
            if let Some(literal) = self.evaluate(head, &[])? {
                return Ok(literal);
            }
            return self.build(head, args, orig);
        }
        if args.len() == 1 {
            return Ok(args.pop().unwrap());
        }
        let result = self.build(head, args, orig)?;
        if props.comm && props.assoc {
            if let Some(repetition) = &props.repetition {
                let _ = repetition;
                self.note_if_clean(&result);
            }
        }
        Ok(result)
    }

    fn absorbed(&mut self, props: &Props, args: &[Bound<'py, Expr>]) -> PyResult<bool> {
        let py = self.py;
        let Some(absorbing) = &props.absorbing else { return Ok(false) };
        let absorbing = absorbing.bind(py).clone();
        if !contains(args, &absorbing)? {
            return Ok(false);
        }
        let mut others: Vec<Bound<'py, Expr>> = Vec::new();
        let mut seen: FxHashMap<isize, Vec<usize>> = FxHashMap::default();
        for arg in args {
            let Some(hash) = arg.get().hash else {
                return Err(PyTypeError::new_err("cannot use 'exprcore.Expr' as a dict key (unhashable literal in expression)"));
            };
            let same_hash = seen.entry(hash).or_default();
            let mut found = false;
            for &i in same_hash.iter() {
                if structural_eq(&others[i], arg)? {
                    found = true;
                    break;
                }
            }
            if !found {
                same_hash.push(others.len());
                others.push(arg.clone());
            }
        }
        for other in &others {
            if structural_eq(other, &absorbing).map_err(|e| in_generator(py, e))? {
                continue;
            }
            if !self.has_value(other).map_err(|e| in_generator(py, e))? {
                return Ok(false);
            }
        }
        Ok(true)
    }

    fn without_identity(&mut self, props: &Props, args: Vec<Bound<'py, Expr>>) -> PyResult<Vec<Bound<'py, Expr>>> {
        let py = self.py;
        let Some(identity) = &props.identity else { return Ok(args) };
        let identity = identity.bind(py).clone();
        if !(contains(&args, &identity)? && self.has_value(&identity)?) {
            return Ok(args);
        }
        let mut kept = Vec::with_capacity(args.len());
        for arg in args {
            if !structural_eq(&arg, &identity)? {
                kept.push(arg);
            }
        }
        Ok(kept)
    }

    fn literals_folded(
        &mut self,
        head: &Bound<'py, Expr>,
        props: &Props,
        args: Vec<Bound<'py, Expr>>,
    ) -> PyResult<(Vec<Bound<'py, Expr>>, bool)> {
        if !props.assoc || !self.evaluations.contains_key(&key(head)) {
            return Ok((args, false));
        }
        let mut runs: Vec<Vec<Bound<'py, Expr>>> = Vec::new();
        if props.comm {
            runs.push(args);
        } else {
            let mut last: Option<bool> = None;
            for arg in args {
                let literal = is_literal(&arg);
                if last == Some(literal) {
                    runs.last_mut().unwrap().push(arg);
                } else {
                    runs.push(vec![arg]);
                    last = Some(literal);
                }
            }
        }
        let mut folded = Vec::new();
        let mut all_folded = true;
        for run in runs {
            let literals: Vec<Bound<'py, Expr>> = run.iter().filter(|a| is_literal(a)).cloned().collect();
            let literal = if literals.len() > 1 { self.evaluate(head, &literals)? } else { None };
            match literal {
                Some(literal) if is_literal(&literal) => {
                    folded.push(literal);
                    folded.extend(run.into_iter().filter(|a| !is_literal(a)));
                }
                _ => {
                    all_folded = all_folded && literals.len() < 2;
                    folded.extend(run);
                }
            }
        }
        if props.comm {
            sort_exprs(&mut folded)?;
        }
        Ok((folded, all_folded))
    }

    fn copies_combined_beside_literals(
        &mut self,
        props: &Props,
        repetition: &Repetition,
        args: Vec<Bound<'py, Expr>>,
        literals_folded: bool,
    ) -> PyResult<Vec<Bound<'py, Expr>>> {
        if !literals_folded {
            return self.copies_combined(props, repetition, args);
        }
        if props.comm {
            let (mut literals, others): (Vec<_>, Vec<_>) = args.into_iter().partition(is_literal);
            literals.extend(self.copies_combined(props, repetition, others)?);
            return Ok(literals);
        }
        let mut combined = Vec::new();
        let mut run: Vec<Bound<'py, Expr>> = Vec::new();
        let mut run_literal = false;
        for arg in args {
            let literal = is_literal(&arg);
            if !run.is_empty() && literal != run_literal {
                let done = std::mem::take(&mut run);
                if run_literal {
                    combined.extend(done);
                } else {
                    combined.extend(self.copies_combined(props, repetition, done)?);
                }
            }
            run_literal = literal;
            run.push(arg);
        }
        if !run.is_empty() {
            if run_literal {
                combined.extend(run);
            } else {
                combined.extend(self.copies_combined(props, repetition, run)?);
            }
        }
        Ok(combined)
    }

    fn counted_memo(&mut self, arg: &Bound<'py, Expr>, repetition: &Repetition) -> PyResult<(Count<'py>, Bound<'py, Expr>)> {
        if repetition.written_is_base {
            return Ok((Count::Int(1), arg.clone()));
        }
        let written_head = parts(repetition.written.bind(self.py).get()).map(|(h, _)| h.as_ptr());
        match parts(arg.get()) {
            Some((h, _)) if Some(h.as_ptr()) == written_head => {}
            Some(_) => {}
            None => return Ok((self.kind_value(repetition.count_kind, 1)?, arg.clone())),
        }
        let k = (key(arg), repetition as *const Repetition as usize, self.mode);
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
        if !elements_plain(self.py, props) || !args.iter().all(|a| self.plain_memo(a)) {
            return Ok(None);
        }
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

    fn plain_memo(&mut self, root: &Bound<'py, Expr>) -> bool {
        let py = self.py;
        let Form::Apply { .. } = &root.get().form else { return is_plain(root) };
        if let Some((_, v)) = self.plain.get(&key(root)) {
            return *v;
        }
        let mut result = true;
        let mut visited: FxHashMap<usize, ()> = FxHashMap::default();
        let mut pending = vec![root.clone()];
        while let Some(e) = pending.pop() {
            match &e.get().form {
                Form::Apply { head, args } => {
                    if let Some((_, v)) = self.plain.get(&key(&e)) {
                        if !*v {
                            result = false;
                            break;
                        }
                        continue;
                    }
                    if visited.insert(key(&e), ()).is_some() {
                        continue;
                    }
                    pending.push(head.bind(py).clone());
                    pending.extend(args_vec(py, args));
                }
                _ => {
                    if !is_plain(&e) {
                        result = false;
                        break;
                    }
                }
            }
        }
        self.plain.insert(key(root), (root.clone(), result));
        result
    }

    fn note_if_clean(&mut self, result: &Bound<'py, Expr>) {
        self.clean.entry((key(result), self.mode)).or_insert_with(|| (result.clone(), None));
    }

    fn is_clean(&mut self, v: &Val<'py>) -> PyResult<bool> {
        let b = match v {
            Val::Sum(p) => return Ok(p.mode == self.mode),
            Val::Done(b) => b,
        };
        let k = (key(b), self.mode);
        match self.clean.get(&k) {
            None => return Ok(false),
            Some((_, Some(_))) => return Ok(true),
            Some((_, None)) => {}
        }
        let (rhead, rargs) = parts(b.get()).unwrap();
        let props = self.props_of(rhead.bind(self.py))?;
        let found = match props.as_ref().and_then(|p| p.repetition.as_ref().map(|r| (p, r))) {
            Some((props, repetition)) => {
                let rargs = args_vec(self.py, rargs);
                self.entries_if_clean(props, repetition, &rargs)?
            }
            None => None,
        };
        match found {
            Some(entries) => {
                self.clean.insert(k, (b.clone(), Some(entries)));
                Ok(true)
            }
            None => {
                self.clean.remove(&k);
                Ok(false)
            }
        }
    }

    fn incremental(
        &mut self,
        head: &Bound<'py, Expr>,
        vals: &mut Vec<Val<'py>>,
        orig: &Bound<'py, Expr>,
    ) -> PyResult<Option<Val<'py>>> {
        let py = self.py;
        if vals.len() != 2 {
            return Ok(None);
        }
        let Some(props) = self.props_of(head)? else { return Ok(None) };
        let Some(repetition) = &props.repetition else { return Ok(None) };
        if !(props.comm && props.assoc) {
            return Ok(None);
        }
        let mode = self.mode;
        let (r_first, ri) = if self.is_clean(&vals[0])? {
            (true, 0)
        } else if self.is_clean(&vals[1])? {
            (false, 1)
        } else {
            return Ok(None);
        };
        let ti = 1 - ri;
        if let Val::Sum(_) = &vals[ti] {
            let v = std::mem::replace(&mut vals[ti], Val::Done(head.clone()));
            vals[ti] = Val::Done(self.materialise(v)?);
        }
        let Val::Done(t) = &vals[ti] else { unreachable!() };
        let t = t.clone();
        if !self.plain_memo(&t) || !elements_plain(py, &props) {
            return Ok(None);
        }
        let rhead_ok = match &vals[ri] {
            Val::Sum(p) => p.head.is(head),
            Val::Done(b) => parts(b.get()).is_some_and(|(h, _)| h.is(head)),
        };
        if !rhead_ok {
            return Ok(None);
        }
        if let Some((thead, _)) = parts(t.get()) {
            if structural_eq(thead.bind(py), head)? {
                return Ok(None);
            }
        }
        let t_literal = matches!(t.get().form, Form::Literal { .. });
        let folds = self.evaluations.contains_key(&key(head));
        if folds {
            let (r_literals, r_len) = match &vals[ri] {
                Val::Sum(p) => (p.literals, p.entries.len()),
                Val::Done(b) => match self.clean.get(&(key(b), mode)) {
                    Some((_, Some(e))) => (e.iter().filter(|e| is_literal(&e.arg)).count(), e.len()),
                    _ => return Ok(None),
                },
            };
            if t_literal && r_literals == r_len {
                return Ok(None);
            }
            if r_literals > 1 || (t_literal && r_literals > 0) {
                return Ok(None);
            }
        }
        if let Some(absorbing) = &props.absorbing {
            if structural_eq(&t, absorbing.bind(py))? {
                return Ok(None);
            }
        }
        if let Some(identity) = &props.identity {
            let identity = identity.bind(py).clone();
            if structural_eq(&t, &identity)? {
                if self.has_value(&identity)? {
                    return Ok(Some(vals.swap_remove(ri)));
                }
                return Ok(None);
            }
        }
        let (t_count, t_base) = self.counted_memo(&t, repetition)?;
        let Some(t_hash) = t_base.get().hash else { return Ok(None) };
        let mut matched = None;
        let mut collides = false;
        {
            let entries: &[Entry<'py>] = match &vals[ri] {
                Val::Sum(p) if !p.hashes.contains_key(&t_hash) => &[],
                Val::Sum(p) => &p.entries,
                Val::Done(b) => match self.clean.get(&(key(b), mode)) {
                    Some((_, Some(e))) => e,
                    _ => return Ok(None),
                },
            };
            for (j, e) in entries.iter().enumerate() {
                if e.hash == t_hash && structural_eq(&e.base, &t_base)? {
                    if folds && (t_literal || is_literal(&e.arg)) {
                        collides = true;
                        continue;
                    }
                    matched = Some((j, e.arg.clone(), e.base.clone()));
                    break;
                }
            }
        }
        let Some((j, other_arg, other_base)) = matched else {
            let Some(mut taken) = self.take_entries(vals, ri) else { return Ok(None) };
            let position = insertion_point(&taken.entries, &t, r_first)?;
            taken.entries.insert(position, Entry { arg: t.clone(), base: t_base, hash: t_hash });
            if collides {
                return Ok(Some(Val::Done(self.build_entries(head, &taken.entries, orig)?)));
            }
            *taken.hashes.entry(t_hash).or_insert(0) += 1;
            taken.literals += usize::from(t_literal);
            return Ok(Some(self.pending(head, taken, orig)));
        };
        if self.ask.is_some() {
            return Ok(None);
        }
        let (o_count, _) = self.counted_memo(&other_arg, repetition)?;
        let order = compare_checked(&other_arg, &t)?;
        let other_first = order.is_lt() || (order.is_eq() && r_first);
        let o = Copies { count: o_count, base: other_base, arg: other_arg.clone() };
        let n = Copies { count: t_count, base: t_base, arg: t.clone() };
        let members = if other_first { [o, n] } else { [n, o] };
        let mut out = Vec::new();
        self.combined(repetition, &members, &mut out)?;
        for w in &out {
            if is_literal(w) || !self.plain_memo(w) || self.excluded(&props, w)? {
                return Ok(None);
            }
        }
        let still_there = match &vals[ri] {
            Val::Sum(p) => p.entries.get(j).is_some_and(|e| e.arg.is(&other_arg)),
            Val::Done(b) => self
                .clean
                .get(&(key(b), mode))
                .is_some_and(|(_, e)| e.as_ref().and_then(|e| e.get(j)).is_some_and(|e| e.arg.is(&other_arg))),
        };
        if !still_there {
            return Ok(None);
        }
        let Some(mut taken) = self.take_entries(vals, ri) else { return Ok(None) };
        let removed = taken.entries.remove(j);
        taken.literals -= usize::from(is_literal(&removed.arg));
        if let Some(c) = taken.hashes.get_mut(&removed.hash) {
            *c -= 1;
            if *c == 0 {
                taken.hashes.remove(&removed.hash);
            }
        }
        let mut clean = true;
        for w in out {
            let position = insertion_point(&taken.entries, &w, true)?;
            let mut entry = Entry { arg: w.clone(), base: w.clone(), hash: 0 };
            if clean {
                if self.excluded(&props, &w)? {
                    clean = false;
                } else {
                    let (_, base) = self.counted_memo(&w, repetition)?;
                    match base.get().hash {
                        None => clean = false,
                        Some(hash) => {
                            for e in taken.entries.iter() {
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
            if clean {
                *taken.hashes.entry(entry.hash).or_insert(0) += 1;
                taken.literals += usize::from(is_literal(&entry.arg));
            }
            taken.entries.insert(position, entry);
        }
        let entries = &mut taken.entries;
        if entries.is_empty() {
            if let Some(identity) = &props.identity {
                return Ok(Some(Val::Done(identity.bind(py).clone())));
            }
        }
        if entries.len() == 1 {
            return Ok(Some(Val::Done(entries.pop().unwrap().arg)));
        }
        if !clean {
            return Ok(Some(Val::Done(self.build_entries(head, entries, orig)?)));
        }
        Ok(Some(self.pending(head, taken, orig)))
    }

    fn pending(&self, head: &Bound<'py, Expr>, taken: Taken<'py>, orig: &Bound<'py, Expr>) -> Val<'py> {
        let Taken { entries, literals, hashes } = taken;
        Val::Sum(Box::new(Pending { head: head.clone(), entries, orig: orig.clone(), mode: self.mode, literals, hashes }))
    }

    fn take_entries(&mut self, vals: &mut Vec<Val<'py>>, ri: usize) -> Option<Taken<'py>> {
        if let Val::Done(b) = &vals[ri] {
            let (_, entries) = self.clean.remove(&(key(b), self.mode))?;
            let entries = entries?;
            let literals = entries.iter().filter(|e| is_literal(&e.arg)).count();
            let mut hashes = FxHashMap::default();
            for e in &entries {
                *hashes.entry(e.hash).or_insert(0) += 1;
            }
            return Some(Taken { entries, literals, hashes });
        }
        let Val::Sum(p) = vals.swap_remove(ri) else { unreachable!() };
        let Pending { entries, literals, hashes, .. } = *p;
        Some(Taken { entries, literals, hashes })
    }

    fn build_entries(&self, head: &Bound<'py, Expr>, entries: &[Entry<'py>], orig: &Bound<'py, Expr>) -> PyResult<Bound<'py, Expr>> {
        if let Some((h, oargs)) = parts(orig.get()) {
            let oargs = oargs.bind(self.py);
            if h.is(head) && oargs.len() == entries.len() && oargs.iter().zip(entries).all(|(a, e)| a.is(&e.arg)) {
                return Ok(orig.clone());
            }
        }
        apply(head, &PyTuple::new(self.py, entries.iter().map(|e| &e.arg))?)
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
        let fprops = self.props_of(whead)?;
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
        if self.props_of(&head)?.is_some_and(|p| p.assoc) {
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
        let cache_key = condition.get().hash;
        if let Some(h) = cache_key {
            if let Some(entries) = self.holds_cache.get(&h) {
                for (c, result) in entries {
                    if structural_eq(c, condition)? {
                        return Ok(*result);
                    }
                }
            }
        }
        let mode = std::mem::replace(&mut self.mode, 0);
        let walked = self.walk(condition);
        self.mode = mode;
        let walked = walked?;
        let result = if walked.is(&self.truth) {
            true
        } else if let Some(ask) = self.ask.clone() {
            let walked_key = walked.get().hash;
            let mut known = None;
            if let Some(h) = walked_key {
                if let Some(entries) = self.answers.get(&h) {
                    for (c, answer) in entries {
                        if structural_eq(c, &walked)? {
                            known = Some(*answer);
                            break;
                        }
                    }
                }
            }
            match known {
                Some(answer) => answer,
                None => {
                    let answer = ask.call1((walked.clone(),));
                    if self.refresh() {
                        self.user_code_ran();
                    }
                    let answer = answer?.is(PyBool::new(self.py, true));
                    if let Some(h) = walked_key {
                        self.answers.entry(h).or_default().push((walked, answer));
                    }
                    answer
                }
            }
        } else {
            false
        };
        if let Some(h) = cache_key {
            self.holds_cache.entry(h).or_default().push((condition.clone(), result));
        }
        Ok(result)
    }

    fn has_value(&mut self, e: &Bound<'py, Expr>) -> PyResult<bool> {
        let Form::Apply { .. } = &e.get().form else { return Ok(true) };
        if let Some((_, known)) = self.valued.get(&key(e)) {
            return Ok(*known);
        }
        let version = self.version;
        let result = self.has_value_checked(e)?;
        if self.version == version {
            self.valued.insert(key(e), (e.clone(), result));
        }
        Ok(result)
    }

    fn has_value_checked(&mut self, e: &Bound<'py, Expr>) -> PyResult<bool> {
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
            if !self.has_value(&arg).map_err(|e| in_generator(py, e))? {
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

fn in_generator(py: Python<'_>, error: PyErr) -> PyErr {
    if !error.is_instance_of::<pyo3::exceptions::PyStopIteration>(py) {
        return error;
    }
    let replaced = pyo3::exceptions::PyRuntimeError::new_err("generator raised StopIteration");
    replaced.set_cause(py, Some(error));
    replaced
}

static FRACTION: PyOnceLock<Py<PyAny>> = PyOnceLock::new();

fn plain_value(value: &Bound<'_, PyAny>) -> bool {
    let py = value.py();
    if value.is_exact_instance_of::<PyInt>()
        || value.is_exact_instance_of::<PyString>()
        || value.is_exact_instance_of::<pyo3::types::PyFloat>()
        || value.is_exact_instance_of::<PyBool>()
    {
        return true;
    }
    let fraction = FRACTION.get_or_init(py, || {
        py.import("fractions").and_then(|m| m.getattr("Fraction")).map(|f| f.unbind()).unwrap_or_else(|_| py.None())
    });
    value.get_type().is(fraction.bind(py))
}

fn is_plain(e: &Bound<'_, Expr>) -> bool {
    let py = e.py();
    let mut pending = vec![e.clone()];
    while let Some(e) = pending.pop() {
        match &e.get().form {
            Form::Literal { value } => {
                if e.get().kind.literal_sort_key.get(py).is_some() || !plain_value(value.bind(py)) {
                    return false;
                }
            }
            Form::Apply { head, args } => {
                pending.push(head.bind(py).clone());
                pending.extend(args_vec(py, args));
            }
            _ => {}
        }
    }
    true
}

fn elements_plain(py: Python<'_>, props: &Props) -> bool {
    [&props.absorbing, &props.identity].into_iter().flatten().all(|e| is_plain(e.bind(py)))
}

fn is_literal(e: &Bound<'_, Expr>) -> bool {
    matches!(e.get().form, Form::Literal { .. })
}

fn same_list<'py>(a: &[Bound<'py, Expr>], b: &[Bound<'py, Expr>]) -> PyResult<bool> {
    if a.len() != b.len() {
        return Ok(false);
    }
    for (x, y) in a.iter().zip(b) {
        if !structural_eq(x, y)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn contains<'py>(items: &[Bound<'py, Expr>], x: &Bound<'py, Expr>) -> PyResult<bool> {
    for item in items {
        if structural_eq(item, x)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn native_choice(choice: &Bound<'_, PyAny>) -> PyResult<Choice> {
    let (properties, functions): (Option<Bound<'_, PyAny>>, Option<Bound<'_, PyAny>>) = choice.extract()?;
    let properties = match properties {
        None => None,
        Some(axis) => {
            let (keep, items): (bool, Vec<(String, Option<Vec<Py<Expr>>>)>) = axis.extract()?;
            Some((keep, items))
        }
    };
    let functions = match functions {
        None => None,
        Some(axis) => {
            let (keep, items): (bool, Vec<(Bound<'_, PyAny>, Option<Vec<String>>)>) = axis.extract()?;
            let mut out = Vec::new();
            for (f, names) in items {
                match f.cast_into::<Expr>() {
                    Ok(f) => out.push((f.unbind(), names)),
                    Err(_) => continue,
                }
            }
            Some((keep, out))
        }
    };
    Ok(Choice { properties, functions })
}

#[pyfunction(name = "_normalise")]
#[pyo3(signature = (e, ask=None, choice=None))]
pub(crate) fn normalise_py<'py>(
    e: &Bound<'py, PyAny>,
    ask: Option<Bound<'py, PyAny>>,
    choice: Option<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, Expr>> {
    let Ok(e) = e.cast_exact::<Expr>() else {
        return Err(PyTypeError::new_err(format!("normalise expects an expression, got {}", e.repr()?)));
    };
    let ask = match ask {
        Some(a) if a.is_truthy()? => Some(a),
        _ => None,
    };
    let choice = match choice {
        Some(c) if !c.is_none() => Some(native_choice(&c)?),
        _ => None,
    };
    if !matches!(e.get().form, Form::Apply { .. }) {
        return Ok(e.clone());
    }
    let mut normaliser = Normaliser::new(e.py(), ask, choice)?;
    normaliser.walk(e)
}
