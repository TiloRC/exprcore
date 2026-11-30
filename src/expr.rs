//! Expressions: the Expr class, construction, equality, hashing, repr, attributes, operators.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering as AtOrd};
use std::sync::RwLock;

use pyo3::exceptions::{PyAttributeError, PyTypeError};
use pyo3::prelude::*;
use pyo3::types::{PyString, PyTuple};
use pyo3::{BoundObject, IntoPyObjectExt};

use crate::kinds::{accept_literal, Kind, Operator, OPS};
use crate::util::{finish_hash, hash_str, mix, py_str_to_string, repr_of, type_name};

static CONSTANT_SERIAL: AtomicU64 = AtomicU64::new(1);

pub struct Param {
    pub kind: Py<Kind>,
    pub symbol_only: bool,
}

/// What a declared function (a constant of a function kind) records.
pub struct FuncInfo {
    pub params: Vec<Param>,
    pub params_tuple: Py<PyTuple>,
    pub names: Vec<String>,
    pub names_tuple: Py<PyTuple>,
    pub symbols: Vec<Py<Expr>>,
    pub domain: Option<Py<Expr>>,
    pub is_lambda: bool,
    pub props: RwLock<Option<Vec<(usize, Py<PyAny>)>>>,
    pub flat: AtomicBool,
    pub unordered: AtomicBool,
    pub plan: arc_swap::ArcSwapOption<crate::props::Plan>,
    pub props_obj: std::sync::OnceLock<Py<PyAny>>,
}

pub enum Node {
    Literal(Py<PyAny>),
    Symbol(Box<str>, Py<PyString>),
    Constant(Box<ConstInfo>),
    App(Py<Expr>, Box<[Py<Expr>]>),
}

pub struct ConstInfo {
    pub name: Box<str>,
    pub pyname: Py<PyString>,
    pub serial: u64,
    pub func: Option<FuncInfo>,
}

#[pyclass(frozen, module = "exprcore", name = "Expr")]
pub struct Expr {
    pub hash: u64,
    pub kind: Py<Kind>,
    pub ground: bool,
    pub depth: u32,
    /// No literal below needs Python to be ordered (only int and Fraction values, no sort key).
    pub plain: bool,
    /// A literal below has a value that cannot be hashed.
    pub unhashable: bool,
    pub node: Node,
}

const TAG_LIT: u64 = 0x1111;
const TAG_SYM: u64 = 0x2222;
const TAG_CONST: u64 = 0x3333;
const TAG_APP: u64 = 0x4444;

impl Expr {
    #[inline]
    pub fn is_atom(&self) -> bool {
        !matches!(self.node, Node::App(..))
    }
    #[inline]
    pub fn args(&self) -> &[Py<Expr>] {
        match &self.node {
            Node::App(_, a) => a,
            _ => &[],
        }
    }
    #[inline]
    pub fn head(&self) -> Option<&Py<Expr>> {
        match &self.node {
            Node::App(h, _) => Some(h),
            _ => None,
        }
    }
    #[inline]
    pub fn func(&self) -> Option<&FuncInfo> {
        match &self.node {
            Node::Constant(c) => c.func.as_ref(),
            _ => None,
        }
    }
    #[inline]
    pub fn is_symbol(&self) -> bool {
        matches!(self.node, Node::Symbol(..))
    }
    #[inline]
    pub fn is_literal(&self) -> bool {
        matches!(self.node, Node::Literal(..))
    }
    #[inline]
    pub fn is_constant(&self) -> bool {
        matches!(self.node, Node::Constant(..))
    }
    pub fn head_func(&self) -> Option<&FuncInfo> {
        self.head().and_then(|h| h.get().func())
    }
    pub fn is_lambda(&self) -> bool {
        self.head_func().map(|f| f.is_lambda).unwrap_or(false)
    }
}

#[inline]
pub fn same(a: &Expr, b: &Expr) -> bool {
    std::ptr::eq(a, b)
}

