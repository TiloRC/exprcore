use std::collections::HashMap;

use pyo3::exceptions::{PyRuntimeError, PyStopIteration, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyInt, PyList, PySet, PyString, PyTuple};

use std::sync::Arc;

use crate::normalise::{has_a_value, properties_of, steps_version, Action, HeadProperties, Normaliser, ResolvedStep};
use crate::{apply, sorted_expressions, structural_eq, Expr, Form};

const LARGEST_NATIVE_REPEAT: isize = 1 << 16;

struct Node<'a, 'py> {
    normaliser: &'a Bound<'py, Normaliser>,
    head: &'a Bound<'py, Expr>,
    is_associative: bool,
    is_commutative: bool,
    properties: Option<&'a HeadProperties>,
}

enum Settled<'py> {
    Items(Vec<Bound<'py, PyAny>>),
    Object(Bound<'py, PyAny>),
}

fn next_step(steps: &[ResolvedStep], position: usize) -> Option<&ResolvedStep> {
    steps.iter().find(|step| step.position >= position)
}

enum Keep<'py> {
    Count(isize),
    Object(Bound<'py, PyAny>),
}

fn keep_of(kept: Bound<'_, PyAny>) -> Keep<'_> {
    if kept.is_exact_instance_of::<PyInt>() {
        if let Ok(count) = kept.extract::<isize>() {
            if count <= LARGEST_NATIVE_REPEAT {
                return Keep::Count(count);
            }
        }
    }
    Keep::Object(kept)
}

fn equal<'py>(a: &Bound<'py, PyAny>, b: &Bound<'py, PyAny>) -> PyResult<bool> {
    match (a.cast_exact::<Expr>(), b.cast_exact::<Expr>()) {
        (Ok(a), Ok(b)) => structural_eq(a, b),
        _ => a.eq(b),
    }
}

fn equal_or_same<'py>(a: &Bound<'py, PyAny>, b: &Bound<'py, PyAny>) -> PyResult<bool> {
    Ok(a.is(b) || equal(a, b)?)
}

