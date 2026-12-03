use std::cmp::Ordering;
use std::collections::HashMap;
use std::sync::{Arc, Mutex, PoisonError};

use pyo3::prelude::*;
use pyo3::intern;
use pyo3::types::{PyList, PyString, PyTuple};

use super::{apply, compare_expressions, expect_kind, same_kind, structural_eq, Expr, Form, KindRef};

const ROUNDS: usize = 16;

struct Counted {
    written: Py<Expr>,
    count_first: bool,
    count_kind: KindRef,
    kind: Py<PyAny>,
    one: Py<PyAny>,
    zero: Py<PyAny>,
    always_defined: bool,
    commutative: bool,
    associative: bool,
}

enum Repetition {
    Absent,
    Idempotent,
    Counted(Counted),
}

struct Spec {
    associative: bool,
    commutative: bool,
    identity: Option<Py<Expr>>,
    absorbing: Option<Py<Expr>>,
    has_evaluator: bool,
    repetition: Repetition,
}

type Declared<'py> = (bool, bool, Option<Bound<'py, Expr>>, Option<Bound<'py, Expr>>, bool, Bound<'py, PyAny>);
type Written<'py> = (Bound<'py, Expr>, bool, Bound<'py, PyAny>, Bound<'py, PyAny>, Bound<'py, PyAny>, bool, bool, bool);

fn spec_from(found: &Bound<'_, PyAny>) -> PyResult<Spec> {
    let (associative, commutative, identity, absorbing, has_evaluator, repetition): Declared = found.extract()?;
    let repetition = if repetition.is_none() {
        Repetition::Absent
    } else if repetition.cast::<PyTuple>().is_err() {
        Repetition::Idempotent
    } else {
        let (written, count_first, kind, one, zero, always_defined, commutative, associative): Written =
            repetition.extract()?;
        Repetition::Counted(Counted {
            written: written.unbind(),
            count_first,
            count_kind: expect_kind(&kind)?,
            kind: kind.unbind(),
            one: one.unbind(),
            zero: zero.unbind(),
            always_defined,
            commutative,
            associative,
        })
    };
    Ok(Spec {
        associative,
        commutative,
        identity: identity.map(Bound::unbind),
        absorbing: absorbing.map(Bound::unbind),
        has_evaluator,
        repetition,
    })
}

fn same<'py>(a: &Bound<'py, Expr>, b: &Bound<'py, Expr>) -> PyResult<bool> {
    Ok(a.is(b) || structural_eq(a, b)?)
}

fn is_literal(e: &Bound<'_, Expr>) -> bool {
    matches!(e.get().form, Form::Literal { .. })
}

fn headed_by<'py>(e: &Bound<'py, Expr>, head: &Bound<'py, Expr>) -> PyResult<bool> {
    match &e.get().form {
        Form::Apply { head: found, .. } => same(found.bind(e.py()), head),
        _ => Ok(false),
    }
}

fn arguments<'py>(e: &Bound<'py, Expr>) -> PyResult<Vec<Bound<'py, Expr>>> {
    let Form::Apply { args, .. } = &e.get().form else {
        return Ok(Vec::new());
    };
    let mut found = Vec::with_capacity(args.bind(e.py()).len());
    for arg in args.bind(e.py()).iter() {
        found.push(arg.cast_into()?);
    }
    Ok(found)
}

fn place_in_order<'py>(sorted: &[Bound<'py, Expr>], e: &Bound<'py, Expr>) -> PyResult<usize> {
    let (mut low, mut high) = (0, sorted.len());
    if let Some(last) = sorted.last() {
        if compare_expressions(last, e)? != Ordering::Greater {
            return Ok(high);
        }
        high -= 1;
    }
    while low < high {
        let middle = (low + high) / 2;
        if compare_expressions(&sorted[middle], e)? == Ordering::Greater {
            high = middle;
        } else {
            low = middle + 1;
        }
    }
    Ok(low)
}

fn in_order<'py>(items: Vec<Bound<'py, Expr>>) -> PyResult<Vec<Bound<'py, Expr>>> {
    let mut sorted: Vec<Bound<'py, Expr>> = Vec::with_capacity(items.len());
    for item in items {
        let place = place_in_order(&sorted, &item)?;
        sorted.insert(place, item);
    }
    Ok(sorted)
}