/// The name of a symbol as stored in Rust: the name itself when it is valid UTF-8 and does not
/// start with U+FFFD; otherwise U+FFFD followed by the name with every lone surrogate and U+FFFD
/// written as U+FFFD and four hex digits. Equal stored names are equal Python names, and only
/// names starting with U+FFFD need Python to be ordered.
pub fn symbol_name(name: &Bound<'_, PyString>) -> String {
    if let Ok(s) = name.to_str() {
        if !s.starts_with('\u{FFFD}') {
            return s.to_owned();
        }
    }
    let mut out = String::from('\u{FFFD}');
    let units: Vec<u32> = match name.call_method1("encode", ("utf-32-le", "surrogatepass")) {
        Ok(b) => b.extract::<Vec<u8>>().unwrap_or_default().chunks(4).map(|c| u32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect(),
        Err(_) => py_str_to_string(name).chars().map(|c| c as u32).collect(),
    };
    for u in units {
        match char::from_u32(u) {
            Some(c) if c != '\u{FFFD}' => out.push(c),
            _ => {
                out.push('\u{FFFD}');
                out.push_str(&format!("{:04x}", u));
            }
        }
    }
    out
}

pub fn new_symbol(py: Python<'_>, kind: Py<Kind>, name: &Bound<'_, PyString>) -> PyResult<Py<Expr>> {
    let s = symbol_name(name);
    // A name of a str subclass with its own __hash__ hashes as it says (probe p62).
    let own = if name.is_exact_instance_of::<PyString>() {
        None
    } else {
        let str_hash = py.get_type::<PyString>().getattr("__hash__")?;
        if name.get_type().getattr("__hash__")?.is(&str_hash) {
            None
        } else {
            Some(name.hash()? as u64)
        }
    };
    let hash = mix(mix(TAG_SYM, kind.get().serial), own.unwrap_or_else(|| hash_str(&s)));
    Py::new(
        py,
        Expr { hash, kind, ground: false, depth: 0, plain: true, unhashable: false, node: Node::Symbol(s.into_boxed_str(), name.clone().unbind()) },
    )
}

pub fn make_symbol(kind: &Bound<'_, Kind>, name: &Bound<'_, PyString>) -> PyResult<Py<Expr>> {
    new_symbol(kind.py(), kind.clone().unbind(), name)
}

/// A literal of the kind with an already accepted value.
pub fn make_literal_checked(kind: &Bound<'_, Kind>, value: &Bound<'_, PyAny>) -> PyResult<Py<Expr>> {
    let (h, unhashable) = match value.hash() {
        Ok(h) => (h as u64, false),
        // Any failure to hash the value makes the expression unhashable, as in the reference.
        Err(e) if e.is_instance_of::<pyo3::exceptions::PyException>(kind.py()) => (0, true),
        Err(e) => return Err(e),
    };
    let hash = mix(mix(TAG_LIT, kind.get().serial), h);
    let py = kind.py();
    let t = value.get_type();
    let plain = kind.get().literal_sort_key.is_none()
        && (t.is(&py.get_type::<pyo3::types::PyInt>()) || t.is(crate::globals::fraction_type(py)));
    Py::new(
        kind.py(),
        Expr { hash, kind: kind.clone().unbind(), ground: true, depth: 0, plain, unhashable, node: Node::Literal(value.clone().unbind()) },
    )
}

pub fn new_constant(
    py: Python<'_>,
    kind: Py<Kind>,
    name: &Bound<'_, PyString>,
    func: Option<FuncInfo>,
) -> PyResult<Py<Expr>> {
    let serial = CONSTANT_SERIAL.fetch_add(1, AtOrd::Relaxed);
    let hash = mix(TAG_CONST, serial);
    Py::new(
        py,
        Expr {
            hash,
            kind,
            ground: true,
            depth: 0,
            plain: true,
            unhashable: false,
            node: Node::Constant(Box::new(ConstInfo {
                name: py_str_to_string(name).into_boxed_str(),
                pyname: name.clone().unbind(),
                serial,
                func,
            })),
        },
    )
}

/// Build head(*args) without any check: the kinds are known to fit.
pub fn app_unchecked(py: Python<'_>, head: Py<Expr>, args: Vec<Py<Expr>>) -> PyResult<Py<Expr>> {
    let h = head.get();
    let kind = h.kind.get().output.as_ref().expect("function kind").clone_ref(py);
    let mut hash = mix(TAG_APP, h.hash);
    let mut ground = h.ground;
    let mut depth = h.depth;
    let mut plain = h.plain;
    let mut unhashable = h.unhashable;
    for a in &args {
        let a = a.get();
        unhashable |= a.unhashable;
        hash = mix(hash, a.hash);
        ground &= a.ground;
        plain &= a.plain;
        depth = depth.max(a.depth);
    }
    hash = mix(hash, args.len() as u64);
    Py::new(py, Expr { hash, kind, ground, depth: depth.saturating_add(1), plain, unhashable, node: Node::App(head, args.into_boxed_slice()) })
}

pub fn fits_kinds(head: &Expr, args: &[Py<Expr>]) -> bool {
    let k = head.kind.get();
    let inputs = match &k.inputs {
        Some(i) => i,
        None => return false,
    };
    let run = inputs.last().map(|k| k.get().is_run).unwrap_or(false);
    let fixed = if run { inputs.len() - 1 } else { inputs.len() };
    if (run && args.len() < fixed) || (!run && args.len() != fixed) {
        return false;
    }
    if head.func().map(|f| f.params.iter().any(|p| p.symbol_only)).unwrap_or(false) {
        return false;
    }
    for (i, a) in args.iter().enumerate() {
        let expected = if i < fixed { &inputs[i] } else { &inputs[fixed].get().params[0] };
        if !a.get().kind.is(expected) {
            return false;
        }
    }
    true
}

/// head(*args) for expressions: unchecked when the kinds fit and no parameter wants a symbol,
/// otherwise checked (and failing) as a call from Python would be.
pub fn app_kinds_checked(py: Python<'_>, head: Py<Expr>, args: Vec<Py<Expr>>) -> PyResult<Py<Expr>> {
    if fits_kinds(head.get(), &args) {
        return app_unchecked(py, head, args);
    }
    let n = args.len();
    apply_checked(head.bind(py), args.iter().map(|a| a.bind(py).clone().into_any()), n)
}

/// The argument of an application named by a parameter of its head, if one has that name.
fn param_attr(slf: &Bound<'_, Expr>, name: &Bound<'_, PyString>) -> PyResult<Option<Py<PyAny>>> {
    let py = slf.py();
    if let Node::App(h, args) = &slf.get().node {
        if let Some(f) = h.get().func() {
            if f.names.is_empty() {
                return Ok(None);
            }
            // Names are compared in their stored form, which keeps lone surrogates.
            let n = symbol_name(name);
            if let Some(i) = f.names.iter().position(|s| *s == n) {
                let p = &f.params[i];
                if p.kind.get().is_run {
                    let rest = PyTuple::new(py, args[i..].iter().map(|a| a.bind(py)))?;
                    return Ok(Some(rest.into_any().unbind()));
                }
                return Ok(Some(args[i].clone_ref(py).into_any()));
            }
        }
    }
    Ok(None)
}

pub fn not_callable_error(head: &Bound<'_, Expr>) -> PyResult<PyErr> {
    Ok(PyTypeError::new_err(format!(
        "{} is of kind {}, which is not a function kind, so it cannot be called",
        repr_of(head.as_any())?,
        head.get().kind.get().name
    )))
}

/// Build head(*args), checking counts and kinds and turning accepted values into literals.
pub fn apply_checked<'py, I>(head: &Bound<'py, Expr>, args: I, n: usize) -> PyResult<Py<Expr>>
where
    I: IntoIterator<Item = Bound<'py, PyAny>>,
{
    let py = head.py();
    let h = head.get();
    let hk = h.kind.get();
    let inputs = match &hk.inputs {
        Some(i) => i,
        None => return Err(not_callable_error(head)?),
    };
    let run = inputs.last().map(|k| k.get().is_run).unwrap_or(false);
    let fixed = if run { inputs.len() - 1 } else { inputs.len() };
    if run {
        if n < fixed {
            return Err(PyTypeError::new_err(format!(
                "{} takes at least {} arguments, got {}",
                repr_of(head.as_any())?,
                fixed,
                n
            )));
        }
    } else if n != fixed {
        return Err(PyTypeError::new_err(format!(
            "{} takes {} arguments, got {}",
            repr_of(head.as_any())?,
            fixed,
            n
        )));
    }
    let func = h.func();
    let run_kind = if run { Some(&inputs[fixed].get().params[0]) } else { None };
    let mut out: Vec<Py<Expr>> = Vec::with_capacity(n);
    for (i, arg) in args.into_iter().enumerate() {
        let expected = if i < fixed { &inputs[i] } else { run_kind.unwrap() };
        let e: Py<Expr> = match arg.cast::<Expr>() {
            Ok(e) => {
                if !e.get().kind.is(expected) {
                    return Err(PyTypeError::new_err(format!(
                        "{} expects {}, got {}: {}",
                        repr_of(head.as_any())?,
                        expected.get().name,
                        e.get().kind.get().name,
                        repr_of(e.as_any())?
                    )));
                }
                e.clone().unbind()
            }
            Err(_) => match accept_literal(expected.get(), &arg)? {
                Some(v) => make_literal_checked(expected.bind(py), &v)?,
                None => {
                    return Err(PyTypeError::new_err(format!(
                        "{} expects {}, got {}: {}",
                        repr_of(head.as_any())?,
                        expected.get().name,
                        type_name(&arg)?,
                        repr_of(&arg)?
                    )))
                }
            },
        };
        if let Some(f) = func {
            if i < f.params.len() && f.params[i].symbol_only && !e.get().is_symbol() {
                return Err(PyTypeError::new_err(format!(
                    "{} expects a {} symbol, got {}: {}",
                    repr_of(head.as_any())?,
                    expected.get().name,
                    e.get().kind.get().name,
                    repr_of(e.bind(py).as_any())?
                )));
            }
        }
        out.push(e);
    }
    app_unchecked(py, head.clone().unbind(), out)
}