fn same_items<'py>(a: &[Bound<'py, PyAny>], b: &[Bound<'py, PyAny>]) -> PyResult<bool> {
    if a.len() != b.len() {
        return Ok(false);
    }
    for (x, y) in a.iter().zip(b) {
        if !equal_or_same(x, y)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn hash_of(arg: &Bound<'_, PyAny>) -> Option<isize> {
    arg.cast_exact::<Expr>().ok().and_then(|arg| arg.get().hash)
}

const LISTS_BEFORE_AN_INDEX: usize = 32;

#[derive(Default)]
struct SeenInTheCore<'py> {
    lists: Vec<(u64, Vec<Bound<'py, PyAny>>)>,
    index: Option<HashMap<u64, Vec<usize>>>,
}

impl<'py> SeenInTheCore<'py> {
    fn repeats(&mut self, args: &[Bound<'py, PyAny>], hashes: u64) -> PyResult<bool> {
        let seen = |earlier: &[Bound<'py, PyAny>]| -> PyResult<bool> { Ok(same_hashes(earlier, args) && same_items(earlier, args)?) };
        match &self.index {
            Some(index) => {
                for &position in index.get(&hashes).map_or(&[][..], Vec::as_slice) {
                    if seen(&self.lists[position].1)? {
                        return Ok(true);
                    }
                }
            }
            None => {
                for (earlier_hashes, earlier) in &self.lists {
                    if *earlier_hashes == hashes && seen(earlier)? {
                        return Ok(true);
                    }
                }
            }
        }
        self.lists.push((hashes, args.to_vec()));
        if self.index.is_none() && self.lists.len() >= LISTS_BEFORE_AN_INDEX {
            let mut index: HashMap<u64, Vec<usize>> = HashMap::new();
            for (position, (earlier_hashes, _)) in self.lists.iter().enumerate() {
                index.entry(*earlier_hashes).or_default().push(position);
            }
            self.index = Some(index);
        } else if let Some(index) = &mut self.index {
            index.entry(hashes).or_default().push(self.lists.len() - 1);
        }
        Ok(false)
    }

    fn into_python(self, py: Python<'py>) -> PyResult<Bound<'py, PySet>> {
        let seen = PySet::empty(py)?;
        for (_, earlier) in self.lists {
            seen.add(PyTuple::new(py, earlier)?)?;
        }
        Ok(seen)
    }
}

fn same_hashes(a: &[Bound<'_, PyAny>], b: &[Bound<'_, PyAny>]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(x, y)| hash_of(x) == hash_of(y))
}

fn hashes_of(args: &[Bound<'_, PyAny>]) -> Option<u64> {
    args.iter().try_fold(args.len() as u64, |combined, arg| {
        hash_of(arg).map(|hash| (combined.rotate_left(5) ^ hash as u64).wrapping_mul(0x100000001b3))
    })
}

fn compares_without_python(e: &Bound<'_, PyAny>) -> bool {
    let Ok(e) = e.cast_exact::<Expr>() else { return false };
    let py = e.py();
    match &e.get().form {
        Form::Declared { .. } => true,
        Form::Symbol { name } => name.bind(py).is_exact_instance_of::<PyString>(),
        Form::Literal { value } => {
            let value = value.bind(py);
            value.is_exact_instance_of::<PyInt>()
                || value.is_exact_instance_of::<PyBool>()
                || value.is_exact_instance_of::<PyString>()
        }
        Form::Apply { .. } => false,
    }
}

fn removed_without_python<'py>(
    args: &[Bound<'py, PyAny>],
    absorbing: &Bound<'py, PyAny>,
) -> Option<Option<Bound<'py, PyAny>>> {
    let absorbing_hash = hash_of(absorbing)?;
    if sets_compare_or_hash_in_python(args) {
        return None;
    }
    let mut removed: Option<&Bound<'py, PyAny>> = None;
    for arg in args {
        if hash_of(arg)? == absorbing_hash {
            if !arg.is(absorbing) && !(compares_without_python(arg) && compares_without_python(absorbing)) {
                return None;
            }
        } else if let Some(earlier) = removed {
            if !earlier.is(arg) {
                return None;
            }
        } else {
            removed = Some(arg);
        }
    }
    Some(removed.cloned())
}

fn sets_compare_or_hash_in_python(args: &[Bound<'_, PyAny>]) -> bool {
    let mut first_with_hash = HashMap::with_capacity(args.len());
    for arg in args {
        let Some(hash) = hash_of(arg) else { return true };
        let first = first_with_hash.entry(hash).or_insert_with(|| arg.as_ptr());
        if *first != arg.as_ptr() {
            return true;
        }
    }
    false
}

fn set_of<'py>(items: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    items.py().get_type::<PySet>().call1((items,))
}

fn tuple_of<'py>(items: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    items.py().get_type::<PyTuple>().call1((items,))
}

fn sorted_items<'py>(items: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    let py = items.py();
    let items: Vec<Bound<'py, PyAny>> = py.get_type::<PyList>().call1((items,))?.try_iter()?.collect::<PyResult<_>>()?;
    Ok(PyList::new(py, sorted_expressions(&items)?)?.into_any())
}

fn ended_by_stop_iteration(equal: PyResult<bool>) -> PyResult<Option<bool>> {
    match equal {
        Ok(equal) => Ok(Some(equal)),
        Err(error) => Python::attach(|py| if error.is_instance_of::<PyStopIteration>(py) { Ok(None) } else { Err(error) }),
    }
}

struct GroupBy<'py, I> {
    items: I,
    target: Option<Bound<'py, PyAny>>,
    current: Option<Bound<'py, PyAny>>,
}

impl<'py, I: Iterator<Item = PyResult<Bound<'py, PyAny>>>> GroupBy<'py, I> {
    fn new(items: I) -> Self {
        GroupBy { items, target: None, current: None }
    }

    fn advance(&mut self) -> PyResult<bool> {
        match self.items.next() {
            Some(item) => {
                self.current = Some(item?);
                Ok(true)
            }
            None => Ok(false),
        }
    }

    fn next_group(&mut self) -> PyResult<Option<(Bound<'py, PyAny>, isize)>> {
        loop {
            if let Some(current) = &self.current {
                let Some(target) = &self.target else { break };
                match ended_by_stop_iteration(equal_or_same(target, current))? {
                    Some(true) => {}
                    Some(false) => break,
                    None => return Ok(None),
                }
            }
            if !self.advance()? {
                return Ok(None);
            }
        }
        let target = self.current.clone().expect("a group starts at an item");
        self.target = Some(target.clone());
        let mut copies = 0;
        loop {
            if self.current.is_none() && !self.advance()? {
                break;
            }
            match ended_by_stop_iteration(equal_or_same(&target, self.current.as_ref().expect("an item was read")))? {
                Some(true) => {}
                Some(false) | None => break,
            }
            self.current = None;
            copies += 1;
        }
        Ok(Some((target, copies)))
    }
}