fn unchanged<'py>(original: &Bound<'py, Expr>, args: &[Bound<'py, Expr>]) -> bool {
    let Form::Apply { args: before, .. } = &original.get().form else {
        return false;
    };
    let before = before.bind(original.py());
    before.len() == args.len() && before.iter_borrowed().zip(args).all(|(old, new)| old.is(new))
}

fn built<'py>(
    head: &Bound<'py, Expr>,
    args: Vec<Bound<'py, Expr>>,
    original: Option<&Bound<'py, Expr>>,
) -> PyResult<Bound<'py, Expr>> {
    match original {
        Some(original) if unchanged(original, &args) => Ok(original.clone()),
        _ => apply(head, &PyTuple::new(head.py(), args)?),
    }
}

struct Entry<'py> {
    base: Bound<'py, Expr>,
    arg: Bound<'py, Expr>,
    count: Option<Bound<'py, PyAny>>,
    copies: usize,
    others: Vec<(Option<Bound<'py, PyAny>>, Bound<'py, Expr>)>,
}

struct Accumulator<'a, 'py> {
    streaming: &'a Bound<'py, Streaming>,
    head: &'a Bound<'py, Expr>,
    spec: &'a Spec,
    literals: Vec<Bound<'py, Expr>>,
    entries: Vec<Entry<'py>>,
    order: Vec<usize>,
    only_literals: bool,
    saw_absorbing: bool,
    refused: bool,
    in_order: bool,
    repeated: usize,
    identity_has_a_value: Option<bool>,
}

impl<'a, 'py> Accumulator<'a, 'py> {
    fn new(streaming: &'a Bound<'py, Streaming>, head: &'a Bound<'py, Expr>, spec: &'a Spec) -> Self {
        Accumulator {
            streaming,
            head,
            spec,
            literals: Vec::new(),
            entries: Vec::new(),
            order: Vec::new(),
            only_literals: true,
            saw_absorbing: false,
            refused: false,
            in_order: true,
            repeated: 0,
            identity_has_a_value: None,
        }
    }

    fn push(&mut self, arg: Bound<'py, Expr>) -> PyResult<()> {
        if !headed_by(&arg, self.head)? {
            return self.push_one(arg);
        }
        for inner in arguments(&arg)? {
            if self.streaming.get().pushes_again {
                self.push(inner)?;
            } else {
                self.push_one(inner)?;
            }
        }
        Ok(())
    }

    fn push_one(&mut self, arg: Bound<'py, Expr>) -> PyResult<()> {
        if self.spec.has_evaluator && !self.refused && is_literal(&arg) {
            self.literals.push(arg);
            return Ok(());
        }
        self.only_literals = false;
        self.insert(arg)
    }

    fn removes_identity(&mut self) -> PyResult<bool> {
        if let (None, Some(identity)) = (self.identity_has_a_value, &self.spec.identity) {
            self.identity_has_a_value = Some(Streaming::valued(self.streaming, identity.bind(self.head.py()))?);
        }
        Ok(self.identity_has_a_value == Some(true))
    }