/// Structural equality, without recursion.
pub fn expr_eq(py: Python<'_>, a: &Expr, b: &Expr) -> PyResult<bool> {
    let mut stack: Vec<(&Expr, &Expr)> = vec![(a, b)];
    while let Some((a, b)) = stack.pop() {
        if same(a, b) {
            continue;
        }
        if a.hash != b.hash && !a.unhashable && !b.unhashable {
            return Ok(false);
        }
        match (&a.node, &b.node) {
            (Node::Literal(va), Node::Literal(vb)) => {
                if !a.kind.is(&b.kind) {
                    return Ok(false);
                }
                let va = va.bind(py);
                let vb = vb.bind(py);
                if !va.get_type().is(&vb.get_type()) || !va.eq(vb)? {
                    return Ok(false);
                }
            }
            (Node::Symbol(na, pa), Node::Symbol(nb, pb)) => {
                if !a.kind.is(&b.kind) {
                    return Ok(false);
                }
                let (pa, pb) = (pa.bind(py), pb.bind(py));
                if pa.is_exact_instance_of::<PyString>() && pb.is_exact_instance_of::<PyString>() {
                    if na != nb {
                        return Ok(false);
                    }
                } else if !pa.as_any().eq(pb.as_any())? {
                    // A name of a str subclass compares as the subclass says (probe p62).
                    return Ok(false);
                }
            }
            (Node::Constant(ca), Node::Constant(cb)) => {
                if ca.serial != cb.serial {
                    return Ok(false);
                }
            }
            (Node::App(ha, aa), Node::App(hb, ab)) => {
                if aa.len() != ab.len() {
                    return Ok(false);
                }
                for (x, y) in aa.iter().zip(ab.iter()).rev() {
                    stack.push((x.get(), y.get()));
                }
                stack.push((ha.get(), hb.get()));
            }
            _ => return Ok(false),
        }
    }
    Ok(true)
}

