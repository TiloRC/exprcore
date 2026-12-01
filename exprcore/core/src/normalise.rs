use std::cell::{Cell, RefCell};
use std::cmp;
use std::collections::HashMap;

use pyo3::exceptions::{
    PyIndexError, PyKeyError, PyRecursionError, PyRuntimeError, PyStopIteration, PyTypeError,
};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyDict, PyInt, PyList, PyString, PyTuple};

use super::{
    apply, call_kind, compare_expressions, different_kinds_are_not_ordered, kind_tuple, same_kind,
    structural_eq, without_python, Expr, Form, KindRef, PROPERTIES,
};

const HELPER_FRAMES: usize = 4;
const HOLDS_FRAMES: usize = 1;
const ASK_FRAMES: usize = 2;
const ABSORBED_FRAMES: usize = 2;

fn python_frames() -> usize {
    let mut frames = 0;
    let mut frame = unsafe { pyo3::ffi::PyEval_GetFrame() };
    if !frame.is_null() {
        unsafe { pyo3::ffi::Py_INCREF(frame.cast()) };
    }
    while !frame.is_null() {
        frames += 1;
        let back = unsafe { pyo3::ffi::PyFrame_GetBack(frame) };
        unsafe { pyo3::ffi::Py_DECREF(frame.cast()) };
        frame = back;
    }
    frames
}

pub(crate) struct Properties {
    is_associative: bool,
    is_commutative: bool,
    identity_element: Option<Py<Expr>>,
    absorbing_element: Option<Py<Expr>>,
    repetition: Option<Py<Expr>>,
}

type E<'py> = Bound<'py, Expr>;

#[derive(Default, Clone)]
struct Props<'py> {
    is_associative: bool,
    is_commutative: bool,
    identity_element: Option<E<'py>>,
    absorbing_element: Option<E<'py>>,
    repetition: Option<E<'py>>,
}

impl Properties {
    fn bind<'py>(&self, py: Python<'py>) -> Props<'py> {
        let bound = |e: &Option<Py<Expr>>| e.as_ref().map(|e| e.bind(py).clone());
        Props {
            is_associative: self.is_associative,
            is_commutative: self.is_commutative,
            identity_element: bound(&self.identity_element),
            absorbing_element: bound(&self.absorbing_element),
            repetition: bound(&self.repetition),
        }
    }
}

struct Copies<'py> {
    count: Bound<'py, PyAny>,
    base: E<'py>,
    arg: E<'py>,
}

fn guarded<T>(py: Python<'_>, f: impl FnOnce() -> PyResult<T>) -> PyResult<T> {
    if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while normalising".as_ptr()) } != 0 {
        return Err(PyErr::fetch(py));
    }
    let result = f();
    unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
    result
}

fn is_lambda(py: Python<'_>, made: &Bound<'_, PyDict>, e: &Expr) -> PyResult<bool> {
    let Form::Apply { head, .. } = &e.form else {
        return Ok(false);
    };
    let function = head.get();
    let Some(sig) = &function.kind.signature else {
        return Ok(false);
    };
    let inputs = kind_tuple(py, &sig.inputs)?;
    Ok(made
        .get_item(inputs)?
        .is_some_and(|found| found.is(head.bind(py))))
}

fn outside_a_generator(py: Python<'_>, error: PyErr) -> PyErr {
    if !error.is_instance_of::<PyStopIteration>(py) {
        return error;
    }
    let raised = PyRuntimeError::new_err("generator raised StopIteration");
    raised.set_cause(py, Some(error));
    raised
}

#[pyclass(frozen)]
struct SortKey {
    expr: Py<Expr>,
    index: usize,
}

#[pymethods]
impl SortKey {
    fn __lt__(&self, other: &Bound<'_, SortKey>) -> PyResult<bool> {
        let py = other.py();
        less(self.expr.bind(py), other.get().expr.bind(py))
    }
}

static PROPERTY_TABLE: PyOnceLock<Option<Py<PyDict>>> = PyOnceLock::new();