    fn insert(&mut self, arg: Bound<'py, Expr>) -> PyResult<()> {
        let py = self.head.py();
        if let Some(absorbing) = &self.spec.absorbing {
            if same(&arg, absorbing.bind(py))? {
                self.saw_absorbing = true;
            }
        }
        if let Some(identity) = &self.spec.identity {
            if same(&arg, identity.bind(py))? && self.removes_identity()? {
                return Ok(());
            }
        }
        let (count, base) = self.split(&arg)?;
        self.in_order = self.in_order && count.is_none();
        let grouped = !matches!(self.spec.repetition, Repetition::Absent);
        let (mut low, mut high) = (0, self.order.len());
        let mut found = None;
        if let Some(&last) = self.order.last() {
            match compare_expressions(&self.entries[last].base, &base)? {
                Ordering::Less => low = high,
                Ordering::Equal if grouped => found = Some(last),
                Ordering::Equal => low = high,
                Ordering::Greater => high -= 1,
            }
        }
        while found.is_none() && low < high {
            let middle = (low + high) / 2;
            match compare_expressions(&self.entries[self.order[middle]].base, &base)? {
                Ordering::Less => low = middle + 1,
                Ordering::Equal if grouped => found = Some(self.order[middle]),
                Ordering::Equal => low = middle + 1,
                Ordering::Greater => high = middle,
            }
        }
        let Some(place) = found else {
            self.order.insert(low, self.entries.len());
            self.entries.push(Entry { base, arg, count, copies: 1, others: Vec::new() });
            return Ok(());
        };
        let entry = &mut self.entries[place];
        self.repeated += usize::from(entry.copies == 1);
        entry.copies += 1;
        if let Repetition::Counted(counted) = &self.spec.repetition {
            if counted.always_defined {
                let one = counted.one.bind(py);
                let before = entry.count.take().unwrap_or_else(|| one.clone());
                entry.count = Some(before.add(count.as_ref().unwrap_or(one))?);
            } else {
                entry.others.push((count, arg));
            }
        }
        Ok(())
    }

    fn split(&self, arg: &Bound<'py, Expr>) -> PyResult<(Option<Bound<'py, PyAny>>, Bound<'py, Expr>)> {
        let py = arg.py();
        let Repetition::Counted(counted) = &self.spec.repetition else {
            return Ok((None, arg.clone()));
        };
        let written = counted.written.bind(py);
        if !headed_by(arg, written)? {
            return Ok((None, arg.clone()));
        }
        let mut parts = arguments(arg)?;
        let counts = |part: &Bound<'py, Expr>| is_literal(part) && same_kind(part.get().kind, counted.count_kind);
        let place = if counted.commutative {
            parts.iter().position(counts)
        } else if parts.is_empty() {
            None
        } else {
            Some(if counted.count_first { 0 } else { parts.len() - 1 }).filter(|&place| counts(&parts[place]))
        };
        let Some(place) = place else {
            return Ok((None, arg.clone()));
        };
        let literal = parts.remove(place);
        let Form::Literal { value } = &literal.get().form else {
            return Ok((None, arg.clone()));
        };
        let count = Some(value.bind(py).clone());
        match parts.len() {
            1 => Ok((count, parts.remove(0))),
            0 => Ok((None, arg.clone())),
            _ if counted.associative => Ok((count, apply(written, &PyTuple::new(py, parts)?)?)),
            _ => Ok((None, arg.clone())),
        }
    }

    fn fold_literals(&mut self) -> PyResult<()> {
        if !self.spec.has_evaluator || self.refused || self.literals.len() < 2 {
            return Ok(());
        }
        let literals = in_order(std::mem::take(&mut self.literals))?;
        match Streaming::evaluated(self.streaming, self.head, &literals)? {
            Some(folded) if is_literal(&folded) => self.literals.push(folded),
            _ => {
                self.refused = true;
                for literal in literals {
                    self.insert(literal)?;
                }
            }
        }
        Ok(())
    }

    fn absorbed(&self) -> PyResult<bool> {
        let py = self.head.py();
        let Some(absorbing) = &self.spec.absorbing else {
            return Ok(false);
        };
        let absorbing = absorbing.bind(py);
        let mut present = self.saw_absorbing;
        for literal in &self.literals {
            present = present || same(literal, absorbing)?;
        }
        if !present {
            return Ok(false);
        }
        for entry in &self.entries {
            for arg in std::iter::once(&entry.arg).chain(entry.others.iter().map(|(_, arg)| arg)) {
                if !same(arg, absorbing)? && !Streaming::valued(self.streaming, arg)? {
                    return Ok(false);
                }
            }
        }
        Ok(true)
    }

    fn without_identity_literals(&mut self) -> PyResult<()> {
        let py = self.head.py();
        let Some(identity) = &self.spec.identity else {
            return Ok(());
        };
        if self.literals.is_empty() || !self.removes_identity()? {
            return Ok(());
        }
        let mut kept = Vec::with_capacity(self.literals.len());
        for literal in std::mem::take(&mut self.literals) {
            if !same(&literal, identity.bind(py))? {
                kept.push(literal);
            }
        }
        self.literals = kept;
        Ok(())
    }