fn write_atom(py: Python<'_>, e: &Expr, out: &mut String) -> PyResult<()> {
    match &e.node {
        Node::Literal(v) => {
            let v = v.bind(py);
            if e.kind.get().rational.load(AtOrd::Relaxed)
                && v.get_type().is(crate::globals::fraction_type(py))
            {
                let n = v.getattr(pyo3::intern!(py, "numerator"))?;
                let d = v.getattr(pyo3::intern!(py, "denominator"))?;
                out.push_str("Rational(");
                out.push_str(&repr_of(&n)?);
                out.push_str(", ");
                out.push_str(&repr_of(&d)?);
                out.push(')');
            } else {
                out.push_str(&repr_of(v)?);
            }
        }
        Node::Symbol(_, n) => out.push_str(n.bind(py).to_str()?),
        Node::Constant(c) => out.push_str(c.pyname.bind(py).to_str()?),
        Node::App(..) => unreachable!(),
    }
    Ok(())
}

enum ReprWork<'a> {
    E(&'a Expr),
    S(&'static str),
}

/// The repr, written without recursion.
pub fn write_repr(py: Python<'_>, e: &Expr, out: &mut String) -> PyResult<()> {
    let mut stack: Vec<ReprWork<'_>> = vec![ReprWork::E(e)];
    while let Some(w) = stack.pop() {
        match w {
            ReprWork::S(s) => out.push_str(s),
            ReprWork::E(e) => match &e.node {
                Node::App(h, args) => {
                    if !args.is_empty() {
                        stack.push(ReprWork::S(")"));
                        for (i, a) in args.iter().enumerate().rev() {
                            stack.push(ReprWork::E(a.get()));
                            if i > 0 {
                                stack.push(ReprWork::S(", "));
                            }
                        }
                        stack.push(ReprWork::S("("));
                    }
                    stack.push(ReprWork::E(h.get()));
                }
                _ => write_atom(py, e, out)?,
            },
        }
    }
    Ok(())
}

pub fn expr_repr(py: Python<'_>, e: &Expr) -> PyResult<String> {
    let mut s = String::new();
    write_repr(py, e, &mut s)?;
    Ok(s)
}

fn not_implemented(py: Python<'_>) -> Py<PyAny> {
    py.NotImplemented().into_any()
}

fn binop(
    slf: &Bound<'_, Expr>,
    other: &Bound<'_, PyAny>,
    op: usize,
    reflected: bool,
) -> PyResult<Py<PyAny>> {
    let py = slf.py();
    let kind = slf.get().kind.get();
    let oper = match kind.ops[op].get() {
        Some(o) => o,
        None => return Ok(not_implemented(py)),
    };
    if reflected {
        // The reference gives way unless the other operand is an expression of this kind or a
        // value this kind takes as a literal.
        let fits = match other.cast::<Expr>() {
            Ok(o) => o.get().kind.is(&slf.get().kind),
            Err(_) => accept_literal(kind, other)?.is_some(),
        };
        if !fits {
            return Ok(not_implemented(py));
        }
    }
    if reflected {
        // The other operand enters as a literal of the kind.
        let other_expr: Bound<'_, PyAny> = match other.cast::<Expr>() {
            Ok(o) => o.clone().into_any(),
            Err(_) => {
                let v = accept_literal(kind, other)?.unwrap();
                make_literal_checked(slf.get().kind.bind(py), &v)?.into_bound(py).into_any()
            }
        };
        return Ok(call_operator(py, kind, op, oper, vec![other_expr, slf.as_any().clone()])?.into_any());
    }
    Ok(call_operator(py, kind, op, oper, vec![slf.as_any().clone(), other.clone()])?.into_any())
}