fn declared_properties<'py>(py: Python<'py>, head: &E<'py>) -> PyResult<Option<Bound<'py, PyAny>>> {
    let Some(properties_of) = PROPERTIES.get(py) else {
        return Ok(None);
    };
    let table = PROPERTY_TABLE.get_or_init(py, || {
        properties_of
            .bind(py)
            .getattr("__globals__")
            .and_then(|globals| globals.get_item("_properties_of_function"))
            .and_then(|table| Ok(table.cast_into::<PyDict>()?.unbind()))
            .ok()
    });
    match table {
        Some(table) => table.bind(py).get_item(head),
        None => properties_of.bind(py).call1((head,)).map(Some),
    }
}

fn args_of<'py>(py: Python<'py>, e: &Expr) -> PyResult<Vec<E<'py>>> {
    match &e.form {
        Form::Apply { args, .. } => args
            .bind(py)
            .iter()
            .map(|a| Ok(a.cast_into::<Expr>()?))
            .collect(),
        _ => Ok(Vec::new()),
    }
}

fn head_of<'py>(py: Python<'py>, e: &Expr) -> Option<E<'py>> {
    match &e.form {
        Form::Apply { head, .. } => Some(head.bind(py).clone()),
        _ => None,
    }
}

fn is_literal(e: &E<'_>) -> bool {
    matches!(e.get().form, Form::Literal { .. })
}

fn value_of<'py>(e: &E<'py>) -> Bound<'py, PyAny> {
    match &e.get().form {
        Form::Literal { value } => value.bind(e.py()).clone(),
        _ => e.py().None().into_bound(e.py()),
    }
}

fn eq(a: &E<'_>, b: &E<'_>) -> PyResult<bool> {
    structural_eq(a, b)
}

fn contains(args: &[E<'_>], e: &E<'_>) -> PyResult<bool> {
    for arg in args {
        if eq(arg, e)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn same_list(a: &[E<'_>], b: &[E<'_>]) -> PyResult<bool> {
    if a.len() != b.len() {
        return Ok(false);
    }
    for (x, y) in a.iter().zip(b) {
        if !eq(x, y)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn literal_runs<'py>(args: Vec<E<'py>>) -> Vec<Vec<E<'py>>> {
    let mut runs: Vec<Vec<E<'py>>> = Vec::new();
    for arg in args {
        match runs.last_mut() {
            Some(run) if is_literal(&run[0]) == is_literal(&arg) => run.push(arg),
            _ => runs.push(vec![arg]),
        }
    }
    runs
}

fn call<'py>(head: &E<'py>, args: Vec<E<'py>>) -> PyResult<E<'py>> {
    apply(head, &PyTuple::new(head.py(), args)?)
}

fn less(a: &E<'_>, b: &E<'_>) -> PyResult<bool> {
    if !same_kind(a.get().kind, b.get().kind) {
        return Err(different_kinds_are_not_ordered(a, b));
    }
    Ok(compare_expressions(a, b)? == cmp::Ordering::Less)
}

fn sorted_by<'py, T>(items: Vec<T>, key: &impl Fn(&T) -> &E<'py>) -> PyResult<Vec<T>> {
    if items.len() < 2 {
        return Ok(items);
    }
    let (in_order, wanted_python) = without_python(|| {
        for pair in items.windows(2) {
            if less(key(&pair[1]), key(&pair[0]))? {
                return Ok(false);
            }
        }
        Ok(true)
    });
    match in_order {
        Ok(true) => return Ok(items),
        Err(error) if !wanted_python => return Err(error),
        _ => {}
    }
    let py = key(&items[0]).py();
    let mut keys = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        keys.push(Bound::new(
            py,
            SortKey {
                expr: key(item).clone().unbind(),
                index,
            },
        )?);
    }
    let keys = PyList::new(py, keys)?;
    keys.sort()?;
    let mut items: Vec<Option<T>> = items.into_iter().map(Some).collect();
    let mut sorted = Vec::with_capacity(items.len());
    for k in keys.iter() {
        let index = k.cast_into::<SortKey>()?.get().index;
        sorted.push(items[index].take().unwrap());
    }
    Ok(sorted)
}

fn args_if_headed_by<'py>(
    py: Python<'py>,
    head: &E<'py>,
    args: Vec<E<'py>>,
) -> PyResult<Vec<E<'py>>> {
    let mut flat = Vec::with_capacity(args.len());
    for arg in args {
        match head_of(py, arg.get()) {
            Some(inner) if eq(&inner, head)? => flat.extend(args_of(py, arg.get())?),
            _ => flat.push(arg),
        }
    }
    Ok(flat)
}