    fn settles(&self, written: &Bound<'py, Expr>, base: &Bound<'py, Expr>) -> PyResult<bool> {
        let py = written.py();
        if is_literal(written) && self.spec.has_evaluator && !self.refused {
            return Ok(false);
        }
        for element in [&self.spec.absorbing, &self.spec.identity].into_iter().flatten() {
            if same(written, element.bind(py))? {
                return Ok(false);
            }
        }
        if !self.streaming.get().pushes_again {
            return Ok(true);
        }
        Ok(!headed_by(written, self.head)? && same(&self.split(written)?.1, base)?)
    }

    fn written_out(&mut self) -> PyResult<(Vec<Bound<'py, Expr>>, bool)> {
        let py = self.head.py();
        let mut args = Vec::with_capacity(self.entries.len());
        let mut settled = true;
        for entry in self.order.iter().map(|&place| &self.entries[place]) {
            let counted = match &self.spec.repetition {
                Repetition::Counted(counted) if entry.copies > 1 => counted,
                _ => {
                    args.push(entry.arg.clone());
                    continue;
                }
            };
            self.in_order = false;
            let one = counted.one.bind(py);
            let mut left_alone = Vec::new();
            let total = if counted.always_defined {
                entry.count.clone().unwrap_or_else(|| one.clone())
            } else {
                let members = std::iter::once((&entry.count, &entry.arg))
                    .chain(entry.others.iter().map(|(count, arg)| (count, arg)));
                let mut defined = Vec::new();
                for (count, arg) in members.clone() {
                    let count = count.as_ref().unwrap_or(one);
                    if Streaming::is_defined(self.streaming, counted, count, &entry.base)? {
                        defined.push(count.clone());
                    } else {
                        left_alone.push(arg.clone());
                    }
                }
                let mut total = None;
                if defined.len() > 1 {
                    let mut sum = defined[0].clone();
                    for count in &defined[1..] {
                        sum = sum.add(count)?;
                    }
                    if Streaming::is_defined(self.streaming, counted, &sum, &entry.base)? {
                        total = Some(sum);
                    }
                }
                let Some(total) = total else {
                    args.extend(members.map(|(_, arg)| arg.clone()));
                    continue;
                };
                total
            };
            if total.eq(counted.zero.bind(py))? {
                let valued = if counted.always_defined {
                    Streaming::valued(self.streaming, &entry.base)?
                } else {
                    Streaming::valued(self.streaming, &Streaming::as_written(counted, &total, &entry.base)?)?
                };
                if valued {
                    args.extend(left_alone);
                    continue;
                }
            }
            let written = Streaming::written(self.streaming, counted, &total, &entry.base)?;
            settled = settled && self.settles(&written, &entry.base)?;
            args.push(written);
            args.extend(left_alone);
        }
        Ok((args, settled))
    }