pub fn call_operator(
    py: Python<'_>,
    kind: &Kind,
    op: usize,
    oper: &Operator,
    args: Vec<Bound<'_, PyAny>>,
) -> PyResult<Py<Expr>> {
    match oper {
        Operator::Head(h) => {
            let n = args.len();
            apply_checked(h.bind(py), args, n)
        }
        Operator::Callable(c) => {
            let r = c.bind(py).call1(PyTuple::new(py, args)?)?;
            match r.cast::<Expr>() {
                Ok(e) => Ok(e.clone().unbind()),
                Err(_) => Err(PyTypeError::new_err(format!(
                    "the {} operator for {} must return an expression, got {}: {}",
                    OPS[op],
                    kind.name,
                    type_name(&r)?,
                    repr_of(&r)?
                ))),
            }
        }
    }
}

fn pow_modulus_check(modulo: &Bound<'_, PyAny>) -> PyResult<()> {
    if !modulo.is_none() {
        return Err(PyTypeError::new_err("pow() with a modulus is not supported"));
    }
    Ok(())
}

#[pymethods]
impl Expr {
    #[getter]
    fn kind(&self, py: Python<'_>) -> Py<Kind> {
        self.kind.clone_ref(py)
    }
    #[getter(head)]
    fn py_head(&self, py: Python<'_>) -> Option<Py<Expr>> {
        self.head().map(|h| h.clone_ref(py))
    }
    #[getter(args)]
    fn py_args<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.args().iter().map(|a| a.bind(py)))
    }
    #[getter]
    fn name(&self, py: Python<'_>) -> Option<Py<PyString>> {
        match &self.node {
            Node::Symbol(_, n) => Some(n.clone_ref(py)),
            Node::Constant(c) => Some(c.pyname.clone_ref(py)),
            _ => None,
        }
    }
    #[getter]
    fn value(&self, py: Python<'_>) -> Option<Py<PyAny>> {
        match &self.node {
            Node::Literal(v) => Some(v.clone_ref(py)),
            _ => None,
        }
    }
    #[getter(is_symbol)]
    fn py_is_symbol(&self) -> bool {
        self.is_symbol()
    }
    #[getter(is_constant)]
    fn py_is_constant(&self) -> bool {
        self.is_constant()
    }
    #[getter(is_literal)]
    fn py_is_literal(&self) -> bool {
        self.is_literal()
    }
    #[getter(is_atom)]
    fn py_is_atom(&self) -> bool {
        self.is_atom()
    }
    #[getter]
    fn is_ground(&self) -> bool {
        self.ground
    }
    #[getter]
    fn params(&self, py: Python<'_>) -> Option<Py<PyTuple>> {
        self.func().map(|f| f.params_tuple.clone_ref(py))
    }
    #[getter]
    fn names(&self, py: Python<'_>) -> Py<PyAny> {
        match self.func() {
            Some(f) => f.names_tuple.clone_ref(py).into_any(),
            None => PyTuple::empty(py).into_any().unbind(),
        }
    }
    #[getter]
    fn properties(slf: &Bound<'_, Self>) -> PyResult<Py<PyAny>> {
        let e = slf.get();
        // A parameter named properties comes first, as an attribute the reference looks up last.
        if let Some(v) = param_attr(slf, &PyString::new(slf.py(), "properties"))? {
            return Ok(v);
        }
        if !e.kind.get().is_function() || !crate::props::PROPERTIES_ON.load(AtOrd::SeqCst) {
            return Err(PyAttributeError::new_err("'Expr' object has no attribute 'properties'"));
        }
        crate::props::properties_of(slf.py(), e)
    }
    fn __getattr__(slf: &Bound<'_, Self>, name: &Bound<'_, PyString>) -> PyResult<Py<PyAny>> {
        if let Some(v) = param_attr(slf, name)? {
            return Ok(v);
        }
        let msg = PyString::new(slf.py(), "'Expr' object has no attribute '{}'").call_method1("format", (name,))?;
        Err(PyAttributeError::new_err(msg.unbind()))
    }
    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        expr_repr(py, self)
    }
    fn __hash__(&self) -> PyResult<isize> {
        if self.unhashable {
            return Err(PyTypeError::new_err("unhashable literal in expression"));
        }
        Ok(finish_hash(self.hash))
    }
    fn __richcmp__(
        slf: &Bound<'_, Self>,
        other: &Bound<'_, PyAny>,
        op: pyo3::basic::CompareOp,
    ) -> PyResult<Py<PyAny>> {
        use pyo3::basic::CompareOp::*;
        let py = slf.py();
        match op {
            Eq | Ne => {
                // Anything else is left to the other operand (NotImplemented), as in the reference.
                let eq = match other.cast::<Expr>() {
                    Ok(o) => expr_eq(py, slf.get(), o.get())?,
                    Err(_) => return Ok(py.NotImplemented()),
                };
                let r = if matches!(op, Eq) { eq } else { !eq };
                Ok(r.into_py_any(py)?)
            }
            Lt => binop(slf, other, 5, false),
            Gt => binop(slf, other, 6, false),
            Le => binop(slf, other, 7, false),
            Ge => binop(slf, other, 8, false),
        }
    }
    fn __add__(slf: &Bound<'_, Self>, other: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        binop(slf, other, 0, false)
    }
    fn __radd__(slf: &Bound<'_, Self>, other: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        binop(slf, other, 0, true)
    }
    fn __sub__(slf: &Bound<'_, Self>, other: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        binop(slf, other, 1, false)
    }
    fn __rsub__(slf: &Bound<'_, Self>, other: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        binop(slf, other, 1, true)
    }
    fn __mul__(slf: &Bound<'_, Self>, other: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        binop(slf, other, 2, false)
    }
    fn __rmul__(slf: &Bound<'_, Self>, other: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        binop(slf, other, 2, true)
    }
    fn __truediv__(slf: &Bound<'_, Self>, other: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        binop(slf, other, 3, false)
    }
    fn __rtruediv__(slf: &Bound<'_, Self>, other: &Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
        binop(slf, other, 3, true)
    }
    fn __pow__(
        slf: &Bound<'_, Self>,
        other: &Bound<'_, PyAny>,
        modulo: &Bound<'_, PyAny>,
    ) -> PyResult<Py<PyAny>> {
        pow_modulus_check(modulo)?;
        binop(slf, other, 4, false)
    }
    fn __rpow__(
        slf: &Bound<'_, Self>,
        other: &Bound<'_, PyAny>,
        modulo: &Bound<'_, PyAny>,
    ) -> PyResult<Py<PyAny>> {
        pow_modulus_check(modulo)?;
        binop(slf, other, 4, true)
    }
    fn __neg__(slf: &Bound<'_, Self>) -> PyResult<Py<Expr>> {
        let py = slf.py();
        let kind = slf.get().kind.get();
        match kind.ops[9].get() {
            Some(o) => call_operator(py, kind, 9, o, vec![slf.as_any().clone()]),
            None => Err(PyTypeError::new_err(format!(
                "bad operand type for unary -: an expression of kind {}",
                kind.name
            ))),
        }
    }
    #[pyo3(signature = (*args))]
    fn __call__(slf: &Bound<'_, Self>, args: &Bound<'_, PyTuple>) -> PyResult<Py<Expr>> {
        apply_checked(slf, args.iter(), args.len())
    }
}