fn properties_from(found: &Bound<'_, PyAny>) -> PyResult<Option<Properties>> {
    let declared = found.getattr("_declared")?.cast_into::<PyDict>()?;
    if declared.is_empty() {
        return Ok(None);
    }
    let flag = |name: &str| -> PyResult<bool> {
        declared
            .get_item(name)?
            .map(|value| value.is_truthy())
            .transpose()
            .map(|v| v.unwrap_or(false))
    };
    let element = |name: &str| -> PyResult<Option<Py<Expr>>> {
        match declared.get_item(name)? {
            Some(value) if !value.is_none() => Ok(Some(value.cast_into::<Expr>()?.unbind())),
            _ => Ok(None),
        }
    };
    Ok(Some(Properties {
        is_associative: flag("is_associative")?,
        is_commutative: flag("is_commutative")?,
        identity_element: element("identity_element")?,
        absorbing_element: element("absorbing_element")?,
        repetition: element("repetition")?,
    }))
}

struct Choice<'py> {
    properties_of: Bound<'py, PyAny>,
    evaluates: Bound<'py, PyAny>,
}

struct Normaliser<'py> {
    choice: Option<Choice<'py>>,
    chosen: Cell<bool>,
    py: Python<'py>,
    ask: Option<Bound<'py, PyAny>>,
    true_: Option<E<'py>>,
    lambdas: Bound<'py, PyDict>,
    domains: Bound<'py, PyDict>,
    evaluations: Bound<'py, PyDict>,
    known: RefCell<HashMap<usize, (Bound<'py, PyAny>, Props<'py>)>>,
    depth: Cell<usize>,
    depth_limit: usize,
    stack_base: Cell<usize>,
    stack_budget: Cell<usize>,
}

struct AssertSend<T>(T);

unsafe impl<T> Send for AssertSend<T> {}

fn stack_address() -> usize {
    let here = 0u8;
    std::hint::black_box(&here) as *const u8 as usize
}

const MAIN_STACK_BUDGET: usize = 4 << 20;
const STACK_MARGIN: usize = 4 << 20;

impl<'py> Normaliser<'py> {
    fn deeper<T>(&self, f: impl FnOnce() -> PyResult<T>) -> PyResult<T> {
        if self.depth.get() + 1 + HELPER_FRAMES > self.depth_limit {
            return Err(PyRecursionError::new_err(
                "maximum recursion depth exceeded",
            ));
        }
        self.depth.set(self.depth.get() + 1);
        let used = self.stack_base.get().saturating_sub(stack_address());
        let result = if used > self.stack_budget.get() {
            self.on_a_bigger_stack(f)
        } else {
            guarded(self.py, f)
        };
        self.depth.set(self.depth.get() - 1);
        result
    }

    fn on_a_bigger_stack<T>(&self, f: impl FnOnce() -> PyResult<T>) -> PyResult<T> {
        let remaining = self.depth_limit.saturating_sub(self.depth.get());
        let size = remaining
            .saturating_mul(2048)
            .clamp(4 * STACK_MARGIN, 1 << 30);
        let (base, budget) = (self.stack_base.get(), self.stack_budget.get());
        let job = AssertSend((self, f));
        let outcome = self.py.detach(move || {
            std::thread::scope(|scope| {
                let spawned =
                    std::thread::Builder::new()
                        .stack_size(size)
                        .spawn_scoped(scope, move || {
                            let job = job;
                            let (normaliser, f) = job.0;
                            Python::attach(|py| {
                                normaliser.stack_base.set(stack_address());
                                normaliser.stack_budget.set(size - STACK_MARGIN);
                                AssertSend(guarded(py, f))
                            })
                        });
                match spawned {
                    Ok(handle) => Ok(handle.join()),
                    Err(_) => Err(()),
                }
            })
        });
        self.stack_base.set(base);
        self.stack_budget.set(budget);
        match outcome {
            Ok(Ok(result)) => result.0,
            Ok(Err(panic)) => std::panic::resume_unwind(panic),
            Err(()) => Err(PyRecursionError::new_err(
                "maximum recursion depth exceeded (no thread for a bigger stack)",
            )),
        }
    }