    fn finish(mut self, original: Option<&Bound<'py, Expr>>) -> PyResult<Bound<'py, Expr>> {
        let py = self.head.py();
        if self.spec.has_evaluator && self.only_literals {
            if let Some(result) = Streaming::evaluated(self.streaming, self.head, &self.literals)? {
                return Ok(result);
            }
        }
        let mut round = 0;
        let written = loop {
            self.fold_literals()?;
            if self.absorbed()? {
                if let Some(absorbing) = &self.spec.absorbing {
                    return Ok(absorbing.bind(py).clone());
                }
            }
            self.without_identity_literals()?;
            let (written, settled) = self.written_out()?;
            round += 1;
            if settled || round == ROUNDS {
                break written;
            }
            if !self.streaming.get().pushes_again {
                match self.left_as_written(written)? {
                    Some(written) => break written,
                    None => return self.finish_absorbed(),
                }
            }
            self.entries.clear();
            self.order.clear();
            self.saw_absorbing = false;
            self.in_order = true;
            self.repeated = 0;
            for arg in written {
                self.push(arg)?;
            }
        };
        let mut args = std::mem::take(&mut self.literals);
        args.extend(written);
        if !self.in_order {
            args = in_order(args)?;
        }
        match args.len() {
            0 => self.nothing_left(original),
            1 => Ok(args.remove(0)),
            _ => built(self.head, args, original),
        }
    }

    fn keeps(&mut self) -> PyResult<bool> {
        if self.refused || (self.spec.has_evaluator && self.only_literals) {
            return Ok(false);
        }
        self.fold_literals()?;
        if self.refused || self.absorbed()? {
            return Ok(false);
        }
        self.without_identity_literals()?;
        if self.repeated == 0 {
            return Ok(self.literals.len() + self.entries.len() > 1);
        }
        if let Repetition::Counted(Counted { always_defined: false, .. }) = &self.spec.repetition {
            return Ok(false);
        }
        let (written, settled) = self.written_out()?;
        Ok(settled && self.literals.len() + written.len() > 1)
    }

    fn settle(&mut self) -> PyResult<()> {
        if self.keeps()? {
            return Ok(());
        }
        let fresh = Accumulator::new(self.streaming, self.head, self.spec);
        let result = std::mem::replace(self, fresh).finish(None)?;
        self.push(result)
    }

    fn finish_absorbed(&self) -> PyResult<Bound<'py, Expr>> {
        match &self.spec.absorbing {
            Some(absorbing) => Ok(absorbing.bind(self.head.py()).clone()),
            None => self.nothing_left(None),
        }
    }

