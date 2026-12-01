use std::cell::{Cell, RefCell};
use std::cmp;
use std::collections::{HashMap, HashSet};
use std::sync::atomic::Ordering;

use pyo3::exceptions::{PyIndexError, PyKeyError, PyRecursionError, PyTypeError};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyDict, PyInt, PyString, PyTuple};

use super::{
    apply, call_kind, compare_expressions, different_kinds_are_not_ordered, same_kind,
    structural_eq, Expr, Form, KindRef, PROPERTIES,
};

pub(crate) static TRUE: PyOnceLock<Py<Expr>> = PyOnceLock::new();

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

fn is_lambda(e: &Expr) -> bool {
    match &e.form {
        Form::Apply { head, .. } => {
            matches!(&head.get().form, Form::Declared { is_lambda, .. } if is_lambda.load(Ordering::Relaxed))
        }
        _ => false,
    }
}

#[pyfunction(name = "_mark_lambda")]
pub(crate) fn mark_lambda(function: &Bound<'_, Expr>) {
    if let Form::Declared { is_lambda, .. } = &function.get().form {
        is_lambda.store(true, Ordering::Relaxed);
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

fn sorted_by<'py, T>(mut items: Vec<T>, key: &impl Fn(&T) -> &E<'py>) -> PyResult<Vec<T>> {
    if items.len() < 2 {
        return Ok(items);
    }
    let right = items.split_off(items.len() / 2);
    let (left, right) = (sorted_by(items, key)?, sorted_by(right, key)?);
    let mut merged = Vec::with_capacity(left.len() + right.len());
    let (mut left, mut right) = (left.into_iter().peekable(), right.into_iter().peekable());
    while let (Some(a), Some(b)) = (left.peek(), right.peek()) {
        let take_right = less(key(b), key(a))?;
        merged.push(
            if take_right {
                right.next()
            } else {
                left.next()
            }
            .unwrap(),
        );
    }
    merged.extend(left);
    merged.extend(right);
    Ok(merged)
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

fn read_properties(py: Python<'_>, head: &E<'_>) -> PyResult<Option<Properties>> {
    let Some(properties_of) = PROPERTIES.get(py) else {
        return Ok(None);
    };
    properties_from(&properties_of.bind(py).call1((head,))?)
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
    properties: RefCell<HashMap<usize, Props<'py>>>,
    evaluated: RefCell<HashMap<usize, bool>>,
}

impl<'py> Choice<'py> {
    fn props(&self, head: &E<'py>) -> PyResult<Props<'py>> {
        let key = match &head.get().form {
            Form::Declared {
                declared_before, ..
            } => Some(*declared_before),
            _ => None,
        };
        if let Some(found) = key.and_then(|key| self.properties.borrow().get(&key).cloned()) {
            return Ok(found);
        }
        let found = match properties_from(&self.properties_of.call1((head,))?)? {
            Some(found) => found.bind(head.py()),
            None => Props::default(),
        };
        if let Some(key) = key {
            self.properties.borrow_mut().insert(key, found.clone());
        }
        Ok(found)
    }

    fn evaluates(&self, head: &E<'py>) -> PyResult<bool> {
        let key = match &head.get().form {
            Form::Declared {
                declared_before, ..
            } => Some(*declared_before),
            _ => None,
        };
        if let Some(found) = key.and_then(|key| self.evaluated.borrow().get(&key).copied()) {
            return Ok(found);
        }
        let found = self.evaluates.call1((head,))?.is_truthy()?;
        if let Some(key) = key {
            self.evaluated.borrow_mut().insert(key, found);
        }
        Ok(found)
    }
}

struct Normaliser<'py> {
    choice: Option<Choice<'py>>,
    chosen: Cell<bool>,
    py: Python<'py>,
    ask: Option<Bound<'py, PyAny>>,
    true_: Option<E<'py>>,
    without_properties: RefCell<HashSet<usize>>,
    depth: Cell<usize>,
    depth_limit: usize,
}

impl<'py> Normaliser<'py> {
    fn deeper<T>(&self, f: impl FnOnce() -> PyResult<T>) -> PyResult<T> {
        if self.depth.get() >= self.depth_limit {
            return Err(PyRecursionError::new_err(
                "maximum recursion depth exceeded",
            ));
        }
        self.depth.set(self.depth.get() + 1);
        let result = guarded(self.py, f);
        self.depth.set(self.depth.get() - 1);
        result
    }

    fn props(&self, head: &E<'py>) -> PyResult<Props<'py>> {
        if let (true, Some(choice)) = (self.chosen.get(), &self.choice) {
            return choice.props(head);
        }
        self.every_property(head)
    }

    fn evaluates(&self, head: &E<'py>) -> PyResult<bool> {
        match (self.chosen.get(), &self.choice) {
            (true, Some(choice)) => choice.evaluates(head),
            _ => Ok(true),
        }
    }

    fn every_property(&self, head: &E<'py>) -> PyResult<Props<'py>> {
        let py = self.py;
        let Form::Declared {
            properties,
            declared_before,
            ..
        } = &head.get().form
        else {
            if head.get().hash.is_none() {
                return Err(PyTypeError::new_err("unhashable literal in expression"));
            }
            return Ok(Props::default());
        };
        if let Some(found) = properties.get(py) {
            return Ok(found.bind(py));
        }
        if self.without_properties.borrow().contains(declared_before) {
            return Ok(Props::default());
        }
        match read_properties(py, head)? {
            Some(found) => Ok(properties.get_or_init(py, || found).bind(py)),
            None => {
                self.without_properties
                    .borrow_mut()
                    .insert(*declared_before);
                Ok(Props::default())
            }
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
        if is_lambda(e.get()) {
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
        let Form::Declared {
            evaluate: Some(function),
            ..
        } = &head.get().form
        else {
            return Ok(None);
        };
        if !args.iter().all(is_literal) {
            return Ok(None);
        }
        let result = function.bind(py).call1(PyTuple::new(py, args)?)?;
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

    fn holds(&self, condition: &E<'py>) -> PyResult<bool> {
        let chosen = self.chosen.replace(false);
        let walked = self.walk(condition);
        self.chosen.set(chosen);
        let walked = walked?;
        if self.is_true(&walked)? {
            return Ok(true);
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
            if is_lambda(e.get()) {
                let args = args.bind(py);
                return self.has_a_value(&args.get_item(args.len() - 1)?.cast_into::<Expr>()?);
            }
            if !matches!(head.get().form, Form::Declared { .. }) {
                return Ok(false);
            }
            let Some(condition) = self.domain_of(e)? else {
                return Ok(false);
            };
            for arg in args.bind(py).iter() {
                if !self.has_a_value(&arg.cast_into::<Expr>()?)? {
                    return Ok(false);
                }
            }
            self.holds_where(&condition)
        })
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
        let (Form::Declared { domain, names, .. }, Some(sig)) =
            (&function.form, &function.kind.signature)
        else {
            return Err(not_declared()?);
        };
        let Some(domain) = domain else {
            return Ok(None);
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
        replaced(py, domain.bind(py), &replacements).map(Some)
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
                return Err(PyTypeError::new_err("unhashable literal in expression"));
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
            if !eq(arg, absorbing)? && !self.has_a_value(arg)? {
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
        let has_evaluator = matches!(
            head.get().form,
            Form::Declared {
                evaluate: Some(_),
                ..
            }
        );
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
            properties: RefCell::new(HashMap::new()),
            evaluated: RefCell::new(HashMap::new()),
        }),
        _ => None,
    };
    let normaliser = Normaliser {
        chosen: Cell::new(choice.is_some()),
        choice,
        py,
        ask,
        true_: TRUE.get(py).map(|t| t.bind(py).clone()),
        without_properties: RefCell::new(HashSet::new()),
        depth: Cell::new(0),
        depth_limit: py
            .import("sys")?
            .getattr("getrecursionlimit")?
            .call0()?
            .extract()?,
    };
    normaliser.walk(e)
}