    fn props(&self, head: &E<'py>) -> PyResult<Props<'py>> {
        let declared = match (self.chosen.get(), &self.choice) {
            (true, Some(choice)) => Some(choice.properties_of.call1((head,))?),
            _ => declared_properties(self.py, head)?,
        };
        let Some(declared) = declared else {
            return Ok(Props::default());
        };
        let key = declared.as_ptr() as usize;
        if let Some((_, found)) = self.known.borrow().get(&key) {
            return Ok(found.clone());
        }
        let found = match properties_from(&declared)? {
            Some(found) => found.bind(self.py),
            None => Props::default(),
        };
        self.known
            .borrow_mut()
            .insert(key, (declared, found.clone()));
        Ok(found)
    }

    fn evaluates(&self, head: &E<'py>) -> PyResult<bool> {
        match (self.chosen.get(), &self.choice) {
            (true, Some(choice)) => choice.evaluates.call1((head,))?.is_truthy(),
            _ => Ok(true),
        }
    }

    fn is_true(&self, e: &E<'py>) -> PyResult<bool> {
        match &self.true_ {
            Some(t) => eq(e, t),
            None => Ok(false),
        }
    }

    fn walk(&self, e: &E<'py>) -> PyResult<E<'py>> {
        let py = self.py;
        let Form::Apply { head, args } = &e.get().form else {
            return Ok(e.clone());
        };
        if is_lambda(py, &self.lambdas, e.get())? {
            return Ok(e.clone());
        }
        self.deeper(|| {
            let head = self.walk(head.bind(py))?;
            let args = args.bind(py);
            let mut walked = Vec::with_capacity(args.len());
            for arg in args.iter() {
                walked.push(self.walk(&arg.cast_into::<Expr>()?)?);
            }
            if self.props(&head)?.is_associative {
                walked = args_if_headed_by(py, &head, walked)?;
            }
            self.literal_or_combined(&head, walked)
        })
    }

    fn literal_or_combined(&self, head: &E<'py>, args: Vec<E<'py>>) -> PyResult<E<'py>> {
        let literal = if self.evaluates(head)? {
            self.evaluate(head, &args)?
        } else {
            None
        };
        match literal {
            Some(literal) => Ok(literal),
            None => self.combine_arguments(head, args),
        }
    }

    fn evaluate(&self, head: &E<'py>, args: &[E<'py>]) -> PyResult<Option<E<'py>>> {
        let py = self.py;
        let Some(function) = self.evaluations.get_item(head)? else {
            return Ok(None);
        };
        if function.is_none() {
            return Ok(None);
        }
        if !args.iter().all(is_literal) {
            return Ok(None);
        }
        let result = function.call1(PyTuple::new(py, args)?)?;
        if result.is_none() {
            return Ok(None);
        }
        let output = head.get().kind.signature.as_ref().map(|sig| sig.output);
        match (result.cast_exact::<Expr>(), output) {
            (Ok(e), Some(output)) if same_kind(e.get().kind, output) => Ok(Some(e.clone())),
            _ => Err(PyTypeError::new_err(format!(
                "evaluate of {} returned {}, which is not a {} expression",
                head.repr()?,
                result.repr()?,
                output.map_or("None", |kind| kind.name.as_str())
            ))),
        }
    }

    fn above<T>(&self, frames: usize, f: impl FnOnce() -> PyResult<T>) -> PyResult<T> {
        self.depth.set(self.depth.get() + frames);
        let result = f();
        self.depth.set(self.depth.get() - frames);
        result
    }

    fn holds(&self, condition: &E<'py>) -> PyResult<bool> {
        let chosen = self.chosen.replace(false);
        let walked = self.above(HOLDS_FRAMES, || self.walk(condition));
        self.chosen.set(chosen);
        let walked = walked?;
        if self.is_true(&walked)? {
            return Ok(true);
        }
        if self.depth.get() + ASK_FRAMES > self.depth_limit {
            return Err(PyRecursionError::new_err(
                "maximum recursion depth exceeded",
            ));
        }
        match &self.ask {
            Some(ask) => Ok(ask
                .call1((walked,))?
                .is(&*pyo3::types::PyBool::new(self.py, true))),
            None => Ok(false),
        }
    }

    fn holds_where(&self, condition: &E<'py>) -> PyResult<bool> {
        Ok(self.is_true(condition)? || self.holds(condition)?)
    }

    fn has_a_value(&self, e: &E<'py>) -> PyResult<bool> {
        let py = self.py;
        let Form::Apply { head, args } = &e.get().form else {
            return Ok(true);
        };
        self.deeper(|| {
            if is_lambda(py, &self.lambdas, e.get())? {
                let args = args.bind(py);
                return self.has_a_value(&args.get_item(args.len() - 1)?.cast_into::<Expr>()?);
            }
            self.deeper(|| self.has_a_value_of_application(e, head, args))
        })
    }

    fn has_a_value_of_application(
        &self,
        e: &E<'py>,
        head: &Py<Expr>,
        args: &Py<PyTuple>,
    ) -> PyResult<bool> {
        let py = self.py;
        {
            if !matches!(head.get().form, Form::Declared { .. }) {
                return Ok(false);
            }
            let Some(condition) = self.domain_of(e)? else {
                return Ok(false);
            };
            for arg in args.bind(py).iter() {
                let has = self
                    .has_a_value(&arg.cast_into::<Expr>()?)
                    .map_err(|e| outside_a_generator(py, e))?;
                if !has {
                    return Ok(false);
                }
            }
            self.holds_where(&condition)
        }
    }

    fn domain_of(&self, e: &E<'py>) -> PyResult<Option<E<'py>>> {
        let py = self.py;
        let not_declared = || -> PyResult<PyErr> {
            Ok(PyTypeError::new_err(format!(
                "domain_of expects an application of a declared function, got {}",
                e.repr()?
            )))
        };
        let Form::Apply { head, args } = &e.get().form else {
            return Err(not_declared()?);
        };
        let function = head.get();
        let (Form::Declared { names, .. }, Some(sig)) = (&function.form, &function.kind.signature)
        else {
            return Err(not_declared()?);
        };
        let domain = match self.domains.get_item(head.bind(py))? {
            Some(domain) if !domain.is_none() => domain.cast_into::<Expr>()?,
            _ => return Ok(None),
        };
        let args = args.bind(py);
        let mut replacements = Vec::new();
        if let Some(names) = names {
            for ((name, &kind), arg) in names
                .bind(py)
                .iter()
                .zip(sig.inputs.iter())
                .zip(args.iter())
            {
                replacements.push((
                    name.cast_into::<PyString>()?,
                    kind,
                    arg.cast_into::<Expr>()?,
                ));
            }
        }
        replaced(py, &domain, &replacements).map(Some)
    }

    fn combine_arguments(&self, head: &E<'py>, args: Vec<E<'py>>) -> PyResult<E<'py>> {
        let properties = self.props(head)?;
        if !properties.is_associative && args.len() != 2 {
            return call(head, self.in_order(&properties, args)?);
        }
        let in_order = self.in_order(&properties, args)?;
        let (mut args, literals_folded) = self.literals_folded(head, &properties, in_order)?;
        if self.absorbed(&properties, &args)? {
            return Ok(properties.absorbing_element.clone().unwrap());
        }
        args = self.without_identity(&properties, args)?;
        if let Some(template) = &properties.repetition {
            let before_copies = args.clone();
            args =
                self.copies_combined_beside_literals(&properties, template, args, literals_folded)?;
            let in_order = self.in_order(&properties, args)?;
            let (folded, copies_folded) = self.literals_folded(head, &properties, in_order)?;
            args = folded;
            if literals_folded && !copies_folded {
                let combined = self.copies_combined(&properties, template, args)?;
                args = self.in_order(&properties, combined)?;
            }
            if !same_list(&args, &before_copies)? && self.absorbed(&properties, &args)? {
                return Ok(properties.absorbing_element.clone().unwrap());
            }
            args = self.without_identity(&properties, args)?;
        }
        if args.is_empty() {
            if let Some(identity) = properties.identity_element {
                return Ok(identity);
            }
            return match self.evaluate(head, &[])? {
                Some(literal) => Ok(literal),
                None => call(head, args),
            };
        }
        if args.len() == 1 {
            return Ok(args.pop().unwrap());
        }
        call(head, args)
    }

    fn absorbed(&self, properties: &Props<'py>, args: &[E<'py>]) -> PyResult<bool> {
        let Some(absorbing) = &properties.absorbing_element else {
            return Ok(false);
        };
        if !contains(args, absorbing)? {
            return Ok(false);
        }
        let mut distinct: Vec<E<'py>> = Vec::new();
        for arg in args {
            let Some(hash) = arg.get().hash else {
                return Err(PyTypeError::new_err(
                    "cannot use 'exprcore.Expr' as a dict key (unhashable literal in expression)",
                ));
            };
            let mut seen = false;
            for other in &distinct {
                if other.get().hash == Some(hash) && eq(other, arg)? {
                    seen = true;
                    break;
                }
            }
            if !seen {
                distinct.push(arg.clone());
            }
        }
        for arg in &distinct {
            if !eq(arg, absorbing)?
                && !self
                    .above(ABSORBED_FRAMES, || self.has_a_value(arg))
                    .map_err(|e| outside_a_generator(self.py, e))?
            {
                return Ok(false);
            }
        }
        Ok(true)
    }

    fn without_identity(
        &self,
        properties: &Props<'py>,
        args: Vec<E<'py>>,
    ) -> PyResult<Vec<E<'py>>> {
        let Some(identity) = &properties.identity_element else {
            return Ok(args);
        };
        if !(contains(&args, identity)? && self.has_a_value(identity)?) {
            return Ok(args);
        }
        let mut kept = Vec::with_capacity(args.len());
        for arg in args {
            if !eq(&arg, identity)? {
                kept.push(arg);
            }
        }
        Ok(kept)
    }

    fn literals_folded(
        &self,
        head: &E<'py>,
        properties: &Props<'py>,
        args: Vec<E<'py>>,
    ) -> PyResult<(Vec<E<'py>>, bool)> {
        let has_evaluator = self.evaluations.contains(head)?;
        if !properties.is_associative || !has_evaluator {
            return Ok((args, false));
        }
        let runs = if properties.is_commutative {
            vec![args]
        } else {
            literal_runs(args)
        };
        let (mut folded, mut all_folded) = (Vec::new(), true);
        for run in runs {
            let literals: Vec<E<'py>> = run.iter().filter(|a| is_literal(a)).cloned().collect();
            let count = literals.len();
            let literal = if count > 1 {
                self.evaluate(head, &literals)?
            } else {
                None
            };
            match literal {
                Some(literal) if is_literal(&literal) => {
                    folded.push(literal);
                    folded.extend(run.into_iter().filter(|a| !is_literal(a)));
                }
                _ => {
                    folded.extend(run);
                    all_folded = all_folded && count < 2;
                }
            }
        }
        Ok((self.in_order(properties, folded)?, all_folded))
    }

    fn copies_combined_beside_literals(
        &self,
        properties: &Props<'py>,
        template: &E<'py>,
        args: Vec<E<'py>>,
        literals_folded: bool,
    ) -> PyResult<Vec<E<'py>>> {
        if !literals_folded {
            return self.copies_combined(properties, template, args);
        }
        if properties.is_commutative {
            let (literals, others): (Vec<E<'py>>, Vec<E<'py>>) =
                args.into_iter().partition(is_literal);
            let mut combined = literals;
            combined.extend(self.copies_combined(properties, template, others)?);
            return Ok(combined);
        }
        let mut combined = Vec::new();
        for run in literal_runs(args) {
            if is_literal(&run[0]) {
                combined.extend(run);
            } else {
                combined.extend(self.copies_combined(properties, template, run)?);
            }
        }
        Ok(combined)
    }

    fn in_order(&self, properties: &Props<'py>, args: Vec<E<'py>>) -> PyResult<Vec<E<'py>>> {
        if properties.is_commutative {
            sorted_by(args, &|e: &E<'py>| e)
        } else {
            Ok(args)
        }
    }

    fn copies_combined(
        &self,
        properties: &Props<'py>,
        template: &E<'py>,
        mut args: Vec<E<'py>>,
    ) -> PyResult<Vec<E<'py>>> {
        loop {
            let mut counted = Vec::with_capacity(args.len());
            for arg in &args {
                let (count, base) = self.count_and_base(arg, template)?;
                counted.push(Copies {
                    count,
                    base,
                    arg: arg.clone(),
                });
            }
            if properties.is_commutative {
                counted = sorted_by(counted, &|copies: &Copies<'py>| &copies.base)?;
            }
            let mut combined = Vec::new();
            let mut start = 0;
            while start < counted.len() {
                let mut end = start + 1;
                while end < counted.len() && eq(&counted[start].base, &counted[end].base)? {
                    end += 1;
                }
                combined.extend(self.combined(
                    template,
                    &counted[start].base,
                    &counted[start..end],
                )?);
                while end < counted.len() && eq(&counted[start].base, &counted[end].base)? {
                    end += 1;
                }
                start = end;
            }
            if properties.is_commutative || combined.len() == args.len() {
                return Ok(combined);
            }
            args = combined;
        }
    }

    fn count_and_base(
        &self,
        arg: &E<'py>,
        template: &E<'py>,
    ) -> PyResult<(Bound<'py, PyAny>, E<'py>)> {
        let py = self.py;
        let parts = args_of(py, template.get())?;
        let (count, base, written) = (&parts[0], &parts[1], &parts[2]);
        if eq(written, base)? {
            return Ok((PyInt::new(py, 1).into_any(), arg.clone()));
        }
        let count_kind = count.get().kind;
        let one = value_of(&call_kind(count_kind, &PyInt::new(py, 1))?);
        let Some(function) = head_of(py, written.get()) else {
            return Ok((one, arg.clone()));
        };
        match head_of(py, arg.get()) {
            Some(head) if eq(&head, &function)? => {}
            _ => return Ok((one, arg.clone())),
        }
        let args = args_of(py, arg.get())?;
        let function_properties = self.props(&function)?;
        let is_count = |a: &E<'py>| is_literal(a) && same_kind(a.get().kind, count_kind);
        let places: Vec<usize> = if function_properties.is_commutative {
            args.iter().position(is_count).into_iter().collect()
        } else if args.is_empty() {
            return Err(PyIndexError::new_err("list index out of range"));
        } else if eq(&args_of(py, written.get())?[0], count)? {
            vec![0]
        } else {
            vec![args.len() - 1]
        };
        for place in places {
            let literal = &args[place];
            let rest: Vec<E<'py>> = args
                .iter()
                .enumerate()
                .filter(|(i, _)| *i != place)
                .map(|(_, a)| a.clone())
                .collect();
            if !is_count(literal) {
                continue;
            }
            if rest.len() == 1 {
                return Ok((value_of(literal), rest.into_iter().next().unwrap()));
            }
            if rest.len() > 1 && function_properties.is_associative {
                return Ok((value_of(literal), call(&function, rest)?));
            }
        }
        Ok((one, arg.clone()))
    }

    fn combined(
        &self,
        template: &E<'py>,
        base: &E<'py>,
        same_base: &[Copies<'py>],
    ) -> PyResult<Vec<E<'py>>> {
        let py = self.py;
        if same_base.len() == 1 {
            return Ok(vec![same_base[0].arg.clone()]);
        }
        let parts = args_of(py, template.get())?;
        let (count_symbol, base_symbol, written) = (&parts[0], &parts[1], &parts[2]);
        if eq(written, base_symbol)? {
            return Ok(vec![base.clone()]);
        }
        let as_written = || same_base.iter().map(|copies| copies.arg.clone()).collect();
        let (mut defined, mut left_alone) = (Vec::new(), Vec::new());
        for copies in same_base {
            if self.defined_at(template, &copies.count, base)? {
                defined.push(copies.count.clone());
            } else {
                left_alone.push(copies.arg.clone());
            }
        }
        if defined.len() < 2 {
            return Ok(as_written());
        }
        let mut count = defined[0].clone();
        for more in &defined[1..] {
            count = count.add(more)?;
        }
        if !self.defined_at(template, &count, base)? {
            return Ok(as_written());
        }
        let zero = value_of(&call_kind(count_symbol.get().kind, &PyInt::new(py, 0))?);
        if count.eq(&zero)? && self.has_a_value(&self.written_as_is(template, &count, base)?)? {
            return Ok(left_alone);
        }
        let mut result = vec![self.written(template, &count, base)?];
        result.extend(left_alone);
        Ok(result)
    }

    fn defined_at(
        &self,
        template: &E<'py>,
        count: &Bound<'py, PyAny>,
        base: &E<'py>,
    ) -> PyResult<bool> {
        match self.domain_of(&self.written_as_is(template, count, base)?)? {
            Some(condition) => self.holds_where(&condition),
            None => Ok(false),
        }
    }

    fn written_as_is(
        &self,
        template: &E<'py>,
        count: &Bound<'py, PyAny>,
        base: &E<'py>,
    ) -> PyResult<E<'py>> {
        let py = self.py;
        let parts = args_of(py, template.get())?;
        let (count_symbol, base_symbol, written) = (&parts[0], &parts[1], &parts[2]);
        let count_literal = call_kind(count_symbol.get().kind, count)?;
        let mut args = Vec::new();
        for arg in args_of(py, written.get())? {
            if eq(&arg, count_symbol)? {
                args.push(count_literal.clone());
            } else if eq(&arg, base_symbol)? {
                args.push(base.clone());
            } else {
                return Err(PyKeyError::new_err(arg.unbind()));
            }
        }
        let Some(function) = head_of(py, written.get()) else {
            return Err(PyTypeError::new_err(
                "the repetition must write copies as an application",
            ));
        };
        call(&function, args)
    }

    fn written(
        &self,
        template: &E<'py>,
        count: &Bound<'py, PyAny>,
        base: &E<'py>,
    ) -> PyResult<E<'py>> {
        let py = self.py;
        let count_kind = args_of(py, template.get())?[0].get().kind;
        let one = value_of(&call_kind(count_kind, &PyInt::new(py, 1))?);
        if count.eq(&one)? {
            return Ok(base.clone());
        }
        let copy = self.written_as_is(template, count, base)?;
        let function = head_of(py, copy.get()).unwrap();
        let mut args = args_of(py, copy.get())?;
        if self.props(&function)?.is_associative {
            args = args_if_headed_by(py, &function, args)?;
        }
        self.literal_or_combined(&function, args)
    }
}