/// Convert a Python value to an expression of the kind (for steps' results and elements).
pub fn to_expr_of_kind(kind: &Bound<'_, Kind>, value: &Bound<'_, PyAny>) -> PyResult<Option<Py<Expr>>> {
    if let Ok(e) = value.cast::<Expr>() {
        return Ok(Some(e.clone().unbind()));
    }
    match accept_literal(kind.get(), value)? {
        Some(v) => Ok(Some(make_literal_checked(kind, &v)?)),
        None => Ok(None),
    }
}

pub fn bound_expr<'py>(py: Python<'py>, e: &Py<Expr>) -> Bound<'py, Expr> {
    e.bind(py).clone()
}

#[allow(dead_code)]
pub fn into_bound_any<'py, T: BoundObject<'py, PyAny>>(t: T) -> Bound<'py, PyAny> {
    t.into_any().into_bound()
}

thread_local! {
    static DROP_DEPTH: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
    static PENDING: std::cell::RefCell<Vec<Box<[Py<Expr>]>>> = const { std::cell::RefCell::new(Vec::new()) };
}

impl Drop for Expr {
    /// Free deep expressions without deep recursion: nested drops hand their arguments to the
    /// outermost one, which frees them in a loop.
    fn drop(&mut self) {
        let args = match &mut self.node {
            Node::App(_, a) if !a.is_empty() => std::mem::take(a),
            _ => return,
        };
        let depth = DROP_DEPTH.with(|d| d.get());
        if depth > 0 {
            PENDING.with(|p| p.borrow_mut().push(args));
            return;
        }
        DROP_DEPTH.with(|d| d.set(1));
        drop(args);
        loop {
            let next = PENDING.with(|p| p.borrow_mut().pop());
            match next {
                Some(a) => drop(a),
                None => break,
            }
        }
        DROP_DEPTH.with(|d| d.set(0));
    }
}