    fn left_as_written(&mut self, written: Vec<Bound<'py, Expr>>) -> PyResult<Option<Vec<Bound<'py, Expr>>>> {
        let py = self.head.py();
        let mut rest = Vec::with_capacity(written.len());
        for arg in written {
            if self.spec.has_evaluator && !self.refused && is_literal(&arg) {
                self.literals.push(arg);
            } else {
                rest.push(arg);
            }
        }
        if self.literals.len() > 1 {
            let literals = in_order(std::mem::take(&mut self.literals))?;
            match Streaming::evaluated(self.streaming, self.head, &literals)? {
                Some(folded) if is_literal(&folded) => self.literals.push(folded),
                _ => self.literals = literals,
            }
        }
        if let Some(absorbing) = &self.spec.absorbing {
            let absorbing = absorbing.bind(py);
            let mut present = false;
            let mut valued = true;
            for arg in self.literals.iter().chain(&rest) {
                if same(arg, absorbing)? {
                    present = true;
                } else {
                    valued = valued && Streaming::valued(self.streaming, arg)?;
                }
            }
            if present && valued {
                return Ok(None);
            }
        }
        if let Some(identity) = &self.spec.identity {
            if self.removes_identity()? {
                let mut kept = Vec::with_capacity(rest.len());
                for arg in rest {
                    if !same(&arg, identity.bind(py))? {
                        kept.push(arg);
                    }
                }
                rest = kept;
                self.without_identity_literals()?;
            }
        }
        Ok(Some(rest))
    }

    fn nothing_left(&self, original: Option<&Bound<'py, Expr>>) -> PyResult<Bound<'py, Expr>> {
        let py = self.head.py();
        if let Some(identity) = &self.spec.identity {
            return Ok(identity.bind(py).clone());
        }
        match Streaming::evaluated(self.streaming, self.head, &[])? {
            Some(literal) => Ok(literal),
            None => built(self.head, Vec::new(), original),
        }
    }
}

#[pyclass(frozen, module = "exprcore", name = "_Streaming")]
pub(crate) struct Streaming {
    ask: Py<PyAny>,
    hooks: Py<PyAny>,
    pushes_again: bool,
    specs: Mutex<HashMap<usize, (Py<Expr>, Option<Arc<Spec>>)>>,
}

impl Streaming {
    fn hook<'py>(this: &Bound<'py, Self>, name: &Bound<'py, PyString>) -> PyResult<Bound<'py, PyAny>> {
        this.get().hooks.bind(this.py()).getattr(name)
    }

    fn spec(this: &Bound<'_, Self>, head: &Bound<'_, Expr>) -> PyResult<Option<Arc<Spec>>> {
        let key = head.as_ptr() as usize;
        let specs = &this.get().specs;
        let known = specs.lock().unwrap_or_else(PoisonError::into_inner).get(&key).map(|(_, spec)| spec.clone());
        if let Some(spec) = known {
            return Ok(spec);
        }
        let found = Self::hook(this, intern!(this.py(), "spec_of"))?.call1((head,))?;
        let spec = if found.is_none() { None } else { Some(Arc::new(spec_from(&found)?)) };
        let kept = (head.clone().unbind(), spec.clone());
        specs.lock().unwrap_or_else(PoisonError::into_inner).insert(key, kept);
        Ok(spec)
    }

    fn valued(this: &Bound<'_, Self>, e: &Bound<'_, Expr>) -> PyResult<bool> {
        match e.get().form {
            Form::Apply { .. } => Self::hook(this, intern!(this.py(), "has_a_value"))?.call1((this, e))?.is_truthy(),
            _ => Ok(true),
        }
    }

    fn evaluated<'py>(
        this: &Bound<'py, Self>,
        head: &Bound<'py, Expr>,
        literals: &[Bound<'py, Expr>],
    ) -> PyResult<Option<Bound<'py, Expr>>> {
        let py = head.py();
        let result = Self::hook(this, intern!(this.py(), "evaluate"))?.call1((head, PyList::new(py, literals)?))?;
        if result.is_none() {
            return Ok(None);
        }
        Ok(Some(result.cast_into()?))
    }

    fn as_written<'py>(
        counted: &Counted,
        count: &Bound<'py, PyAny>,
        base: &Bound<'py, Expr>,
    ) -> PyResult<Bound<'py, Expr>> {
        let py = base.py();
        let literal = counted.kind.bind(py).call1((count,))?;
        let base = base.clone().into_any();
        let args = if counted.count_first { [literal, base] } else { [base, literal] };
        apply(counted.written.bind(py), &PyTuple::new(py, args)?)
    }

    fn is_defined<'py>(
        this: &Bound<'py, Self>,
        counted: &Counted,
        count: &Bound<'py, PyAny>,
        base: &Bound<'py, Expr>,
    ) -> PyResult<bool> {
        if counted.always_defined {
            return Ok(true);
        }
        let written = Self::as_written(counted, count, base)?;
        Self::hook(this, intern!(this.py(), "defined"))?.call1((this, written))?.is_truthy()
    }

    fn written<'py>(
        this: &Bound<'py, Self>,
        counted: &Counted,
        count: &Bound<'py, PyAny>,
        base: &Bound<'py, Expr>,
    ) -> PyResult<Bound<'py, Expr>> {
        let py = base.py();
        if count.eq(counted.one.bind(py))? {
            return Ok(base.clone());
        }
        let function = counted.written.bind(py);
        let literal: Bound<'py, Expr> = counted.kind.bind(py).call1((count,))?.cast_into()?;
        let parts = if counted.count_first { [literal, base.clone()] } else { [base.clone(), literal] };
        let mut args = Vec::with_capacity(2);
        for part in parts {
            if counted.associative && headed_by(&part, function)? {
                args.extend(arguments(&part)?);
            } else {
                args.push(part);
            }
        }
        Self::at(this, function, args, None)
    }

    fn at<'py>(
        this: &Bound<'py, Self>,
        head: &Bound<'py, Expr>,
        args: Vec<Bound<'py, Expr>>,
        original: Option<&Bound<'py, Expr>>,
    ) -> PyResult<Bound<'py, Expr>> {
        let py = head.py();
        let spec = Self::spec(this, head)?;
        if let Some(spec) = spec.as_deref().filter(|spec| spec.associative && spec.commutative) {
            let mut accumulator = Accumulator::new(this, head, spec);
            for arg in args {
                accumulator.push(arg)?;
            }
            return accumulator.finish(original);
        }
        if spec.is_none() && !args.iter().all(is_literal) {
            return built(head, args, original);
        }
        let result: Bound<'py, Expr> =
            Self::hook(this, intern!(py, "at_node"))?.call1((this, head, PyList::new(py, &args)?))?.cast_into()?;
        match original {
            Some(original) if headed_by(&result, head)? && unchanged(original, &arguments(&result)?) => {
                Ok(original.clone())
            }
            _ => Ok(result),
        }
    }

    fn skipped<'py>(this: &Bound<'py, Self>, e: &Bound<'py, Expr>, head: &Bound<'py, Expr>) -> PyResult<bool> {
        let py = e.py();
        match &head.get().form {
            Form::Declared { name, .. } if name.bind(py).to_cow()? == "Lambda" => {
                Self::hook(this, intern!(this.py(), "is_lambda"))?.call1((e,))?.is_truthy()
            }
            _ => Ok(false),
        }
    }

    fn pushed<'py>(
        this: &Bound<'py, Self>,
        accumulator: &mut Accumulator<'_, 'py>,
        outer: Option<&Bound<'py, Expr>>,
        args: &Bound<'py, PyTuple>,
    ) -> PyResult<()> {
        let py = args.py();
        for (place, arg) in args.iter().enumerate() {
            let arg: Bound<'py, Expr> = arg.cast_into()?;
            let inner = match (&arg.get().form, outer.map(|outer| &outer.get().form)) {
                (Form::Apply { head, args }, Some(Form::Apply { head: above, .. })) if place == 0 && head.is(above) => {
                    Some(args.bind(py))
                }
                _ => None,
            };
            let Some(inner) = inner else {
                accumulator.push(Self::walk(this, &arg)?)?;
                continue;
            };
            if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while normalising".as_ptr()) } != 0 {
                return Err(PyErr::fetch(py));
            }
            let settled = Self::pushed(this, accumulator, outer, inner).and_then(|()| accumulator.settle());
            unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
            settled?;
        }
        Ok(())
    }

    fn walked<'py>(this: &Bound<'py, Self>, e: &Bound<'py, Expr>) -> PyResult<Bound<'py, Expr>> {
        let py = e.py();
        let Form::Apply { head: found, args } = &e.get().form else {
            return Ok(e.clone());
        };
        let found = found.bind(py);
        if Self::skipped(this, e, found)? {
            return Ok(e.clone());
        }
        let head = Self::walk(this, found)?;
        let spec = Self::spec(this, &head)?;
        let original = Some(e).filter(|_| head.is(found));
        if let Some(spec) = spec.as_deref().filter(|spec| spec.associative && spec.commutative) {
            let mut accumulator = Accumulator::new(this, &head, spec);
            Self::pushed(this, &mut accumulator, original, args.bind(py))?;
            return accumulator.finish(original);
        }
        let flat = spec.as_deref().is_some_and(|spec| spec.associative);
        let mut walked = Vec::with_capacity(args.bind(py).len());
        for arg in args.bind(py).iter() {
            let arg = Self::walk(this, &arg.cast_into()?)?;
            if flat && headed_by(&arg, &head)? {
                walked.extend(arguments(&arg)?);
            } else {
                walked.push(arg);
            }
        }
        Self::at(this, &head, walked, original)
    }
}

#[pymethods]
impl Streaming {
    #[new]
    fn new(ask: Py<PyAny>, hooks: Py<PyAny>, pushes_again: bool) -> Self {
        Streaming { ask, hooks, pushes_again, specs: Mutex::new(HashMap::new()) }
    }

    #[getter]
    fn ask(&self, py: Python<'_>) -> Py<PyAny> {
        self.ask.clone_ref(py)
    }

    fn walk<'py>(this: &Bound<'py, Self>, e: &Bound<'py, Expr>) -> PyResult<Bound<'py, Expr>> {
        if unsafe { pyo3::ffi::Py_EnterRecursiveCall(c" while normalising".as_ptr()) } != 0 {
            return Err(PyErr::fetch(e.py()));
        }
        let walked = Self::walked(this, e);
        unsafe { pyo3::ffi::Py_LeaveRecursiveCall() };
        walked
    }

    fn node<'py>(
        this: &Bound<'py, Self>,
        head: &Bound<'py, Expr>,
        args: Vec<Bound<'py, Expr>>,
    ) -> PyResult<Bound<'py, Expr>> {
        Self::at(this, head, args, None)
    }
}