fn replaced<'py>(
    py: Python<'py>,
    e: &E<'py>,
    replacements: &[(Bound<'py, PyString>, KindRef, E<'py>)],
) -> PyResult<E<'py>> {
    match &e.get().form {
        Form::Symbol { name } => {
            let mut found = e.clone();
            for (parameter, kind, arg) in replacements {
                if same_kind(e.get().kind, kind) && name.bind(py).as_any().eq(parameter)? {
                    found = arg.clone();
                }
            }
            Ok(found)
        }
        Form::Apply { head, args } => guarded(py, || {
            let head = replaced(py, head.bind(py), replacements)?;
            let mut new_args = Vec::new();
            for arg in args.bind(py).iter() {
                new_args.push(replaced(py, &arg.cast_into::<Expr>()?, replacements)?);
            }
            call(&head, new_args)
        }),
        _ => Ok(e.clone()),
    }
}

#[pyfunction(name = "normalise_natively")]
#[pyo3(signature = (e, ask=None, choice=None))]
pub(crate) fn normalise_natively<'py>(
    e: &Bound<'py, Expr>,
    ask: Option<Bound<'py, PyAny>>,
    choice: Option<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, Expr>> {
    let py = e.py();
    let choice = match choice {
        Some(choice) if !choice.is_none() => Some(Choice {
            properties_of: choice.getattr("properties_of")?,
            evaluates: choice.getattr("evaluates")?,
        }),
        _ => None,
    };
    let assumptions = py.import("exprcore.assumptions._domains")?;
    let normaliser = Normaliser {
        chosen: Cell::new(choice.is_some()),
        choice,
        py,
        ask,
        true_: py
            .import("exprcore.assumptions")?
            .getattr("true")?
            .cast_into::<Expr>()
            .ok(),
        lambdas: py
            .import("exprcore.core._lambdas")?
            .getattr("_lambda_functions")?
            .cast_into::<PyDict>()?,
        domains: assumptions.getattr("_domains")?.cast_into::<PyDict>()?,
        evaluations: assumptions.getattr("_evaluations")?.cast_into::<PyDict>()?,
        known: RefCell::new(HashMap::new()),
        depth: Cell::new(python_frames()),
        depth_limit: py
            .import("sys")?
            .getattr("getrecursionlimit")?
            .call0()?
            .extract()?,
        stack_base: Cell::new(stack_address()),
        stack_budget: Cell::new(MAIN_STACK_BUDGET),
    };
    normaliser.walk(e)
}