pub fn apply_property_steps<'py>(
    normaliser: &Bound<'py, Normaliser>,
    head: &Bound<'py, Expr>,
    args: Vec<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = head.py();
    let properties = properties_of(head)?;
    let node = Node {
        normaliser,
        head,
        is_associative: properties.is_some_and(|properties| properties.is_associative),
        is_commutative: properties.is_some_and(|properties| properties.is_commutative),
        properties,
    };
    let identity = properties.and_then(|properties| properties.identity_element.as_ref()).map(|identity| identity.bind(py));
    if !node.is_associative && args.len() != 2 {
        return node.applied(args);
    }
    let settled = if node.steps().iter().any(|step| step.action == Action::PythonWhole) {
        let args = PyList::new(py, &args)?.into_any();
        Settled::Object(node.objects_until_unchanged(args, PySet::empty(py)?, None)?)
    } else {
        node.items_until_unchanged(args)?
    };
    let mut args = match settled {
        Settled::Items(args) => args,
        Settled::Object(args) => {
            if args.len()? == 1 {
                return args.get_item(0);
            }
            if let (false, Some(identity)) = (args.is_truthy()?, identity) {
                return Ok(identity.clone());
            }
            return node.applied(args.try_iter()?.collect::<PyResult<_>>()?);
        }
    };
    if args.len() == 1 {
        return Ok(args.pop().expect("one argument"));
    }
    if let (true, Some(identity)) = (args.is_empty(), identity) {
        return Ok(identity.clone());
    }
    node.applied(args)
}

impl<'py> Node<'_, 'py> {
    fn steps(&self) -> Arc<[ResolvedStep]> {
        match self.properties {
            Some(properties) => properties.steps(self.head.py()),
            None => Arc::new([]),
        }
    }

    fn applied(&self, args: Vec<Bound<'py, PyAny>>) -> PyResult<Bound<'py, PyAny>> {
        let args = if self.is_commutative { sorted_expressions(&args)? } else { args };
        Ok(apply(self.head, &PyTuple::new(self.head.py(), &args)?)?.into_any())
    }

    fn never_stops(&self, args: &Bound<'py, PyAny>) -> PyResult<PyErr> {
        Ok(PyRuntimeError::new_err(format!("the steps for {} never stop changing {}", self.head.repr()?, args.repr()?)))
    }

    fn call(&self, step: &ResolvedStep, first: Bound<'py, PyAny>, second: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = self.head.py();
        let function = step.function.bind(py);
        match &step.declared_value {
            Some(value) => function.call1((first, second, value.bind(py))),
            None => function.call1((first, second)),
        }
    }

    fn items_until_unchanged(&self, mut args: Vec<Bound<'py, PyAny>>) -> PyResult<Settled<'py>> {
        let py = self.head.py();
        let mut seen_before = SeenInTheCore::default();
        let mut seen_before_in_python: Option<Bound<'py, PySet>> = None;
        loop {
            if self.is_commutative {
                args = sorted_expressions(&args)?;
            }
            let hashes = if seen_before_in_python.is_none() { hashes_of(&args) } else { None };
            let repeated = match hashes {
                Some(hashes) => seen_before.repeats(&args, hashes)?,
                None => {
                    let seen = match &seen_before_in_python {
                        Some(seen) => seen.clone(),
                        None => {
                            let seen = std::mem::take(&mut seen_before).into_python(py)?;
                            seen_before_in_python = Some(seen.clone());
                            seen
                        }
                    };
                    let repeated = seen.contains(PyTuple::new(py, &args)?)?;
                    if !repeated {
                        seen.add(PyTuple::new(py, &args)?)?;
                    }
                    repeated
                }
            };
            if repeated {
                return Err(self.never_stops(&PyList::new(py, &args)?.into_any())?);
            }
            let mut after_steps = args.clone();
            let mut after_steps_is_args = true;
            let mut steps = self.steps();
            let mut position = 0;
            while let Some(step) = next_step(&steps, position) {
                if step.action == Action::PythonWhole {
                    let args = PyList::new(py, &args)?.into_any();
                    let after_steps =
                        if after_steps_is_args { args.clone() } else { PyList::new(py, &after_steps)?.into_any() };
                    let seen = match seen_before_in_python {
                        Some(seen) => seen,
                        None => seen_before.into_python(py)?,
                    };
                    let resume = Some((after_steps, step.position));
                    return Ok(Settled::Object(self.objects_until_unchanged(args, seen, resume)?));
                }
                position = step.position + 1;
                let version = steps_version();
                let same_object;
                (after_steps, same_object) = self.items_after_step(step, after_steps)?;
                after_steps_is_args &= same_object;
                if steps_version() != version {
                    steps = self.steps();
                }
            }
            if same_items(&after_steps, &args)? {
                return Ok(Settled::Items(args));
            }
            args = after_steps;
        }
    }

    fn items_after_step(
        &self,
        step: &ResolvedStep,
        args: Vec<Bound<'py, PyAny>>,
    ) -> PyResult<(Vec<Bound<'py, PyAny>>, bool)> {
        let py = self.head.py();
        let value = step.declared_value.as_ref().map(|value| value.bind(py));
        match step.action {
            Action::OnlyTheAbsorbingElement => {
                self.only_the_absorbing_element(step, args, value.expect("absorbing_element has a value"))
            }
            Action::PythonWhole => unreachable!("heads with whole steps keep their arguments in Python lists"),
            _ => Ok((self.per_argument(step, args.into_iter().map(Ok))?, false)),
        }
    }

    fn per_argument(
        &self,
        step: &ResolvedStep,
        args: impl Iterator<Item = PyResult<Bound<'py, PyAny>>>,
    ) -> PyResult<Vec<Bound<'py, PyAny>>> {
        let py = self.head.py();
        let value = step.declared_value.as_ref().map(|value| value.bind(py));
        let mut groups = GroupBy::new(args);
        let mut kept = Vec::new();
        while let Some((arg, copies)) = groups.next_group()? {
            let keep = match step.action {
                Action::NoCopiesOfTheIdentity => {
                    Keep::Count(if equal(&arg, value.expect("identity_element has a value"))? { 0 } else { copies })
                }
                Action::OneCopyOfEach => Keep::Count(copies.min(1)),
                _ => keep_of(self.call(step, arg.clone(), copies.into_pyobject(py)?.into_any())?),
            };
            let none_kept = match &keep {
                Keep::Count(count) => *count == 0,
                Keep::Object(kept) => kept.eq(0)?,
            };
            let keep = if none_kept && !has_a_value(self.normaliser, &arg)? { Keep::Count(copies) } else { keep };
            match keep {
                Keep::Count(count) => kept.extend(std::iter::repeat_n(arg, count.max(0) as usize)),
                Keep::Object(count) => {
                    let repeated = PyList::new(py, [&arg])?.as_any().mul(count)?;
                    for item in repeated.try_iter()? {
                        kept.push(item?);
                    }
                }
            }
        }
        Ok(kept)
    }

    fn only_the_absorbing_element(
        &self,
        step: &ResolvedStep,
        args: Vec<Bound<'py, PyAny>>,
        absorbing: &Bound<'py, PyAny>,
    ) -> PyResult<(Vec<Bound<'py, PyAny>>, bool)> {
        let py = self.head.py();
        let mut found = false;
        for arg in &args {
            if equal_or_same(arg, absorbing)? {
                found = true;
                break;
            }
        }
        if !found && !sets_compare_or_hash_in_python(&args) {
            return Ok((args, true));
        }
        if let Some(removed) = found.then(|| removed_without_python(&args, absorbing)).flatten() {
            let keeps_all = match removed.map(|arg| has_a_value(self.normaliser, &arg)) {
                Some(Ok(has_a_value)) => !has_a_value,
                Some(Err(error)) if !error.is_instance_of::<PyStopIteration>(py) => return Err(error),
                _ => false,
            };
            return Ok(if keeps_all { (args, true) } else { (vec![absorbing.clone()], false) });
        }
        let args = PyList::new(py, args)?.into_any();
        let new_args = if found { PyList::new(py, [absorbing])?.into_any() } else { args.clone() };
        let kept = self.keeping_arguments_without_a_value(step, args.clone(), new_args)?;
        Ok((kept.try_iter()?.collect::<PyResult<_>>()?, kept.is(&args)))
    }

    fn keeping_arguments_without_a_value(
        &self,
        step: &ResolvedStep,
        args: Bound<'py, PyAny>,
        new_args: Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        if self.is_associative {
            let added = set_of(&new_args)?.sub(set_of(&args)?)?;
            for added in added.try_iter()? {
                let added = added?;
                if !added.getattr("is_atom")?.is_truthy()? && added.getattr("head")?.eq(self.head)? {
                    let (name, head) = (step.function.bind(self.head.py()).getattr("__name__")?, self.head.repr()?);
                    return Err(PyValueError::new_err(format!(
                        "the step {} put {} among the arguments of {head}: {head} is associative, so the step \
                         has to put the arguments of {} there instead",
                        name.str()?,
                        added.repr()?,
                        added.repr()?
                    )));
                }
            }
        }
        let removed = set_of(&args)?.sub(set_of(&new_args)?)?;
        for arg in removed.try_iter()? {
            match has_a_value(self.normaliser, &arg?) {
                Ok(true) => {}
                Ok(false) => return Ok(args),
                Err(error) if error.is_instance_of::<PyStopIteration>(self.head.py()) => break,
                Err(error) => return Err(error),
            }
        }
        Ok(new_args)
    }

    fn objects_until_unchanged(
        &self,
        mut args: Bound<'py, PyAny>,
        seen_before: Bound<'py, PySet>,
        mut resume: Option<(Bound<'py, PyAny>, usize)>,
    ) -> PyResult<Bound<'py, PyAny>> {
        loop {
            let (mut after_steps, mut position) = match resume.take() {
                Some(resume) => resume,
                None => {
                    if self.is_commutative {
                        args = sorted_items(&args)?;
                    }
                    if seen_before.contains(tuple_of(&args)?)? {
                        return Err(self.never_stops(&args)?);
                    }
                    seen_before.add(tuple_of(&args)?)?;
                    (args.clone(), 0)
                }
            };
            while let Some(step) = next_step(&self.steps(), position) {
                position = step.position + 1;
                after_steps = self.object_after_step(step, after_steps)?;
            }
            if after_steps.eq(&args)? {
                return Ok(args);
            }
            args = after_steps;
        }
    }

    fn object_after_step(&self, step: &ResolvedStep, args: Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        match step.action {
            Action::PythonWhole | Action::OnlyTheAbsorbingElement => {
                let new_args = self.call(step, self.head.clone().into_any(), args.clone())?;
                self.keeping_arguments_without_a_value(step, args, new_args)
            }
            _ => Ok(PyList::new(self.head.py(), self.per_argument(step, args.try_iter()?)?)?.into_any()),
        }
    }
}
