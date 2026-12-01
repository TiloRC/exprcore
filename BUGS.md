# Bugs found in the Rust rewrites and in main

A ledger of the bugs found on 30 November and 1 December 2026: Part 1 holds every behavioural difference found between main's `normalise` (and the library around it) and the four Rust rewrites of that night, faithful, redesign, blind and blind-solo, reduced to one minimal example per cause; Part 2 holds the bugs and doubtful behaviours found in main itself.

Main's tree at bfacdfd is identical to the reference the rewrites were measured against (branch `target`, 6c99e54). Each snippet is a whole file; the table under it shows what it printed, or the last line of the error, under main and each rewrite's final commit, and under the commit where the bug was first found. Every table was produced by running the snippet (CPython 3.14.7, aarch64).

Classes: (a) a rewrite bug, main's behaviour is the intended one; (b) a quirk of main, an accident of its implementation; (c) a difference the rulings allow (results and exception types must match; how often or in what order `ask` is called does not count, nor an `ask` that answers one condition inconsistently, nor a rewrite succeeding where main raises RecursionError, nor wording); (d) not reproducible.

Each test in `exprcore/tests/test_regressions_from_the_rust_rewrites.py` carries one area marker, `@pytest.mark.area(...)`, with one of: ordering, copies, folding, guard, literals, raising, deep, options, declarations, state, rules (the subsections below, in that order).

A held-out set of 41 further tests of class (a) exists and is kept privately; it is not described here.

## Part 1. The Rust rewrites

### Ordering and sorting

#### ORD-1: Sorting arguments whose literals are not ordered by < panics instead of raising ValueError

- Class: (a) rewrite bug. The reference raises a ValueError that names the two literals; a Rust panic (`pyo3_runtime.PanicException`, a BaseException) escapes `except Exception`. Rust's sort detects the inconsistent comparator only with 20 or more elements, so the input needs 21 arguments; removing any one of them makes the panic go away.
- Rewrites: redesign, blind-solo.
- First found: redesign-final-8 on redesign 1366199 (present at e7e61b8); blind-solo shares it (not in its review; found here).
- Fix: not claimed; open on both finals.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_literals_that_are_not_ordered_raise_value_error_when_a_commutative_function_sorts_many_arguments.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
K = declare_kind("K", literals=(int, float))
k = K("k")
U = declare_function("U", Many(K), returns=K, domain=true)
declare_properties(U, is_commutative=True)
print(normalise(U(k, K(1), k, k, K(1.0), k, k, K(0), *[k] * 13)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119 | raises ValueError: K: its literals 1.0 and 1 are not ordered by <, so declare literal_sort_key |
| redesign 1366199, blind-solo 9ce0247, redesign e7e61b8 (reviewed), blind-solo c307ab7 (reviewed) | raises pyo3_runtime.PanicException: user-provided comparison function does not correctly implement a total order |

#### ORD-2: main moves and merges copies across an undefined copy in a function that does not commute

- Class: (b) reference quirk. `_combined` in `_combining.py` collects every copy of one base in a run, returns `[written, *left_alone]`, and so puts the combined copy before the copies it could not combine (`Pow(x, -1)` is left alone because `x` may be 0). For a function that does not commute this reorders arguments, and it also merges copies that an undefined copy separates: `x·x⁻¹·x` becomes `x²·x⁻¹`. In the reserved-check input, `Cat(Pow(0, -1), 0, 0, y)` becomes `Cat(0, Pow(0, -1), y)` for the same reason.
- Promise: In a function that does not commute, copies are combined only with neighbouring copies of the same base, and the result keeps the order of what it replaces: `Cat(Pow(x, -1), x, x)` gives `Cat(Pow(x, -1), Pow(x, 2))` and `Cat(x, Pow(x, -1), x)` stays.
- Rewrites: main; blind-solo gives the order-keeping answer (counted as a blind-solo bug by the comparison and by its reviewer, entries blind-solo-6c, 6d and the reserved-check case).
- First found: blind-solo-6c/6d on c307ab7; the reserved exhaustive check (COMPARISON.md) on 9ce0247.
- Fix: nothing to fix in blind-solo; main is the one that is wrong.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_combined_copies_keep_their_place_beside_an_undefined_copy_in_a_function_that_does_not_commute (strict xfail) and exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_copies_separated_by_an_undefined_copy_stay_apart_in_a_function_that_does_not_commute (strict xfail); issue #128.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind, Pow
x, c, t = NumberKind("x"), NumberKind("c"), NumberKind("t")
Cat = declare_function("Cat", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(Cat, is_associative=True, repetition=Lambda((c, t), Pow(t, c)))
print(normalise(Cat(Pow(x, -1), x, x)))
print(normalise(Cat(x, Pow(x, -1), x)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | Cat(Pow(x, 2), Pow(x, -1)) / Cat(Pow(x, 2), Pow(x, -1)) |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | Cat(Pow(x, -1), Pow(x, 2)) / Cat(x, Pow(x, -1), x) |

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind, Pow
y, count, t = NumberKind("y"), NumberKind("count"), NumberKind("t")
Join = declare_function("Join", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(Join, is_associative=True, is_commutative=True, absorbing_element=0, repetition=Lambda((count, t), t))
Cat = declare_function("Cat", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(Cat, is_associative=True, identity_element=1, repetition=Lambda((count, t), Pow(t, count)))
print(normalise(Join(Cat(Cat(Pow(0, -1), 0), 0, y), y)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | Join(y, Cat(0, Pow(0, -1), y)) |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | Join(y, Cat(Pow(0, -1), 0, y)) |

#### ORD-3: With more than 20 arguments and two failing comparisons, another exception wins

- Class: (b) reference quirk. Which comparison fails first depends on the order in which timsort compares pairs. Matching it would mean porting timsort. A sort that raises raises; which of two errors it raises is not worth promising.
- Promise: none beyond: a comparison that raises makes normalise raise one of the errors raised.
- Rewrites: redesign, blind-solo.
- First found: redesign-final-10 on redesign 1366199.
- Fix: not claimed.
- Test: no test: not worth promising.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
def key(v):
    if v == 7:
        raise LookupError("key7")
    if v == 9:
        raise TypeError("key9")
    return v
K = declare_kind("K", literals=int, literal_sort_key=key)
V = declare_function("V", Many(K), returns=K, domain=true)
declare_properties(V, is_commutative=True)
values = [1, 1, "p", 1, 1, 1, "p", 1, 7, 1, 1, 9, 1, 1, 1, 1, "p", 1, 1, 1, 9]
print(normalise(V(*[K(v) for v in values])))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119 | raises LookupError: key7 |
| redesign 1366199, blind-solo 9ce0247, redesign e7e61b8 (reviewed), blind-solo c307ab7 (reviewed) | raises TypeError: key9 |

#### ORD-4: Literals whose < is not transitive are sorted into a different order

- Class: (b) reference quirk. With a cyclic `<` (rock-paper-scissors) no order is right; the result is whatever the sort algorithm makes of it. Main raises only when two literals are unordered both ways.
- Promise: none.
- Rewrites: blind (found here).
- First found: a probe written for this catalogue, on blind d3fc119.
- Fix: not claimed.
- Test: no test: not worth promising.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
class R(int):
    def __lt__(self, other):
        return (int(other) - int(self)) % 3 == 1
K = declare_kind("K", literals=R)
U = declare_function("U", Many(K), returns=K, domain=true)
declare_properties(U, is_commutative=True)
print(normalise(U(*[K(R(i % 3)) for i in range(20)])))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind-solo 9ce0247 | U(0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1) |
| blind d3fc119 | U(0, 1, 1, 2, 2, 0, 0, 1, 1, 2, 2, 0, 0, 1, 1, 2, 2, 0, 0, 1) |

#### ORD-5: The evaluator of a commutative function sees its arguments in written order, once

- Class: (b) reference quirk. Main calls the evaluator before sorting, once. An evaluator of a commutative function should not depend on the order or the number of calls; an evaluator that returns an unsorted application of its own function (blind-solo-11) is outside what normalise can promise.
- Promise: none.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-11 and 11b on c307ab7.
- Fix: claimed fixed in 0d1a624; confirmed.
- Test: no test: not worth promising.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
H = declare_kind("H", literals=int)
seen = []
F = declare_function("F", Many(H), returns=H, domain=true, evaluate=lambda *xs: seen.append(xs))
declare_properties(F, is_commutative=True)
print(normalise(F(H(2), H(1))), seen)
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | F(1, 2) [(2, 1)] |
| blind-solo c307ab7 (reviewed) | F(1, 2) [(1, 2), (1, 2)] |

### Copies and counts

#### CPY-1: Copies of a base are not combined when another base has the same hash

- Class: (a) rewrite bug. The reference groups copies by equality after sorting. The rewrite looks for repeated bases by sorting on the hash and comparing neighbours only; `hash(-1) == hash(-2)` in Python, so `sin(-1)` and `sin(-2)` collide and the two `sin(-1)` are never compared. The result is not normal: normalising it again changes it.
- Rewrites: redesign.
- First found: redesign-final-4 on 1366199 (present at e7e61b8).
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_copies_of_a_base_are_combined_when_another_base_has_the_same_hash.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Mul, Pow, sin
print(normalise(Mul(Mul(Pow(sin(-1), -1), sin(-2), sin(-1)), sin(-1))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, blind-solo 9ce0247 | Mul(Pow(sin(-1), -1), Pow(sin(-1), 2), sin(-2)) |
| redesign 1366199, redesign e7e61b8 (reviewed) | Mul(Pow(sin(-1), -1), sin(-2), sin(-1), sin(-1)) |

#### CPY-2: Copies are combined although the template is not defined at their total count

- Class: (a) rewrite bug. `R(0, x)` has no value (domain `Ne(c, 0)`), so the reference leaves the copies alone; the rewrite dropped them.
- Rewrites: blind (fixed).
- First found: blind-10 on 0369561.
- Fix: claimed fixed in 8e9f8ba; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_copies_whose_total_count_is_outside_the_domain_of_the_template_stay.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import Ne, NumberKind
x, c, t = NumberKind("x"), NumberKind("c"), NumberKind("t")
R = declare_function("R", c, t, returns=NumberKind, domain=Ne(c, 0))
G = declare_function("G", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(G, is_associative=True, is_commutative=True, repetition=Lambda((c, t), R(c, t)))
print(normalise(G(x, R(-1, x))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | G(x, R(-1, x)) |
| blind 0369561 (reviewed) | G |

#### CPY-3: Copies in a function that does not commute are added pairwise instead of all at once

- Class: (a) rewrite bug. The reference adds every count in a run of one base and writes the total once; adding pairwise stops at an intermediate zero or an undefined intermediate count.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-6 and 6b on c307ab7.
- Fix: claimed fixed in 7adb9ba; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_three_copies_whose_counts_add_to_zero_leave_nothing_in_a_function_that_does_not_commute.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many, declare_kind
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind
Thing = declare_kind("Thing", literals=int)
u, base, c = Thing("u"), Thing("base"), NumberKind("c")
Scale = declare_function("Scale", NumberKind, Thing, returns=Thing, domain=true)
F = declare_function("F", Many(Thing), returns=Thing, domain=true)
declare_properties(F, is_associative=True, repetition=Lambda((c, base), Scale(c, base)))
print(repr(normalise(F(Scale(0, u), Scale(0, u), Scale(0, u)))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | F |
| blind-solo c307ab7 (reviewed) | Scale(0, u) |

#### CPY-4: A template that writes copies with a function of any number of arguments raises IndexError

- Class: (a) rewrite bug. The reference reads the count from the last argument of `Q(Q(x), 2)` and gives `Q(Q(x), 2)`; the rewrite indexes past the end.
- Rewrites: blind-solo.
- First found: blind-solo-23 on c307ab7.
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_template_that_writes_copies_with_a_function_of_any_number_of_arguments_wraps_an_argument_with_that_head.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind
x, c, t = NumberKind("x"), NumberKind("c"), NumberKind("t")
Q = declare_function("Q", Many(NumberKind), returns=NumberKind, domain=true)
M = declare_function("M", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(M, is_associative=True, repetition=Lambda((c, t), Q(t, c)))
print(normalise(M(Q(x), Q(x))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | Q(Q(x), 2) |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | raises IndexError: list index out of range |

#### CPY-5: A sum built from a sum that was already clean skips comparing literals of different types

- Class: (a) rewrite bug. `0` and `False` are equal but neither is `<` the other, so the reference raises its "not ordered" ValueError when it sorts the flattened sum. The rewrite inserts the new term into the clean inner sum by binary search and drops the identity without the full comparison.
- Rewrites: redesign.
- First found: redesign-final-9 on 1366199 (present at e7e61b8).
- Fix: not claimed (the redesign-1 fix covers user literal types, not int/bool/float mixes); open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_sum_built_from_a_clean_sum_compares_literals_of_different_types_that_are_equal.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many, declare_kind
from exprcore.normalising import declare_properties, normalise
K = declare_kind("K", literals=(int, bool))
k, count = K("k"), K("count")
F = declare_function("F", Many(K), returns=K, domain=true)
declare_properties(F, is_associative=True, is_commutative=True, identity_element=K(0), repetition=Lambda((count, k), k))
print(normalise(F(F(k, K(False)), K(0))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, blind-solo 9ce0247 | raises ValueError: K: its literals 0 and False are not ordered by <, so declare literal_sort_key |
| redesign 1366199, redesign e7e61b8 (reviewed) | F(False, k) |

#### CPY-6: main: an identity made by combining copies is removed, but the neighbours it separated are not combined

- Class: (b) reference quirk. In a function that does not commute, `-1, -1` combine into `Pow(-1, 2)`, which evaluates to the identity 1; `_without_identity` removes it after the copies loop has finished, so `x, x` become neighbours too late. Normalising twice changes the result.
- Promise: normalising twice changes nothing: `Cat(x, -1, -1, x)` gives `Pow(x, 2)` in one call.
- Rewrites: main (reported in PR #124's description as not done); blind-solo gives the settled answer.
- First found: this catalogue, from the note in #124.
- Fix: open on main.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_identity_made_by_combining_copies_lets_its_neighbours_combine_in_a_function_that_does_not_commute (strict xfail); issue #129.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind, Pow
x, c, t = NumberKind("x"), NumberKind("c"), NumberKind("t")
Cat = declare_function("Cat", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(Cat, is_associative=True, identity_element=1, repetition=Lambda((c, t), Pow(t, c)))
once = normalise(Cat(x, -1, -1, x))
print(once, normalise(once))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | Cat(x, x) Pow(x, 2) |
| blind-solo 9ce0247 | Pow(x, 2) Pow(x, 2) |

#### CPY-7: main: copies that combine into a copy of another argument are not combined with it

- Class: (b) reference quirk. `Add(L, L, 2L)` with `L = 2**13999`: the literals are too large to fold, the two copies of `L` combine into `2**14000`, which equals the third argument, and the result `Add(2**14000, 2**14000)` is not normal: a second normalise gives `Mul(2, 2**14000)`. The same with a user function whose copies of 1 become a 2 beside a 2 (second snippet).
- Promise: normalising twice changes nothing.
- Rewrites: main; blind 0369561 gave the settled answer and was counted as wrong (blind-16, blind-17).
- First found: blind-16 and blind-17 on 0369561.
- Fix: blind changed to main's behaviour in f0da297.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_sum_whose_copies_combine_into_a_copy_of_another_term_is_normal_after_one_normalise (strict xfail); issue #130.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind
large = NumberKind(2**13_999)
once = normalise(Add(large, large, NumberKind(2**14_000)))
again = normalise(once)
print(once.head, again.head, once == again)
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Add Mul False |
| blind 0369561 (reviewed) | Mul Mul True |

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import Mul, NumberKind
c, t = NumberKind("c"), NumberKind("t")
NM = declare_function("NM", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(NM, is_associative=True, is_commutative=True, repetition=Lambda((c, t), Mul(c, t)))
once = normalise(NM(1, 1, 2))
print(once, normalise(once))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | NM(2, 2) 4 |
| blind 0369561 (reviewed) | 4 4 |

#### CPY-8: main: copies whose counts add to zero under a two-argument function without identity raise TypeError

- Class: (b) reference quirk. `B(x, Mul(-1, x))` with a counting template: nothing is left, `B` has no identity, and `B()` is not a valid call for a two-parameter function.
- Promise: as PR #127: the application stays as written.
- Rewrites: main; blind-solo gives `B()`, which is also wrong.
- First found: blind-solo-30 on c307ab7.
- Fix: open on main; PR #127 (open) makes it stay as written.
- Test: covered by PR #127: test_copies_whose_counts_add_to_zero_stay_under_a_function_with_two_arguments_and_no_identity; no duplicate here.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import Mul, NumberKind
x, a, b, c, t = (NumberKind(n) for n in "xabct")
B = declare_function("B", a, b, returns=NumberKind, domain=true)
declare_properties(B, repetition=Lambda((c, t), Mul(c, t)))
print(repr(normalise(B(x, Mul(-1, x)))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | raises TypeError: B takes 2 arguments, got 0 |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | B |

#### CPY-9: combine_arguments given an argument that has its own head leaves it nested

- Class: (b) reference quirk. The docstring of `combine_arguments` requires that no argument of an associative head has that head; the input breaks the precondition, so any answer is acceptable.
- Promise: none.
- Rewrites: blind-solo.
- First found: blind-solo-26 on c307ab7.
- Fix: not claimed.
- Test: no test: outside the documented precondition.

```python
from exprcore.normalising import combine_arguments
from exprcore_numbers import Add, NumberKind
x, y = NumberKind("x"), NumberKind("y")
print(combine_arguments(Add, [Add(x, y), x], lambda condition: False, None))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | Add(x, Add(x, y)) |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | Add(y, Mul(2, x)) |

#### CPY-10: An absorbing element among many other arguments takes quadratic time

- Class: (a) rewrite bug. Same results, quadratic time (a linear `contains` scan where the reference uses `dict.fromkeys`).
- Rewrites: redesign (fixed).
- First found: redesign-4 on e7e61b8.
- Fix: claimed fixed in 5c6d20b; a rough rerun of the reviewer's script at 16,000 arguments gives main 0.1 s, e7e61b8 1.6 s, 1366199 0.01 s: the fix holds.
- Test: no test: timing (flaky in CI).

### Literal folding and evaluation

#### FLD-1: An evaluator that returns a non-literal for a run of literals replaces the run

- Class: (a) rewrite bug. The reference folds a run of literals only when the evaluator returns a literal (`_literals_folded`).
- Rewrites: blind (fixed), blind-solo (fixed).
- First found: blind-9 on 0369561; blind-solo-10b on c307ab7.
- Fix: blind claimed fixed in 8e9f8ba, blind-solo in 0d1a624; both confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_evaluator_that_returns_an_expression_that_is_not_a_literal_leaves_a_run_of_literals_alone.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind
a, b = NumberKind("a"), NumberKind("b")
T = declare_function("T", Many(NumberKind), returns=NumberKind, domain=true, evaluate=lambda *args: a)
declare_properties(T, is_associative=True)
print(normalise(T(b, 1, 2)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | T(b, 1, 2) |
| blind 0369561 (reviewed), blind-solo c307ab7 (reviewed) | T(b, a) |

#### FLD-2: An associative function left with one argument is evaluated

- Class: (a) rewrite bug. The reference returns the one argument left without calling the evaluator; the rewrite calls it and gets `cos(2)`.
- Rewrites: blind-solo.
- First found: blind-solo-13 on c307ab7.
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_associative_function_left_with_one_argument_is_that_argument_and_is_not_evaluated.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind, cos
c, t = NumberKind("c"), NumberKind("t")
S = declare_function("S", Many(NumberKind), returns=NumberKind, domain=true,
                     evaluate=lambda *args: cos(args[0]) if len(args) == 1 else None)
declare_properties(S, is_associative=True, is_commutative=True, repetition=Lambda((c, t), t))
print(normalise(S(2, 2)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | 2 |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | cos(2) |

#### FLD-3: A literal beside copies written by a template is combined with them once literals fold

- Class: (a) rewrite bug. When literals fold, the reference combines copies only among the non-literal arguments (`_copies_combined_beside_literals`), so `2` stays beside `R(2, 3)`.
- Rewrites: blind-solo.
- First found: blind-solo-14 on c307ab7.
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_literal_beside_copies_written_by_a_template_is_not_combined_with_them_once_literals_fold.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind
a, b, c, t = (NumberKind(n) for n in "abct")
R = declare_function("R", a, b, returns=NumberKind, domain=true)
T = declare_function("T", Many(NumberKind), returns=NumberKind, domain=true,
                     evaluate=lambda *args: NumberKind(sum(arg.value for arg in args)))
declare_properties(T, is_associative=True, repetition=Lambda((c, t), R(t, c)))
print(normalise(T(2, R(2, 3))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | T(2, R(2, 3)) |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | R(2, 4) |

#### FLD-4: An evaluator called for 0.0 is not called again for -0.0

- Class: (a) rewrite bug. The rewrite caches evaluator results by literal hash and equality; `0.0 == -0.0` with equal hashes, so the second call gets the first result. The evaluator is deterministic, so this is not the stateful-evaluator case.
- Rewrites: redesign.
- First found: redesign-final-3 on 1366199 (introduced with the evaluate cache after 5c6d20b).
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_evaluator_is_called_for_minus_zero_after_it_was_called_for_zero.

```python
import math
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import normalise
K = declare_kind("K", literals=float)
Sign = declare_function("Sign", K, returns=K, domain=true, evaluate=lambda v: K(math.copysign(1.0, v.value)))
H = declare_function("H", Many(K), returns=K, domain=true)
print(normalise(H(Sign(K(0.0)), Sign(K(-0.0)))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, blind-solo 9ce0247, redesign e7e61b8 (reviewed) | H(1.0, -1.0) |
| redesign 1366199 | H(1.0, 1.0) |

#### FLD-5: An evaluator with state sees fewer calls

- Class: (b) reference quirk. By analogy with the ask rulings: the number of times user code is called is not part of the contract, and an evaluator should be a function of its arguments.
- Promise: none.
- Rewrites: redesign.
- First found: redesign-final N2 (needs a ruling), on 1366199.
- Fix: not claimed.
- Test: no test: not worth promising.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many
from exprcore.normalising import normalise
from exprcore_numbers import NumberKind
calls = []
F = declare_function("F", NumberKind, returns=NumberKind, domain=true, evaluate=lambda v: calls.append(v) or NumberKind(len(calls)))
H = declare_function("H", Many(NumberKind), returns=NumberKind, domain=true)
print(normalise(H(F(1), F(1))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, blind-solo 9ce0247 | H(1, 2) |
| redesign 1366199 | H(1, 1) |

### The has-a-value guard and domains

#### GRD-1: main: StopIteration raised by ask becomes RuntimeError on one path and stays StopIteration on another

- Class: (b) reference quirk. `_has_a_value` calls ask inside a generator expression (`all(... for arg in e.args)`), so PEP 479 turns StopIteration into RuntimeError; `_defined_at` calls ask directly, so on main `normalise(Mul(x, Pow(x, -1)), stops)` raises StopIteration itself. The same exception from the same callable surfaces as two types depending on which check asked.
- Promise: an exception raised by ask propagates unchanged on every path.
- Rewrites: main; blind keeps StopIteration (attack 06, blind-solo-1 and redesign-2 were counted against it).
- First found: redesign-2 on e7e61b8, blind-solo-1 on c307ab7, attack 06 on blind d3fc119.
- Fix: redesign (5c6d20b) and blind-solo (0d1a624) changed to main's behaviour; blind did not.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_stop_iteration_raised_by_ask_in_the_check_that_an_argument_has_a_value_propagates (strict xfail); issue #131.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind, log
def stops(condition):
    raise StopIteration
print(normalise(Mul(0, log(NumberKind("x"))), stops))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind-solo 9ce0247 | raises RuntimeError: generator raised StopIteration |
| blind d3fc119, redesign e7e61b8 (reviewed), blind-solo c307ab7 (reviewed) | raises StopIteration |

#### GRD-2: An identity element that may have no value is removed

- Class: (a) rewrite bug. The reference removes the identity only when it has a value (`_without_identity`); `log(x)` may not.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-12 on c307ab7.
- Fix: claimed fixed in 6a6e203; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_identity_element_that_may_have_no_value_stays.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind, log
x, y = NumberKind("x"), NumberKind("y")
F = declare_function("F", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(F, is_associative=True, is_commutative=True, identity_element=log(x))
print(normalise(F(y, log(x))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | F(y, log(x)) |
| blind-solo c307ab7 (reviewed) | y |

#### GRD-3: A falsy ask that is not callable (0, False) is taken as no ask

- Class: (b) reference quirk. Main writes `ask = ask or (lambda condition: False)`, so any falsy object works by accident. The documented values are None or a callable.
- Promise: none: ask is None or a callable.
- Rewrites: blind (still), blind-solo (fixed).
- First found: blind-solo-4 and 4b on c307ab7.
- Fix: blind-solo claimed fixed in 0d1a624, confirmed; blind d3fc119 still raises TypeError for `rewrite(..., ask=False)`.
- Test: no test: not worth promising.

```python
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import Mul, Ne, NumberKind, Pow
x, a = NumberKind("x"), NumberKind("a")
print(rewrite(Mul(x, Pow(x, -1)), [rule(Mul(a, Pow(a, -1)), 1, when=Ne(a, 0))], ask=False))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind-solo 9ce0247 | Mul(x, Pow(x, -1)) |
| blind d3fc119, blind-solo c307ab7 (reviewed) | raises TypeError: 'bool' object is not callable |

#### GRD-4: ask is called fewer times, or an inconsistent ask gives another result

- Class: (c) allowed difference. Ruled allowed: the number and order of ask calls are not part of the contract, and an ask that answers one condition inconsistently within a call is outside it. With the ask in the snippet (True, then False, then True) blind d3fc119 even gives `Pow(z, 0)`; with a consistent ask every build agrees.
- Rewrites: redesign (memoises ask within a call), blind.
- First found: blind-8, 8c on 0369561; the asks-only counts in COMPARISON.md.
- Fix: n/a.
- Test: no test: allowed by the rulings.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind, Pow
z = NumberKind("z")
answers = iter([True, False, True])
asked = []
def ask(condition):
    asked.append(condition)
    return next(answers, None)
print(normalise(Mul(z, Pow(z, -1)), ask), asked)
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind-solo 9ce0247 | Mul(z, Pow(z, -1)) [Ne(z, 0), Ne(z, 0)] |
| redesign 1366199, blind 0369561 (reviewed) | 1 [Ne(z, 0)] |
| blind d3fc119 | Pow(z, 0) [Ne(z, 0), Ne(z, 0), Ne(z, 0)] |

#### GRD-5: An ask that answers Pos(0.0) and Pos(-0.0) differently

- Class: (c) allowed difference. `Pos(0.0) == Pos(-0.0)` as expressions, so an ask that tells them apart answers the same condition inconsistently: outside the contract.
- Rewrites: redesign.
- First found: redesign-final N1 on 1366199.
- Fix: n/a.
- Test: no test: allowed by the rulings.

```python
from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
K = declare_kind("K", literals=float)
k = K("k")
Pos = declare_function("Pos", k, returns=BoolKind, domain=true)
F = declare_function("F", k, returns=K, domain=Pos(k))
H = declare_function("H", Many(K), returns=K, domain=true)
declare_properties(H, is_associative=True, is_commutative=True, absorbing_element=K(0.5))
T = declare_function("T", Many(K), returns=K, domain=true)
ask = lambda condition: repr(condition) == "Pos(0.0)"
print(normalise(T(H(K(0.5), F(K(0.0))), H(K(0.5), F(K(-0.0)))), ask))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, blind-solo 9ce0247 | T(0.5, H(0.5, F(-0.0))) |
| redesign 1366199 | T(0.5, 0.5) |

#### GRD-6: The condition caches call a literal's __eq__, which the reference never does

- Class: (b) reference quirk. Whether a path compares two literals is an implementation detail; a literal whose `==` always raises cannot be used in any sum or set anyway. Unlike RAI-1, no comparison that the result depends on is skipped.
- Promise: none.
- Rewrites: redesign.
- First found: redesign-final-5 on 1366199.
- Fix: not claimed.
- Test: no test: not worth promising.

```python
from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
class V(int):
    def __eq__(self, other):
        raise ValueError("eq called")
    __hash__ = int.__hash__
K = declare_kind("K", literals=(int, V))
k = K("k")
Pos = declare_function("Pos", k, returns=BoolKind, domain=true)
F = declare_function("F", k, returns=K, domain=Pos(k))
H = declare_function("H", Many(K), returns=K, domain=true)
declare_properties(H, is_associative=True, is_commutative=True, absorbing_element=K(0))
T = declare_function("T", Many(K), returns=K, domain=true)
print(normalise(T(H(K(0), F(K(V(3)))), H(K(0), F(K(V(3))))), lambda condition: True))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, blind-solo 9ce0247 | T(0, 0) |
| redesign 1366199 | raises ValueError: eq called |

### Literals of unusual types

#### LIT-1: An expression compared with an object that equals everything is not equal to it

- Class: (a) rewrite bug. `Expr.__eq__` returns NotImplemented for a non-expression, so Python asks the other object (`unittest.mock.ANY`).
- Rewrites: blind (fixed).
- First found: blind-1 on 0369561 (also C2-1 of the clean-room review, PR #115).
- Fix: claimed fixed in 86d09a9; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_object_that_equals_everything_equals_an_expression.

```python
import unittest.mock
from exprcore_numbers import NumberKind
print(NumberKind("x") == unittest.mock.ANY)
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | True |
| blind 0369561 (reviewed) | False |

#### LIT-2: A symbol name that is a subclass of str is refused

- Class: (a) rewrite bug. The reference takes any str as a name.
- Rewrites: blind (fixed).
- First found: blind-2 on 0369561.
- Fix: claimed fixed in 86d09a9; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_symbol_name_may_be_a_subclass_of_str.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind
class Name(str):
    pass
print(normalise(Add(NumberKind(Name("a")), NumberKind("b"))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Add(a, b) |
| blind 0369561 (reviewed) | raises TypeError: NumberKind takes a name (a str) or a literal of type int or Fraction, got Name: 'a' |

#### LIT-3: A literal whose __hash__ raises makes hash raise that error instead of TypeError

- Class: (a) rewrite bug. The reference turns a failing literal hash into `TypeError: unhashable literal in expression`, as for any unhashable value.
- Rewrites: blind (fixed), blind-solo (fixed).
- First found: blind-5 on 0369561, blind-solo-3 on c307ab7.
- Fix: blind 86d09a9, blind-solo 0d1a624; both confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_literal_whose_hash_raises_makes_the_hash_of_its_expression_raise_type_error.

```python
from exprcore.core import declare_kind
class Unhashable(int):
    def __hash__(self):
        raise ValueError("no hash")
K = declare_kind("K", literals=Unhashable)
print(hash(K(Unhashable(1))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: unhashable literal in expression |
| blind 0369561 (reviewed), blind-solo c307ab7 (reviewed) | raises ValueError: no hash |

#### LIT-4: Normalising an associative function of list literals raises TypeError

- Class: (a) rewrite bug. The reference never hashes the arguments on this path and gives `Join([1], k)`; blind's final commit puts them in a set (`cannot use 'tuple' as a set element`).
- Rewrites: blind (open), blind-solo (fixed).
- First found: attack 17 on blind d3fc119 (COMPARISON.md), here with #113's rust-port-1 input; blind 0369561 and blind-solo c307ab7 raised too (found here).
- Fix: blind not claimed, open; blind-solo 9ce0247 matches.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_associative_function_of_lists_normalises_without_hashing_them.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
K = declare_kind("K", literals=list)
Join = declare_function("Join", Many(K), returns=K, domain=true)
declare_properties(Join, is_associative=True)
print(normalise(Join(K([1]), K("k"))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind-solo 9ce0247 | Join([1], k) |
| blind d3fc119 | raises TypeError: cannot use 'tuple' as a set element (unhashable literal in expression) |
| blind 0369561 (reviewed), blind-solo c307ab7 (reviewed) | raises TypeError: unhashable type: 'list' |

#### LIT-5: A subclass of str is accepted as a literal type

- Class: (a) rewrite bug. A str names a symbol, so a str subclass as literal type would make values that become symbols; the reference refuses it with ValueError.
- Rewrites: blind-solo (found here, by the carried-over clean-room test C1-34).
- First found: this catalogue, on blind-solo 9ce0247 and c307ab7.
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_str_subclass_cannot_be_a_literal_type.

```python
from exprcore.core import declare_kind
class Name(str):
    pass
print(declare_kind("K", literals=Name))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | raises ValueError: K: str cannot be a literal type, since a str names a symbol |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | K |

#### LIT-6: A reflected operator that returns a Python value of the literal type is refused

- Class: (a) rewrite bug. For `3 + Point("P")` the reference makes the left int a literal of the kind and accepts the int the operator returns as a literal, giving `Point(3)`.
- Rewrites: blind-solo (found here, by the carried-over clean-room test C1-33).
- First found: this catalogue, on blind-solo 9ce0247 and c307ab7.
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_reflected_operator_may_return_a_python_value_that_the_kind_takes_as_a_literal.

```python
from exprcore.core import declare_kind, set_operator
Point = declare_kind("Point", literals=int)
set_operator(Point, "+", lambda left, right: left)
print(3 + Point("P"))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | 3 |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | raises TypeError: the + operator for Point must return an expression, got int: 3 |

#### LIT-7: main: repr of a symbol whose name holds a lone surrogate raises UnicodeEncodeError

- Class: (b) reference quirk. The core stores names as UTF-8, which has no lone surrogates. The symbol can be made and compared but not printed: an accident of the Rust string type, harmless in practice.
- Promise: none now; if anything, repr should print the name with Python's escapes.
- Rewrites: main; blind 0369561 printed replacement characters (blind-6).
- First found: blind-6 on 0369561.
- Fix: blind changed to main's behaviour in 86d09a9.
- Test: no test: not worth promising.

```python
from exprcore_numbers import NumberKind
print(ascii(repr(NumberKind("a\udc80"))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises UnicodeEncodeError: 'utf-8' codec can't encode character '\udc80' in position 1: surrogates not allowed |
| blind 0369561 (reviewed) | 'a\ufffd\ufffd\ufffd' |

#### LIT-8: A name whose own __eq__ says every name is equal makes every symbol equal

- Class: (b) reference quirk. Main compares names with Python's `==`, so the name's own `__eq__` decides; a name type that answers True for every other name is not something to promise anything about.
- Promise: none.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-2 on c307ab7.
- Fix: claimed fixed in 0d1a624; confirmed.
- Test: no test: not worth promising.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind
class Name(str):
    def __eq__(self, other):
        return True
    def __hash__(self):
        return 0
a, b = NumberKind(Name("a")), NumberKind(Name("b"))
print(a == b, normalise(Add(a, b, a)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | True Mul(3, a) |
| blind 0369561 (reviewed) | raises TypeError: NumberKind takes a name (a str) or a literal of type int or Fraction, got Name: 'a' |
| blind-solo c307ab7 (reviewed) | False Add(b, Mul(2, a)) |

#### LIT-9: Comparing a literal with itself calls its __eq__ even when it is the same object

- Class: (b) reference quirk. Python containers shortcut on identity; main does not. A literal whose `==` raises is unusable either way.
- Promise: none.
- Rewrites: blind (fixed).
- First found: blind's review of 0369561 (a literal whose == raises, compared with itself).
- Fix: claimed fixed in 86d09a9; confirmed.
- Test: no test: not worth promising.

```python
from exprcore.core import declare_kind
class Boom:
    def __hash__(self):
        return 1
    def __eq__(self, other):
        raise ValueError("eq called")
K = declare_kind("K", literals=Boom)
b = Boom()
print(K(b) == K(b))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises ValueError: eq called |
| blind 0369561 (reviewed) | True |

### User code that raises or has effects

#### RAI-1: A sum built from a clean sum skips a literal comparison that raises

- Class: (a) rewrite bug. Removing the identity needs comparing each literal with it; the reference does, so a literal whose `==` raises makes normalise raise. Skipping the comparison means a literal that is equal to the identity by its own `==` would also not be removed.
- Rewrites: redesign (fixed), blind-solo (open; found here).
- First found: redesign-1 on e7e61b8; blind-solo shares it (not in its review).
- Fix: redesign claimed fixed in 5c6d20b, confirmed; blind-solo 9ce0247 still returns `G(13, k)`.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_literal_whose_comparison_with_the_identity_raises_makes_the_flattened_sum_raise.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many, declare_kind
from exprcore.normalising import declare_properties, normalise
class Touchy(int):
    def __eq__(self, other):
        if int(self) == 13 or int(other) == 13:
            raise ValueError("compared 13")
        return int(self) == int(other)
    __hash__ = int.__hash__
K = declare_kind("K", literals=Touchy, convert={int: Touchy})
k = K("k")
G = declare_function("G", Many(K), returns=K, domain=true)
declare_properties(G, is_associative=True, is_commutative=True, identity_element=K(0))
print(normalise(G(G(K(13), k), K(0))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, redesign e7e61b8 (reviewed) | raises ValueError: compared 13 |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | G(13, k) |

### Deep, wide or shared expressions

#### DEP-1: A deep expression with a raised recursion limit fails where the reference succeeds

- Class: (a) rewrite bug. On Python 3.14 a Python call does not use the C stack, so with `sys.setrecursionlimit(10**6)` the reference walks 20,000 levels. faithful raised RecursionError at its C-stack guard; blind-solo has no guard on this path and the process dies with SIGSEGV.
- Rewrites: faithful (fixed: RecursionError), blind-solo (open: segmentation fault; found here).
- First found: faithful-1 on d2fdbe6; blind-solo's crash on c307ab7 and 9ce0247 found here.
- Fix: faithful claimed fixed in 3b28ff2, confirmed; blind-solo not claimed, crashes on its final commit.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_deep_expression_normalises_when_the_recursion_limit_allows_it (subprocess; skipped before 3.14).

```python
import sys
sys.setrecursionlimit(10**6)
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind, sin
e = NumberKind("x")
for _ in range(20_000):
    e = Add(sin(e), 1)
print(normalise(e) == e)
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | False |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | crash: SIGSEGV |
| faithful d2fdbe6 (reviewed) | raises RecursionError: Stack overflow (used 8156 kB) while normalising |

#### DEP-2: Sorting a sum of two deep expressions raises RecursionError with a raised recursion limit

- Class: (a) rewrite bug. Comparing two 20,000-deep chains to sort them: the reference recurses as deep as the recursion limit allows; blind and blind-solo stop at a fixed depth of their own.
- Rewrites: blind (open), blind-solo (open).
- First found: blind-solo-7 on c307ab7, in a thread with a 1 GiB stack; without a thread c307ab7 passes and blind-solo's final commit fails; blind 0369561 and d3fc119 fail too (found here).
- Fix: not claimed; blind-solo's 549bfc9 lowered its comparison depth limit to 9,000, so its final commit refuses depths the reference handles.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_sum_of_two_deep_expressions_is_sorted_when_the_recursion_limit_allows_it (subprocess; skipped before 3.14).

```python
import sys
sys.setrecursionlimit(10**6)
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind, sin
x, y = NumberKind("x"), NumberKind("y")
for _ in range(20_000):
    x, y = sin(x), sin(y)
print(normalise(Add(y, x)) == Add(x, y))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind-solo c307ab7 (reviewed) | True |
| blind d3fc119, blind-solo 9ce0247, blind 0369561 (reviewed) | raises RecursionError: maximum recursion depth exceeded while comparing expressions |

#### DEP-3: The has-a-value check of a deep expression with a raised recursion limit overflows

- Class: (a) rewrite bug. `Mul(0, log(log(...)))` 20,000 deep with `sys.setrecursionlimit(100_000)`: the reference checks every level and keeps the product; redesign's final commit raises RecursionError ("Stack overflow").
- Rewrites: redesign (open; found here by the carried-over test from PR #113).
- First found: this catalogue, on redesign 1366199 (e7e61b8 passes).
- Fix: not claimed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_deep_expression_has_a_value_when_the_recursion_limit_allows_it (subprocess).

```python
import sys
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind, log
e = NumberKind("x")
for _ in range(20_000):
    e = log(e)
sys.setrecursionlimit(100_000)
print(normalise(Mul(0, e)) == Mul(0, e))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, blind-solo 9ce0247, redesign e7e61b8 (reviewed) | True |
| redesign 1366199 | raises RecursionError: Stack overflow (used 8152 kB) in normalise |

#### DEP-4: The exact depth at which RecursionError starts

- Class: (b) reference quirk. The threshold depends on how many Python frames each level costs, which is an accident of the implementation.
- Promise: none beyond: inputs comfortably below the recursion limit work.
- Rewrites: faithful (fixed), blind-solo, blind.
- First found: faithful-4 on d2fdbe6.
- Fix: faithful claimed fixed in 3b28ff2 (never stricter than the reference); confirmed on the reviewer's shapes; blind-solo 9ce0247 fails at 494 levels where main still succeeds.
- Test: no test: not worth promising.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind, sin
e = NumberKind("x")
for _ in range(494):
    e = Mul(0, sin(e))
print(repr(normalise(e))[:20])
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, faithful d2fdbe6 (reviewed) | 0 |
| blind-solo 9ce0247 | raises RecursionError: maximum recursion depth exceeded |

#### DEP-5: A rewrite succeeds where the reference raises RecursionError

- Class: (c) allowed difference. Ruled allowed.
- Rewrites: redesign.
- First found: attacks 02 and 04.
- Fix: n/a.
- Test: no test: allowed.

```python
from exprcore.normalising import normalise
from exprcore_numbers import NumberKind, sin
e = NumberKind("x")
for _ in range(3000):
    e = sin(e)
print(normalise(e) == e)
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, blind-solo 9ce0247 | raises RecursionError: maximum recursion depth exceeded |
| redesign 1366199 | True |

#### DEP-6: blind's two fuzz differences in the shared family

- Class: (d) not reproducible. Not reproducible. Tried: each repro alone (same result); the two 100-case chunks that hold them, in one process each, under the reference and blind d3fc119 (identical output; the slowest case 1.7 s, the chunk 16 s on either side, no growth from earlier cases); the shared family again (5,000 cases, 18 jobs, pareto0: 0 differences); and the whole original run, all 8 families, 40,000 cases, same seed, same machine (0 differences, 112 s). The original run took 359 s for the same work, so the machine was loaded then. Both cases are the slowest kind in the family and each is reported as the first case of its chunk, which is what `fuzz.py` reports when a chunk hits its 120 s timeout (it stops comparing the rest of that chunk); the comparison's log filtered out the line that names a timeout. Most likely a timeout under load, not carried-over state.
- Rewrites: blind.
- First found: COMPARISON.md, kit fuzz seed 7089009, shared family, cases 2593 (`e = Mul(e, e, x)` 14 times) and 2871 (`e = Add(e, e, 1)` 14 times, ask true).
- Fix: n/a.
- Test: no test.

### The only_/without_ parameters

#### OPT-1: A one-element tuple in without_properties is not read as that property

- Class: (a) rewrite bug. `("repetition",)` names the whole property, like the bare string.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-15 on c307ab7.
- Fix: not marked fixed in the bugs file, but 9ce0247 matches; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_without_properties_given_a_one_element_tuple_leaves_that_property_out.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind
x = NumberKind("x")
print(normalise(Add(x, x, 1, 2), without_properties=[("repetition",)]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Add(3, x, x) |
| blind-solo c307ab7 (reviewed) | Add(3, Mul(2, x)) |

#### OPT-2: An only_properties entry given as a list is refused

- Class: (a) rewrite bug. The reference unpacks any sequence: `["repetition", Add]` means that property of Add.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-16 on c307ab7.
- Fix: not marked fixed, but 9ce0247 matches; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_only_properties_entry_may_be_a_list_naming_a_property_and_a_function.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind
x = NumberKind("x")
print(normalise(Add(x, x, 0), only_properties=[["repetition", Add]]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Add(x, x, 0) |
| blind-solo c307ab7 (reviewed) | raises ValueError: ['repetition', Add] is not a property: the properties are is_associative, is_commutative, identity_element, absorbing_element, repetition |

#### OPT-3: Entries of the wrong shape in only_/without_ raise the wrong exception type

- Class: (a) rewrite bug. A non-sequence entry is a TypeError.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-17 on c307ab7.
- Fix: claimed fixed in 6c790a2; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_only_properties_entry_that_is_not_a_name_or_a_sequence_raises_type_error.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind
x = NumberKind("x")
print(normalise(Add(x, x), only_properties=[3]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: cannot unpack non-iterable int object |
| blind-solo c307ab7 (reviewed) | raises ValueError: 3 is not a property: the properties are is_associative, is_commutative, identity_element, absorbing_element, repetition |

#### OPT-4: Without is_associative for Mul, copies are still counted as if Mul were associative

- Class: (a) rewrite bug. Counting `Mul(2, x, y)` as two copies of `Mul(x, y)` needs Mul to be associative; with that property left out the reference counts the whole product as one base.
- Rewrites: blind-solo.
- First found: blind-solo-22 on c307ab7.
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_product_that_is_not_associative_under_without_properties_is_one_base_when_copies_are_counted.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, Mul, NumberKind
x, y = NumberKind("x"), NumberKind("y")
print(normalise(Add(Mul(2, x, y), Mul(3, x, y)), without_properties=[("is_associative", Mul)]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | Add(Mul(2, x, y), Mul(3, x, y)) |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | Mul(5, Mul(x, y)) |

#### OPT-5: An object that equals a function and hashes like it, given in only_functions

- Class: (b) reference quirk. Main looks functions up in a dict, so a stand-in object that hashes and compares like `Pow` counts as `Pow`; with an `__eq__` that changes its answer the result depends on how often it is asked, like an inconsistent ask. Neither is a reasonable input.
- Promise: none: entries are functions.
- Rewrites: redesign, blind-solo, faithful (fixed).
- First found: faithful-5 on d2fdbe6 (an `__eq__` that answers differently over time).
- Fix: faithful claimed fixed in 3b28ff2; confirmed.
- Test: no test: not worth promising.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Pow
class LikePow:
    def __hash__(self):
        return hash(Pow)
    def __eq__(self, other):
        return True
print(normalise(Pow(Pow(2, 3), 2), only_functions=[LikePow()]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119, faithful d2fdbe6 (reviewed) | 64 |
| redesign 1366199, blind-solo 9ce0247 | Pow(Pow(2, 3), 2) |

#### OPT-6: A non-function in only_functions is accepted silently

- Class: (b) reference quirk. Main does not check the entries, so `5` simply matches nothing. A TypeError would arguably be better; not worth pinning either way.
- Promise: none.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-39 on c307ab7.
- Fix: claimed fixed in 6c790a2; confirmed.
- Test: no test: not worth promising.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind
x = NumberKind("x")
print(normalise(Add(x, 0), only_functions=[5]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Add(x, 0) |
| blind-solo c307ab7 (reviewed) | raises TypeError: 'int' object is not an instance of 'Expr' |

### Declarations and errors at declaration

#### DEC-1: The core's declare_function accepts a domain

- Class: (a) rewrite bug. `exprcore.core.declare_function` declares a function without a domain (domains belong to `exprcore.assumptions`); an unknown keyword is a TypeError. Accepting it puts the layers' state into the core.
- Rewrites: faithful (fixed), blind (open; found here).
- First found: faithful-2 on d2fdbe6; blind 0369561 and d3fc119 found here.
- Fix: faithful claimed fixed in 3b28ff2, confirmed; blind not claimed, open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_the_core_declare_function_takes_no_domain.

```python
from exprcore.assumptions import true
from exprcore.core import declare_function
from exprcore_numbers import NumberKind
print(declare_function("F", NumberKind, returns=NumberKind, domain=true))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind-solo 9ce0247 | raises TypeError: declare_function() got an unexpected keyword argument 'domain' |
| blind d3fc119, faithful d2fdbe6 (reviewed), blind 0369561 (reviewed) | F |

#### DEC-2: declare_properties accepts values it should refuse (templates, None, non-lambdas)

- Class: (a) rewrite bug. The reference refuses a repetition template that writes with a three-parameter function, a repetition that is not a Lambda, and None as identity element, each with TypeError.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-18, 20 and 21 on c307ab7.
- Fix: claimed fixed in 6c790a2; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_repetition_template_that_writes_with_three_arguments_is_refused, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_repetition_that_is_not_a_lambda_is_refused_with_type_error, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_an_identity_element_of_none_is_refused.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties
from exprcore_numbers import NumberKind
a, b, c, t = (NumberKind(n) for n in "abct")
F3 = declare_function("F3", a, b, c, returns=NumberKind, domain=true)
M = declare_function("M", Many(NumberKind), returns=NumberKind, domain=true)
print(declare_properties(M, is_associative=True, repetition=Lambda((c, t), F3(c, t, NumberKind(0)))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: the repetition of M must write copies as the base or as a function of the count and the base, got F3(c, t, 0) |
| blind-solo c307ab7 (reviewed) | None |

#### DEC-3: declare_properties does not check earlier declarations or the number of parameters

- Class: (a) rewrite bug. Properties are declared once (also after an empty declaration), a function marked `flat` cannot then be declared associative, and a function of no arguments cannot be unordered; each is a ValueError.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-31, 32 and 44 on c307ab7, and the clean-room test C1-40.
- Fix: claimed fixed in c45849a; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_properties_declared_empty_cannot_be_declared_again, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_second_declaration_of_properties_with_an_unknown_name_raises_value_error, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_function_marked_flat_cannot_then_be_declared_associative, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_function_of_no_arguments_cannot_be_unordered.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many
from exprcore.normalising import declare_properties
from exprcore_numbers import NumberKind
G = declare_function("G", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(G)
print(declare_properties(G, is_commutative=True))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises ValueError: the properties of G are already declared |
| blind-solo c307ab7 (reviewed) | None |

#### DEC-4: The head of a lambda can be declared commutative

- Class: (a) rewrite bug. The reference refuses with ValueError: the arguments of a lambda head cannot be reordered.
- Rewrites: blind-solo (fixed), blind (open; found here).
- First found: blind-solo-47 on c307ab7; blind 0369561 and d3fc119 found here.
- Fix: blind-solo claimed fixed in d4cc0f0, confirmed; blind not claimed, open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_the_head_of_a_lambda_cannot_be_declared_commutative.

```python
from exprcore.core import Lambda
from exprcore.normalising import declare_properties
from exprcore_numbers import NumberKind
x = NumberKind("x")
print(declare_properties(Lambda(x, x).head, is_commutative=True))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind-solo 9ce0247 | raises ValueError: unordered needs a function whose arguments can be reordered, got Lambda declared with (Symbol(NumberKind), NumberKind) |
| blind d3fc119, blind 0369561 (reviewed), blind-solo c307ab7 (reviewed) | None |

#### DEC-5: Public functions take their parameters by other names or positions

- Class: (a) rewrite bug. `declare_properties(F, ...)`, `evaluate(head, args)`, `declare_kind(name, literals, literal_sort_key, ...)` and the others take these names and positions in the reference; callers may use them.
- Rewrites: blind-solo (partly fixed), blind (open; found here).
- First found: blind-solo-48 and 49 on c307ab7.
- Fix: blind-solo claimed 48 and part of 49 fixed in 9ce0247: 48 is fixed, but 9ce0247 still refuses a third positional argument of `declare_kind`; blind d3fc119 refuses both `declare_properties(F=...)` and that positional argument.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_declare_properties_takes_the_function_as_a_keyword_argument, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_evaluate_takes_its_arguments_as_keywords, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_declare_kind_takes_its_literal_sort_key_as_the_third_positional_argument.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many
from exprcore.normalising import declare_properties
from exprcore_numbers import NumberKind
G = declare_function("G", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(F=G, is_commutative=True)
print(G.properties)
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind-solo 9ce0247 | Properties(is_commutative=True) |
| blind d3fc119, blind 0369561 (reviewed), blind-solo c307ab7 (reviewed) | raises TypeError: declare_properties() missing 1 required positional argument: 'f' |

#### DEC-6: A parameter named like an Expr attribute is not reached as an attribute of an application

- Class: (a) rewrite bug. An application's arguments are reachable by parameter name, also for a name such as `properties`.
- Rewrites: blind (fixed).
- First found: blind-13 on 0369561.
- Fix: claimed fixed in 8e9f8ba; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_parameter_named_properties_is_reached_as_an_attribute_of_an_application.

```python
from exprcore.assumptions import declare_function, true
from exprcore_numbers import NumberKind
f = declare_function("f", NumberKind("properties"), returns=NumberKind, domain=true)
print(f(NumberKind("y")).properties)
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | y |
| blind 0369561 (reviewed) | raises AttributeError: 'Expr' object has no attribute 'properties' |

#### DEC-7: Two markers made by Symbol(NumberKind) are equal

- Class: (a) rewrite bug. Each `Symbol(K)` is a distinct marker in the reference.
- Rewrites: blind (fixed).
- First found: blind-15 on 0369561.
- Fix: claimed fixed in 1c05e7d; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_two_symbols_made_by_symbol_of_a_kind_are_different_markers.

```python
from exprcore.core import Symbol
from exprcore_numbers import NumberKind
print(Symbol(NumberKind) == Symbol(NumberKind))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | False |
| blind 0369561 (reviewed) | True |

#### DEC-8: The properties of a function are not equal to themselves and not hashable as one value

- Class: (a) rewrite bug. `Mul.properties == Mul.properties` and both go into one set entry.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-28 on c307ab7 (also C1-38 and C3-9 of the clean-room review, PR #115).
- Fix: claimed fixed in 1b3b2a8; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_properties_equal_themselves, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_the_properties_of_a_function_can_be_put_in_a_set.

```python
from exprcore_numbers import Mul
print(Mul.properties == Mul.properties, len({Mul.properties, Mul.properties}))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | True 1 |
| blind-solo c307ab7 (reviewed) | False 2 |

#### DEC-9: main: evaluate given a Python int raises AttributeError

- Class: (b) reference quirk. `evaluate(E, [1])` fails inside the evaluator glue with `'int' object has no attribute 'is_literal'`; a TypeError naming the bad argument would be right. An accident of main, harmless.
- Promise: none now (if anything: TypeError).
- Rewrites: main; blind-solo raised TypeError and changed to main's behaviour.
- First found: blind-solo-42 on c307ab7.
- Fix: blind-solo changed in 5294566.
- Test: no test: not worth promising.

```python
from exprcore.assumptions import declare_function, evaluate, true
from exprcore.core import Many
from exprcore_numbers import NumberKind
E = declare_function("E", Many(NumberKind), returns=NumberKind, domain=true, evaluate=lambda *a: NumberKind(len(a)))
print(evaluate(E, [1]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises AttributeError: 'int' object has no attribute 'is_literal' |
| blind-solo c307ab7 (reviewed) | raises TypeError: 'int' object is not an instance of 'Expr' |

#### DEC-10: Same exception type, different message

- Class: (c) allowed difference. Ruled allowed: wording alone is not a bug.
- Rewrites: blind (fixed), blind-solo (attacks 16 and 23).
- First found: blind-7 on 0369561; attacks 16 and 23 on 9ce0247.
- Fix: blind 86d09a9.
- Test: no test: allowed.

```python
from exprcore.core import Lambda
from exprcore_numbers import NumberKind
print(Lambda((NumberKind("x"), 1), NumberKind("x")))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: Lambda variables must be symbols, got 1 |
| blind 0369561 (reviewed) | raises TypeError: Lambda variables must be symbols, got (x, 1) |

#### DEC-11: declare_function and declare_properties take quadratic time in the number of declared functions

- Class: (a) rewrite bug. Same results, quadratic time (copy-on-write tables cloned per insert).
- Rewrites: redesign (fixed).
- First found: redesign-5 on e7e61b8.
- Fix: claimed fixed in 5c6d20b; a rough rerun at 8,000 functions gives main 0.04 s + 0.05 s, e7e61b8 0.54 s + 0.58 s, 1366199 0.05 s + 0.07 s: the fix holds.
- Test: no test: timing.

### State across calls and reloads

#### STA-1: A declaration made by user code during a call is not seen by later occurrences of a shared node

- Class: (b) reference quirk. In the reference each occurrence of `G(b, a)` is normalised afresh, so the copy after the evaluator declared G commutative is sorted and the one before is not: the reference itself gives two normal forms for one subexpression in one result. Declaring properties from inside ask, an evaluator or a literal method while normalise runs is not something to promise anything about.
- Promise: none; if anything, declarations made during a call take effect from the next call.
- Rewrites: redesign, blind-solo.
- First found: redesign-final-1, -2 and -6 on 1366199 (present at e7e61b8); blind-solo shares final-1.
- Fix: not claimed.
- Test: no test: not worth promising.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind
a, b = NumberKind("a"), NumberKind("b")
H = declare_function("H", Many(NumberKind), returns=NumberKind, domain=true)
G = declare_function("G", Many(NumberKind), returns=NumberKind, domain=true)
def declares(*args):
    declare_properties(G, is_commutative=True)
F = declare_function("F", NumberKind, returns=NumberKind, domain=true, evaluate=declares)
S = G(b, a)
print(normalise(H(S, F(1), S)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, blind d3fc119 | H(G(b, a), F(1), G(a, b)) |
| redesign 1366199, blind-solo 9ce0247, redesign e7e61b8 (reviewed), blind-solo c307ab7 (reviewed) | H(G(b, a), F(1), G(b, a)) |

#### STA-2: Behaviour after importlib.reload of exprcore's modules

- Class: (b) reference quirk. Reloading a private module replaces its tables; in main this happens to make Add and Mul lose their properties, which is not useful behaviour.
- Promise: none.
- Rewrites: faithful (fixed), redesign (partly fixed), blind, blind-solo.
- First found: faithful-3 on d2fdbe6, redesign-3 on e7e61b8, redesign-final-7 on 1366199, attack 18.
- Fix: faithful 3b28ff2 and redesign 5c6d20b claimed and confirmed for their snippets; redesign-final-7 (reloading `_booleans`) open; blind and blind-solo differ.
- Test: no test: private modules.

```python
import importlib
import sys
from exprcore.normalising import normalise
from exprcore_numbers import Add, Mul, NumberKind
x = NumberKind("x")
for name in sorted(m for m in sys.modules if m.startswith("exprcore")):
    try:
        importlib.reload(sys.modules[name])
    except Exception:
        pass
print(normalise(Mul(0, Add(x, 1, 2))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199 | Mul(0, Add(x, 1, 2)) |
| blind d3fc119, redesign e7e61b8 (reviewed) | 0 |
| blind-solo 9ce0247 | Mul(0, Add(3, x)) |

#### STA-3: Changes to private module dicts after a declaration are ignored

- Class: (b) reference quirk. Reached only through private names (`_domains`, `_properties_of_function`, `_lambda_functions`).
- Promise: none.
- Rewrites: faithful (fixed), redesign.
- First found: faithful-6, 7 and 8 on d2fdbe6.
- Fix: faithful claimed fixed in 3b28ff2, confirmed; redesign 1366199 still ignores them.
- Test: no test: private names.

```python
from exprcore.assumptions import declare_function, true
import exprcore.assumptions._domains as domains
from exprcore_numbers import NumberKind
from exprcore.normalising import normalise
F = declare_function("F", NumberKind, returns=NumberKind, domain=true)
domains._evaluations[F] = lambda a: NumberKind(a.value + 1)
print(normalise(F(NumberKind(2))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2 | 3 |
| redesign 1366199, faithful d2fdbe6 (reviewed) | F(2) |
| blind d3fc119, blind-solo 9ce0247 | raises ModuleNotFoundError: No module named 'exprcore.assumptions._domains' |

#### STA-4: Registering another kind's True through a private core helper breaks domains

- Class: (b) reference quirk. Reached only through `_calling_with_returns`.
- Promise: none.
- Rewrites: faithful (fixed).
- First found: faithful-9 on d2fdbe6.
- Fix: claimed fixed in 3b28ff2; confirmed.
- Test: no test: private names.

```python
from exprcore.core import _calling_with_returns, declare_constant, declare_kind
Flag = declare_kind("Flag")
_calling_with_returns(Flag, True, declare_constant("yes", Flag))
from exprcore.assumptions import declare_function, true
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind
G = declare_function("G", NumberKind, returns=NumberKind, domain=true)
print(normalise(Mul(0, G(NumberKind("x")))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | 0 |
| faithful d2fdbe6 (reviewed) | Mul(0, G(x)) |

### Rewrite, rules and the public helpers

#### RUL-1: A rule whose name is not a str is accepted

- Class: (a) rewrite bug. The reference raises TypeError.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-8 on c307ab7.
- Fix: claimed fixed in 0d1a624; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_rule_whose_name_is_not_a_str_is_refused.

```python
from exprcore.rewriting import rule
from exprcore_numbers import NumberKind, sin
a = NumberKind("a")
print(rule(sin(a), a, name=3))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: the name of a rule must be a str or None, got 3 |
| blind-solo c307ab7 (reviewed) | Rule(sin(a), a, name=3) |

#### RUL-2: A rule whose pattern is a bare symbol raises AttributeError

- Class: (a) rewrite bug. A bare symbol as pattern would match everything; the reference refuses it with ValueError.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-33 on c307ab7.
- Fix: claimed fixed in c45849a; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_rule_whose_pattern_is_a_bare_symbol_is_refused_with_value_error.

```python
from exprcore.rewriting import Rule
from exprcore_numbers import NumberKind
print(Rule(NumberKind("x"), 1))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises ValueError: the pattern of a rule cannot be a bare symbol, got x: it would match every expression of its kind |
| blind-solo c307ab7 (reviewed) | raises AttributeError: 'int' object has no attribute 'is_symbol' |

#### RUL-3: A rule may replace with a Python bool

- Class: (a) rewrite bug. The replacement must be an expression or a literal of the kind; a bool is refused with TypeError.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-34 on c307ab7.
- Fix: claimed fixed in 6a6e203; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_rule_cannot_replace_with_a_python_bool.

```python
from exprcore.assumptions import BoolKind
from exprcore.rewriting import rule
from exprcore_logic import Not
print(rule(Not(BoolKind("p")), True))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: the replacement must be an expression or a literal of BoolKind, got bool: True |
| blind-solo c307ab7 (reviewed) | Rule(Not(p), true) |

#### RUL-4: A rule whose condition is true never applies

- Class: (a) rewrite bug. `when=true` holds without asking.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-35 on c307ab7 (also C1-7 of the clean-room review, PR #115).
- Fix: claimed fixed in 1b3b2a8; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_rule_whose_condition_is_true_applies.

```python
from exprcore.assumptions import true
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import NumberKind, sin
x, a = NumberKind("x"), NumberKind("a")
print(rewrite(sin(x), [rule(sin(a), a, when=true)]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | x |
| blind-solo c307ab7 (reviewed) | sin(x) |

#### RUL-5: A rule that gives back its match flattens nested products

- Class: (a) rewrite bug. A match that changes nothing leaves the expression as it was.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-36 on c307ab7.
- Fix: claimed fixed in 6a6e203; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_rule_that_gives_back_its_match_leaves_nested_products_alone.

```python
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import Mul, NumberKind
x, y, z, a = (NumberKind(n) for n in "xyza")
print(rewrite(Mul(Mul(x, y), z), [rule(Mul(a), a)]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Mul(Mul(x, y), z) |
| blind-solo c307ab7 (reviewed) | Mul(x, y, z) |

#### RUL-6: A replacement that repeats the first binding changes an identity match

- Class: (a) rewrite bug. The reference tries partial matches in its order and keeps `Add(x, x, y)`.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-37 on c307ab7.
- Fix: claimed fixed in 6a6e203; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_rule_whose_replacement_repeats_the_first_binding_changes_nothing_when_the_match_is_the_identity.

```python
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import Add, NumberKind
x, y, a, b = (NumberKind(n) for n in "xyab")
print(rewrite(Add(x, x, y), [rule(Add(a, b), Add(a, a))]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Add(x, x, y) |
| blind-solo c307ab7 (reviewed) | Add(x, x, x) |

#### RUL-7: property_rules of a symbol raises AttributeError

- Class: (a) rewrite bug. A symbol is not a function: TypeError. (Main's message, `'NoneType' object is not callable`, is an accident; only the type is promised.)
- Rewrites: blind-solo (fixed).
- First found: blind-solo-29 on c307ab7.
- Fix: claimed fixed in 5294566; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_property_rules_of_a_symbol_raises_type_error.

```python
from exprcore.normalising import property_rules
from exprcore_numbers import NumberKind
print(property_rules(NumberKind("x")))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: 'NoneType' object is not callable |
| blind-solo c307ab7 (reviewed) | raises AttributeError: 'Expr' object has no attribute 'properties' |

#### RUL-8: A rule may contain a Lambda

- Class: (a) rewrite bug. The reference refuses a Lambda in a replacement with ValueError until bound variables have a design.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-43 on c307ab7.
- Fix: claimed fixed in c45849a; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_rule_whose_replacement_holds_a_lambda_is_refused.

```python
from exprcore.rewriting import rule
from exprcore_numbers import Lambda, NumberKind, cos, sin
a = NumberKind("a")
print(rule(sin(a), Lambda(a, cos(a))(a)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises ValueError: a rule cannot contain a Lambda yet, got Lambda(a, cos(a)): variables bound by a lambda need a design that does not exist yet |
| blind-solo c307ab7 (reviewed) | Rule(sin(a), Lambda(a, cos(a))(a)) |

#### RUL-9: Rewriting something that is not an expression raises AttributeError

- Class: (a) rewrite bug. The reference raises TypeError.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-9 on c307ab7.
- Fix: claimed fixed in 0d1a624; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_rewriting_something_that_is_not_an_expression_raises_type_error.

```python
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import NumberKind, sin
a = NumberKind("a")
print(rewrite(3, [rule(sin(a), a)]))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: rewrite expects an expression, got 3 |
| blind-solo c307ab7 (reviewed) | raises AttributeError: 'int' object has no attribute 'is_atom' |

#### RUL-10: combine_arguments does not write copies with the normal function it is given

- Class: (a) rewrite bug. The docstring: `normal` is called as `normal(function, arguments)` to write combined copies.
- Rewrites: blind (fixed), blind-solo (open).
- First found: blind-11 on 0369561; blind-solo-24 on c307ab7.
- Fix: blind claimed fixed in 39fb7f9, confirmed; blind-solo not claimed, open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_combine_arguments_writes_combined_copies_with_the_normal_function_it_is_given.

```python
from exprcore.normalising import combine_arguments
from exprcore_numbers import Add, NumberKind
x, z = NumberKind("x"), NumberKind("z")
print(combine_arguments(Add, [x, x], lambda condition: False, lambda head, args: z))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | z |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | Mul(2, x) |
| blind 0369561 (reviewed) | Add(x, x) |

#### RUL-11: combine_arguments has no properties_of parameter

- Class: (a) rewrite bug. It is the fifth parameter of the public function.
- Rewrites: blind-solo.
- First found: blind-solo-25 on c307ab7.
- Fix: not claimed; open.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_combine_arguments_takes_properties_of_as_a_keyword_argument.

```python
from exprcore.normalising import combine_arguments
from exprcore_numbers import Mul, NumberKind
x = NumberKind("x")
print(combine_arguments(Mul, [x, x], lambda condition: False, None, properties_of=lambda f: f.properties))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119 | Mul(x, x) |
| blind-solo 9ce0247, blind-solo c307ab7 (reviewed) | raises TypeError: combine_arguments() got an unexpected keyword argument 'properties_of' |

#### RUL-12: combine_arguments does not check its head (and panics)

- Class: (a) rewrite bug. A head that is not a function is a TypeError; blind-solo panicked (`Option::unwrap()` on None).
- Rewrites: blind-solo (fixed), blind (fixed).
- First found: blind-solo-45 on c307ab7; blind 0369561 raised AttributeError (found here).
- Fix: blind-solo claimed fixed in d4cc0f0, confirmed; blind d3fc119 matches.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_combine_arguments_with_a_symbol_as_the_head_raises_type_error.

```python
from exprcore.normalising import combine_arguments
from exprcore_numbers import NumberKind
x = NumberKind("x")
print(combine_arguments(x, [x], lambda condition: False, None))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | raises TypeError: x is of kind NumberKind, which is not a function kind, so it cannot be called |
| blind 0369561 (reviewed) | raises AttributeError: 'Expr' object has no attribute 'properties' |
| blind-solo c307ab7 (reviewed) | raises pyo3_runtime.PanicException: called `Option::unwrap()` on a `None` value |

#### RUL-13: bottom_up_every_node has no flat parameter

- Class: (a) rewrite bug. `flat` is a documented parameter.
- Rewrites: blind (fixed), blind-solo (fixed).
- First found: blind-12 on 0369561; blind-solo-27 on c307ab7.
- Fix: blind 8e9f8ba, blind-solo 5294566; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_bottom_up_every_node_takes_flat_as_a_keyword_argument.

```python
from exprcore.normalising import bottom_up_every_node
from exprcore_numbers import Add, NumberKind
x, y = NumberKind("x"), NumberKind("y")
print(bottom_up_every_node(lambda head, args: head(*args), flat=lambda head: head == Add)(Add(Add(x, y), x)))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Add(x, y, x) |
| blind 0369561 (reviewed), blind-solo c307ab7 (reviewed) | raises TypeError: bottom_up_every_node() got an unexpected keyword argument 'flat' |

#### RUL-14: bottom_up_every_node fails when at_node returns something that is not an expression

- Class: (a) rewrite bug. The docstring: walk(e) is what at_node returned.
- Rewrites: blind-solo (fixed).
- First found: blind-solo-41 on c307ab7.
- Fix: claimed fixed in 5294566; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_bottom_up_every_node_returns_what_at_node_returns_even_if_it_is_not_an_expression.

```python
from exprcore.normalising import bottom_up_every_node
from exprcore_numbers import NumberKind, sin
print(bottom_up_every_node(lambda head, args: 5)(sin(sin(NumberKind("x")))))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | 5 |
| blind-solo c307ab7 (reviewed) | raises AttributeError: 'int' object has no attribute 'is_atom' |

#### RUL-15: property_rules lists its rules in another order

- Class: (a) rewrite bug. The identity rule comes before the absorbing one, the order rewrite tries them in.
- Rewrites: blind (fixed).
- First found: blind-14 on 0369561.
- Fix: claimed fixed in 8e9f8ba; confirmed.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_property_rules_lists_the_identity_before_the_absorbing_element.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Many
from exprcore.normalising import declare_properties, property_rules
from exprcore_numbers import NumberKind
F = declare_function("F", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(F, absorbing_element=1, identity_element=0)
print(property_rules(F))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | [Rule(F(a, 0), a, name='f_identity'), Rule(F(a, 1), 1, name='f_absorbing')] |
| blind 0369561 (reviewed) | [Rule(F(a, 1), 1, name='f_absorbing'), Rule(F(a, 0), a, name='f_identity')] |

#### RUL-16: A rewrite that never ends cannot be stopped by a signal handler

- Class: (a) rewrite bug. The reference runs Python code between steps, so a SIGALRM handler can interrupt.
- Rewrites: blind-solo (fixed; found here by the carried-over clean-room test C3-30).
- First found: this catalogue, on c307ab7 (RecursionError instead of the handler's KeyboardInterrupt).
- Fix: 9ce0247 matches.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_signal_handler_can_stop_a_rewrite_that_never_ends (subprocess).

```python
import signal
from exprcore.assumptions import true
from exprcore.normalising import declare_properties
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import Add, Many, Mul, NumberKind, declare_function, sin
a = NumberKind("a")
F = declare_function("F", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(F, is_associative=True, is_commutative=True)
def stop(*args):
    raise KeyboardInterrupt
signal.signal(signal.SIGALRM, stop)
signal.setitimer(signal.ITIMER_REAL, 0.5)
try:
    rewrite(Mul(NumberKind("z"), 1), [rule(Add(a), 0), rule(Mul(a), Add(sin(a), F(a, a)))], ask=lambda condition: True)
except KeyboardInterrupt:
    print("stopped")
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | stopped |
| blind-solo c307ab7 (reviewed) | raises RecursionError: maximum recursion depth exceeded |

#### RUL-17: A partial match that changes nothing, or whose result flattens to the same node, counts as a change

- Class: (a) rewrite bug. `Mul(3)` stays an argument and `Mul(Mul(x), y)` stays nested; the reference does not unwrap either.
- Rewrites: blind-solo (fixed; found here by the carried-over clean-room tests).
- First found: this catalogue, on c307ab7 (the carried-over clean-room tests C3-28 and C3-29).
- Fix: 9ce0247 matches.
- Test: exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_partial_match_that_changes_nothing_leaves_nested_arguments_alone, exprcore/tests/test_regressions_from_the_rust_rewrites.py::test_a_partial_match_whose_result_flattens_to_the_same_node_changes_nothing.

```python
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import Mul, NumberKind, log
x, a = NumberKind("x"), NumberKind("a")
print(rewrite(Mul(log(2), Mul(x)), [rule(Mul(a), Mul(3))], ask=lambda condition: False))
```

| builds | prints or raises |
|---|---|
| main bfacdfd, faithful 3b28ff2, redesign 1366199, blind d3fc119, blind-solo 9ce0247 | Mul(log(2), Mul(3)) |
| blind-solo c307ab7 (reviewed) | Mul(log(2), 3) |

## Summary

| id | title | class | rewrites | tested |
|---|---|---|---|---|
| ORD-1 | Sorting arguments whose literals are not ordered by < panics instead of raising ValueError | a | redesign, blind-solo | yes |
| ORD-2 | main moves and merges copies across an undefined copy in a function that does not commute | b | main; blind-solo gives the order-keeping answer (counted as a blind-solo bug by the comparison and by its reviewer, entries blind-solo-6c, 6d and the reserved-check case) | strict xfail |
| ORD-3 | With more than 20 arguments and two failing comparisons, another exception wins | b | redesign, blind-solo | no: not worth promising |
| ORD-4 | Literals whose < is not transitive are sorted into a different order | b | blind (found here) | no: not worth promising |
| ORD-5 | The evaluator of a commutative function sees its arguments in written order, once | b | blind-solo (fixed) | no: not worth promising |
| CPY-1 | Copies of a base are not combined when another base has the same hash | a | redesign | yes |
| CPY-2 | Copies are combined although the template is not defined at their total count | a | blind (fixed) | yes |
| CPY-3 | Copies in a function that does not commute are added pairwise instead of all at once | a | blind-solo (fixed) | yes |
| CPY-4 | A template that writes copies with a function of any number of arguments raises IndexError | a | blind-solo | yes |
| CPY-5 | A sum built from a sum that was already clean skips comparing literals of different types | a | redesign | yes |
| CPY-6 | main: an identity made by combining copies is removed, but the neighbours it separated are not combined | b | main (reported in PR #124's description as not done); blind-solo gives the settled answer | strict xfail |
| CPY-7 | main: copies that combine into a copy of another argument are not combined with it | b | main; blind 0369561 gave the settled answer and was counted as wrong (blind-16, blind-17) | strict xfail |
| CPY-8 | main: copies whose counts add to zero under a two-argument function without identity raise TypeError | b | main; blind-solo gives `B()`, which is also wrong | no: covered by PR #127: test_copies_whose_counts_add_to_zero_stay_under_a_function_with_two_arguments_and_no_identity; no duplicate here |
| CPY-9 | combine_arguments given an argument that has its own head leaves it nested | b | blind-solo | no: outside the documented precondition |
| CPY-10 | An absorbing element among many other arguments takes quadratic time | a | redesign (fixed) | no: timing (flaky in CI) |
| FLD-1 | An evaluator that returns a non-literal for a run of literals replaces the run | a | blind (fixed), blind-solo (fixed) | yes |
| FLD-2 | An associative function left with one argument is evaluated | a | blind-solo | yes |
| FLD-3 | A literal beside copies written by a template is combined with them once literals fold | a | blind-solo | yes |
| FLD-4 | An evaluator called for 0.0 is not called again for -0.0 | a | redesign | yes |
| FLD-5 | An evaluator with state sees fewer calls | b | redesign | no: not worth promising |
| GRD-1 | main: StopIteration raised by ask becomes RuntimeError on one path and stays StopIteration on another | b | main; blind keeps StopIteration (attack 06, blind-solo-1 and redesign-2 were counted against it) | strict xfail |
| GRD-2 | An identity element that may have no value is removed | a | blind-solo (fixed) | yes |
| GRD-3 | A falsy ask that is not callable (0, False) is taken as no ask | b | blind (still), blind-solo (fixed) | no: not worth promising |
| GRD-4 | ask is called fewer times, or an inconsistent ask gives another result | c | redesign (memoises ask within a call), blind | no: allowed by the rulings |
| GRD-5 | An ask that answers Pos(0.0) and Pos(-0.0) differently | c | redesign | no: allowed by the rulings |
| GRD-6 | The condition caches call a literal's __eq__, which the reference never does | b | redesign | no: not worth promising |
| LIT-1 | An expression compared with an object that equals everything is not equal to it | a | blind (fixed) | yes |
| LIT-2 | A symbol name that is a subclass of str is refused | a | blind (fixed) | yes |
| LIT-3 | A literal whose __hash__ raises makes hash raise that error instead of TypeError | a | blind (fixed), blind-solo (fixed) | yes |
| LIT-4 | Normalising an associative function of list literals raises TypeError | a | blind (open), blind-solo (fixed) | yes |
| LIT-5 | A subclass of str is accepted as a literal type | a | blind-solo (found here, by the carried-over clean-room test C1-34) | yes |
| LIT-6 | A reflected operator that returns a Python value of the literal type is refused | a | blind-solo (found here, by the carried-over clean-room test C1-33) | yes |
| LIT-7 | main: repr of a symbol whose name holds a lone surrogate raises UnicodeEncodeError | b | main; blind 0369561 printed replacement characters (blind-6) | no: not worth promising |
| LIT-8 | A name whose own __eq__ says every name is equal makes every symbol equal | b | blind-solo (fixed) | no: not worth promising |
| LIT-9 | Comparing a literal with itself calls its __eq__ even when it is the same object | b | blind (fixed) | no: not worth promising |
| RAI-1 | A sum built from a clean sum skips a literal comparison that raises | a | redesign (fixed), blind-solo (open; found here) | yes |
| DEP-1 | A deep expression with a raised recursion limit fails where the reference succeeds | a | faithful (fixed: RecursionError), blind-solo (open: segmentation fault; found here) | yes |
| DEP-2 | Sorting a sum of two deep expressions raises RecursionError with a raised recursion limit | a | blind (open), blind-solo (open) | yes |
| DEP-3 | The has-a-value check of a deep expression with a raised recursion limit overflows | a | redesign (open; found here by the carried-over test from PR #113) | yes |
| DEP-4 | The exact depth at which RecursionError starts | b | faithful (fixed), blind-solo, blind | no: not worth promising |
| DEP-5 | A rewrite succeeds where the reference raises RecursionError | c | redesign | no: allowed |
| DEP-6 | blind's two fuzz differences in the shared family | d | blind | no |
| OPT-1 | A one-element tuple in without_properties is not read as that property | a | blind-solo (fixed) | yes |
| OPT-2 | An only_properties entry given as a list is refused | a | blind-solo (fixed) | yes |
| OPT-3 | Entries of the wrong shape in only_/without_ raise the wrong exception type | a | blind-solo (fixed) | yes |
| OPT-4 | Without is_associative for Mul, copies are still counted as if Mul were associative | a | blind-solo | yes |
| OPT-5 | An object that equals a function and hashes like it, given in only_functions | b | redesign, blind-solo, faithful (fixed) | no: not worth promising |
| OPT-6 | A non-function in only_functions is accepted silently | b | blind-solo (fixed) | no: not worth promising |
| DEC-1 | The core's declare_function accepts a domain | a | faithful (fixed), blind (open; found here) | yes |
| DEC-2 | declare_properties accepts values it should refuse (templates, None, non-lambdas) | a | blind-solo (fixed) | yes |
| DEC-3 | declare_properties does not check earlier declarations or the number of parameters | a | blind-solo (fixed) | yes |
| DEC-4 | The head of a lambda can be declared commutative | a | blind-solo (fixed), blind (open; found here) | yes |
| DEC-5 | Public functions take their parameters by other names or positions | a | blind-solo (partly fixed), blind (open; found here) | yes |
| DEC-6 | A parameter named like an Expr attribute is not reached as an attribute of an application | a | blind (fixed) | yes |
| DEC-7 | Two markers made by Symbol(NumberKind) are equal | a | blind (fixed) | yes |
| DEC-8 | The properties of a function are not equal to themselves and not hashable as one value | a | blind-solo (fixed) | yes |
| DEC-9 | main: evaluate given a Python int raises AttributeError | b | main; blind-solo raised TypeError and changed to main's behaviour | no: not worth promising |
| DEC-10 | Same exception type, different message | c | blind (fixed), blind-solo (attacks 16 and 23) | no: allowed |
| DEC-11 | declare_function and declare_properties take quadratic time in the number of declared functions | a | redesign (fixed) | no: timing |
| STA-1 | A declaration made by user code during a call is not seen by later occurrences of a shared node | b | redesign, blind-solo | no: not worth promising |
| STA-2 | Behaviour after importlib.reload of exprcore's modules | b | faithful (fixed), redesign (partly fixed), blind, blind-solo | no: private modules |
| STA-3 | Changes to private module dicts after a declaration are ignored | b | faithful (fixed), redesign | no: private names |
| STA-4 | Registering another kind's True through a private core helper breaks domains | b | faithful (fixed) | no: private names |
| RUL-1 | A rule whose name is not a str is accepted | a | blind-solo (fixed) | yes |
| RUL-2 | A rule whose pattern is a bare symbol raises AttributeError | a | blind-solo (fixed) | yes |
| RUL-3 | A rule may replace with a Python bool | a | blind-solo (fixed) | yes |
| RUL-4 | A rule whose condition is true never applies | a | blind-solo (fixed) | yes |
| RUL-5 | A rule that gives back its match flattens nested products | a | blind-solo (fixed) | yes |
| RUL-6 | A replacement that repeats the first binding changes an identity match | a | blind-solo (fixed) | yes |
| RUL-7 | property_rules of a symbol raises AttributeError | a | blind-solo (fixed) | yes |
| RUL-8 | A rule may contain a Lambda | a | blind-solo (fixed) | yes |
| RUL-9 | Rewriting something that is not an expression raises AttributeError | a | blind-solo (fixed) | yes |
| RUL-10 | combine_arguments does not write copies with the normal function it is given | a | blind (fixed), blind-solo (open) | yes |
| RUL-11 | combine_arguments has no properties_of parameter | a | blind-solo | yes |
| RUL-12 | combine_arguments does not check its head (and panics) | a | blind-solo (fixed), blind (fixed) | yes |
| RUL-13 | bottom_up_every_node has no flat parameter | a | blind (fixed), blind-solo (fixed) | yes |
| RUL-14 | bottom_up_every_node fails when at_node returns something that is not an expression | a | blind-solo (fixed) | yes |
| RUL-15 | property_rules lists its rules in another order | a | blind (fixed) | yes |
| RUL-16 | A rewrite that never ends cannot be stopped by a signal handler | a | blind-solo (fixed; found here by the carried-over clean-room test C3-30) | yes |
| RUL-17 | A partial match that changes nothing, or whose result flattens to the same node, counts as a change | a | blind-solo (fixed; found here by the carried-over clean-room tests) | yes |

Causes: 80; (a) 52, (b) 23, (c) 4, (d) 1.

## Bugs or doubtful behaviour found in main itself

From Part 1 (each has its snippet above): ORD-2 (main moves and merges copies across an undefined copy in a function that does not commute); CPY-6 (an identity made by combining copies is removed, but the neighbours it separated are not combined); CPY-7 (copies that combine into a copy of another argument are not combined with it); CPY-8 (copies whose counts add to zero under a two-argument function without identity raise TypeError); GRD-1 (StopIteration raised by ask becomes RuntimeError on one path and stays StopIteration on another); LIT-7 (repr of a symbol whose name holds a lone surrogate raises UnicodeEncodeError); DEC-9 (evaluate given a Python int raises AttributeError).

## Part 2. Ledger of bugs found in main

Each entry was run on main bfacdfd before its status was written.

### MAIN-1: Which ask questions were asked depended on memory addresses

- Status on main bfacdfd: fixed (PR #117).
- Covered by: exprcore/tests/test_normalising.py::test_the_calls_to_ask_do_not_depend_on_what_the_process_did_before.

```python
import subprocess, sys
code = """
import sys
junk = [object() for _ in range(int(sys.argv[1]))]
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind, log
asked = []
normalise(Mul(0, *(log(NumberKind(n)) for n in "abcdefgh")), lambda c: asked.append(c) or repr(c) < "Ne(e")
print(asked)
"""
for n in (0, 7, 1000, 100_000):
    print(n, subprocess.run([sys.executable, "-I", "-c", code, str(n)], capture_output=True, text=True).stdout, end="")
```

main prints:

```
0 [Ne(a, 0), Ne(b, 0), Ne(c, 0), Ne(d, 0), Ne(e, 0)]
7 [Ne(a, 0), Ne(b, 0), Ne(c, 0), Ne(d, 0), Ne(e, 0)]
1000 [Ne(a, 0), Ne(b, 0), Ne(c, 0), Ne(d, 0), Ne(e, 0)]
100000 [Ne(a, 0), Ne(b, 0), Ne(c, 0), Ne(d, 0), Ne(e, 0)]
```

### MAIN-2: A function that does not commute could need two runs to settle, e.g. `Chain(x, y, Scale(-1, y), x)`

- Status on main bfacdfd: fixed (PR #119).
- Covered by: exprcore/tests/test_normalising_counts_of_any_literal_type.py::test_copies_that_become_neighbours_when_the_copies_between_them_vanish_combine and ::test_normalising_counted_copies_twice_changes_nothing.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind
x, y, count, term = NumberKind("x"), NumberKind("y"), NumberKind("count"), NumberKind("term")
Scale = declare_function("Scale", count, term, returns=NumberKind, domain=true)
Chain = declare_function("Chain", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(Chain, is_associative=True, identity_element=0, repetition=Lambda((count, term), Scale(count, term)))
once = normalise(Chain(x, y, Scale(-1, y), x))
print(once, normalise(once))
```

main prints:

```
Scale(2, x) Scale(2, x)
```

### MAIN-3: Normalising twice could change the result once Add and Mul combined copies, e.g. `Add(2, 1, 1, x)`

- Status on main bfacdfd: fixed (introduced by PR #118, fixed by PR #123).
- Covered by: exprcore/tests/test_normalising_folds_literals.py::test_three_literals_beside_a_symbol_are_added_in_one_run, and the fuzz test test_normalising_twice_is_normalising_once.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add, NumberKind
once = normalise(Add(2, 1, 1, NumberKind("x")))
print(once, normalise(once))
```

main prints:

```
Add(4, x) Add(4, x)
```

### MAIN-4: Every path that drops a function application ignores that function's own domain, e.g. `B(I, I)` gives `I`

- Status on main bfacdfd: open: PR #127, which fixes it, is not merged. The same holds for the other eight paths #127 lists (two of them raise: `TypeError: TotalScaled takes 2 arguments, got 0` and `ZeroDivisionError`).
- Covered by: PR #127's tests in exprcore/tests/test_normalising_domains_of_dropped_applications.py (B(I, I) is test_copies_of_the_imaginary_unit_stay_under_an_idempotent_function_defined_on_reals) and its fuzz test test_normalising_never_gives_a_value_where_there_was_none; not duplicated here. CPY-8 in Part 1 is one of these paths.

```python
from exprcore.assumptions import declare_function
from exprcore.core import Lambda
from exprcore.normalising import declare_properties, normalise
from exprcore_logic import And
from exprcore_numbers import Eq, I, NumberKind, re
a, b, count = NumberKind("a"), NumberKind("b"), NumberKind("count")
B = declare_function("B", a, b, returns=NumberKind, domain=And(Eq(re(a), a), Eq(re(b), b)))
declare_properties(B, is_commutative=True, repetition=Lambda((count, a), a))
print(normalise(B(I, I)))
```

main prints:

```
I
```

### MAIN-5: The guard is stricter than necessary for `Mul(Pow(x, -1), Pow(x, -1))` and `Mul(log(x), log(x))`

- Status on main bfacdfd: open (sound, but misses a simplification).
- Covered by: PR #127's strict xfails test_two_reciprocals_combine_into_a_reciprocal_square_without_ask and test_two_copies_of_a_logarithm_combine_into_its_square_without_ask. Main's test_normalising_copies.py::test_the_square_of_a_factor_that_may_have_no_value_needs_its_powers_to_be_defined pins the logarithm case the other way.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind, Pow, log
x = NumberKind("x")
print(normalise(Mul(Pow(x, -1), Pow(x, -1))), normalise(Mul(log(x), log(x))))
```

main prints:

```
Mul(Pow(x, -1), Pow(x, -1)) Mul(log(x), log(x))
```

### MAIN-6: In a function that does not commute, an identity made by combining copies is removed but its neighbours are not combined

- Status on main bfacdfd: open; reported as not done in PR #124's description. Snippet and analysis: CPY-6.
- Covered by: strict xfail test_an_identity_made_by_combining_copies_lets_its_neighbours_combine_in_a_function_that_does_not_commute (this PR); issue #129.

### MAIN-7: Segmentation fault on Python 3.12 and 3.13 for `Mul(0, sin(...))` about 350 deep in a thread with a 256 KiB stack

- Status on main bfacdfd: open on 3.12 and 3.13, fine on 3.14 (CI runs 3.14). Reported for 300 deep with an ask on 30 November (rust-port review 3, M-3); on current main 300 and 320 now work, 350 and 500 crash, and neither an ask nor log is needed. `normalise` of the bare chain is fine; the crash is in the has-a-value check of the absorbing element. On 3.14, 500 deep gives RecursionError.
- Covered by: test_a_product_with_zero_over_a_350_deep_chain_in_a_thread_with_a_small_stack_does_not_crash in PR #135 (strict xfail before 3.14; seen to xfail on 3.12 and 3.13 and pass on 3.14); issue #132.

```python
import subprocess, sys, threading

def child(n):
    from exprcore.normalising import normalise
    from exprcore_numbers import Mul, NumberKind, sin
    e = NumberKind("x")
    for _ in range(n):
        e = sin(e)
    out = []
    def run():
        try:
            out.append(repr(normalise(Mul(0, e))))
        except BaseException as error:
            out.append(type(error).__name__)
    threading.stack_size(256 * 1024)
    t = threading.Thread(target=run)
    t.start()
    t.join()
    print(out[0][:60])

if len(sys.argv) > 1:
    child(int(sys.argv[1]))
else:
    print(sys.version.split()[0])
    for n in (100, 200, 300, 320, 350, 500):
        r = subprocess.run([sys.executable, "-I", __file__, str(n)], capture_output=True, text=True)
        print(n, "exit", r.returncode, r.stdout.strip(), r.stderr.strip()[-100:])
```

main prints:

```
== B2 3.12
3.12.14
100 exit 0 0 
200 exit 0 0 
300 exit 0 0 
320 exit 0 0 
350 exit -11  
500 exit -11  
== B2 3.13
3.13.15
100 exit 0 0 
200 exit 0 0 
300 exit 0 0 
320 exit 0 0 
350 exit -11  
500 exit -11  
== B2 3.14
3.14.7
100 exit 0 0 
200 exit 0 0 
300 exit 0 0 
320 exit 0 0 
350 exit 0 0 
500 exit 0 RecursionError
```

### MAIN-8: Copies are moved and merged across an undefined copy in a function that does not commute

- Status on main bfacdfd: open. Snippet and analysis: ORD-2 (this also explains blind-solo's reserved-check difference).
- Covered by: two strict xfails (ORD-2); issue #128.

### MAIN-9: Copies that combine into a copy of another argument are not combined with it

- Status on main bfacdfd: open. Snippet and analysis: CPY-7.
- Covered by: strict xfail (CPY-7); issue #130.

### MAIN-10: StopIteration from ask becomes RuntimeError on one path and stays StopIteration on another

- Status on main bfacdfd: open. Snippet and analysis: GRD-1.
- Covered by: strict xfail (GRD-1); issue #131.

### MAIN-11: domain_of captures a variable when a declared domain contains a Lambda (issue #43)

- Status on main bfacdfd: open.
- Covered by: no test: the issue offers two fixes (refuse such a domain, or leave lambda variables alone) and a test would choose between them; the owner's choice is needed.

```python
from exprcore.assumptions import declare_function, domain_of
from exprcore.core import Lambda
from exprcore_numbers import Ne, NumberKind
x, y, z = NumberKind("x"), NumberKind("y"), NumberKind("z")
h = declare_function("h", x, y, returns=NumberKind, domain=Ne(Lambda(y, x + y)(y), 0))
print(domain_of(h(z, z)))
```

main prints:

```
Ne(Lambda(z, Add(z, z))(z), 0)
```

### MAIN-12: An expression has a truth value (issue #4, item 1)

- Status on main bfacdfd: open.
- Covered by: strict xfail test_the_truth_value_of_a_comparison_is_refused in PR #135.

```python
from exprcore_numbers import NumberKind
x, y = NumberKind("x"), NumberKind("y")
print(bool(x < y), bool(y < x), sorted([y, x]), max(x, y))
```

main prints:

```
True True [x, y] y
```

### MAIN-13: set_operator does not check that the function takes two arguments (issue #4, item 5)

- Status on main bfacdfd: open: the error comes only when `+` is used.
- Covered by: strict xfail test_set_operator_refuses_a_function_of_one_argument in PR #135.

```python
from exprcore.core import declare_kind, set_operator
from exprcore_numbers import sin
K = declare_kind("K")
from exprcore.assumptions import declare_function, true
f = declare_function("f", K, returns=K, domain=true)
set_operator(K, "+", f)
print("accepted")
try:
    print(K("a") + K("b"))
except Exception as error:
    print(type(error).__name__, error)
```

main prints:

```
accepted
TypeError f takes 1 arguments, got 2
```

### MAIN-14: A parameter named like an attribute of an expression is silently shadowed (issue #42, item 3)

- Status on main bfacdfd: open.
- Covered by: strict xfail test_a_parameter_named_like_an_attribute_of_an_expression_is_refused in PR #135.

```python
from exprcore.assumptions import declare_function, true
from exprcore_numbers import NumberKind
kind, value = NumberKind("kind"), NumberKind("value")
F = declare_function("F", kind, value, returns=NumberKind, domain=true)
e = F(NumberKind("x"), NumberKind("y"))
print(e.kind, e.value)
```

main prints:

```
NumberKind None
```

### MAIN-15: A symbol can have an empty name (issue #42, item 4)

- Status on main bfacdfd: open.
- Covered by: strict xfail test_a_symbol_with_an_empty_name_is_refused in PR #135.

```python
from exprcore.assumptions import BoolKind
print(repr(BoolKind("")), BoolKind("").is_symbol)
try:
    BoolKind()
except TypeError as error:
    print(error)
```

main prints:

```
 True
Kind.__call__() missing 1 required positional argument: 'head'
```

### MAIN-16: An identity element equal to the absorbing element is accepted

- Status on main bfacdfd: open: the declaration contradicts itself and the absorbing element silently wins.
- Covered by: strict xfail test_an_identity_element_equal_to_the_absorbing_element_is_refused in PR #135; issue #133.

```python
from exprcore.assumptions import declare_function, true
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind
x = NumberKind("x")
F = declare_function("F", NumberKind, NumberKind, returns=NumberKind, domain=true)
declare_properties(F, identity_element=0, absorbing_element=0)
print(normalise(F(x, 0)), normalise(F(0, x)))
```

main prints:

```
0 0
```

### MAIN-17: A rule whose pattern is a constant is accepted and never applies

- Status on main bfacdfd: open: a bare symbol as pattern is refused, a constant is not, and rewrite never matches it.
- Covered by: strict xfail test_a_rule_whose_pattern_is_a_constant_is_refused in PR #135; issue #134.

```python
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import NumberKind, pi, sin
r = rule(pi, NumberKind(3))
print(r, rewrite(pi, [r]), rewrite(sin(pi), [r]))
```

main prints:

```
Rule(pi, 3) pi sin(pi)
```

### MAIN-18: rewrite decides a rule's condition as written, while normalise normalises a domain condition before asking

- Status on main bfacdfd: intended: rewriting is the layer below normalising, and rewrite already pins the analogous case for a domain (test_rewriting.py::test_a_condition_is_not_evaluated). So `Ne(2, 0)` is put to ask by rewrite and decided as `true` by normalise.
- Covered by: test_rewrite_decides_the_condition_of_a_rule_as_written_without_normalising_it in PR #135 (passes).

```python
from exprcore.normalising import normalise
from exprcore.rewriting import rewrite, rule
from exprcore_numbers import Mul, Ne, NumberKind, Pow, log
a, x = NumberKind("a"), NumberKind("x")
r = rule(Mul(a, Pow(a, -1)), 1, when=Ne(a, 0))
two = NumberKind(2)
print(rewrite(Mul(two, Pow(two, -1)), [r]))
print(rewrite(Mul(two, Pow(two, -1)), [r], ask=lambda c: print("asked", c)))
print(normalise(Mul(0, log(two)), ask=lambda c: print("asked", c)))
```

main prints:

```
Mul(2, Pow(2, -1))
asked Ne(2, 0)
Mul(2, Pow(2, -1))
0
```

### MAIN-19: A commutative function that is not associative gets its other properties only when called with two arguments

- Status on main bfacdfd: intended (stated in PR #117's description) and tested: test_normalising.py::test_the_declared_laws, ::test_what_the_laws_leave_alone, test_normalising_order.py::test_a_head_neither_associative_nor_commutative_uses_its_properties_only_on_two_arguments. A function with three fixed parameters cannot declare an identity at all (TypeError at declaration).
- Covered by: ledger only.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind
a, b, c, x, y = (NumberKind(n) for n in "abcxy")
Sym = declare_function("Sym", Many(NumberKind), returns=NumberKind, domain=true)
declare_properties(Sym, is_commutative=True, identity_element=0, absorbing_element=9, repetition=Lambda((c, a), a))
print(normalise(Sym(x, 0)), normalise(Sym(x, 9)), normalise(Sym(x, x)))
print(normalise(Sym(y, x, 0)), normalise(Sym(x, 9, y)), normalise(Sym(x, x, y)))
Three = declare_function("Three", a, b, c, returns=NumberKind, domain=true)
try:
    declare_properties(Three, is_commutative=True, identity_element=0)
except TypeError as error:
    print("TypeError:", error)
```

main prints:

```
x 9 x
Sym(0, x, y) Sym(9, x, y) Sym(x, x, y)
TypeError: Three takes 3 arguments, got 2
```

### MAIN-20: A domain cannot say "every argument is real" for a Many parameter, and is_associative needs a Many parameter

- Status on main bfacdfd: limitation: an associative Max can only have domain `true`, so `Max(I, I)` gives `I`.
- Covered by: ledger only.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many
from exprcore.normalising import declare_properties
from exprcore_numbers import Eq, NumberKind, re
a, b = NumberKind("a"), NumberKind("b")
terms = Many(NumberKind)("terms")
try:
    declare_function("MaxOfReals", terms, returns=NumberKind, domain=Eq(re(terms), terms))
except TypeError as error:
    print("domain over a Many:", error)
Max2 = declare_function("Max2", a, b, returns=NumberKind, domain=Eq(re(a), a))
try:
    declare_properties(Max2, is_associative=True)
except Exception as error:
    print("associative with two parameters:", type(error).__name__, error)
from exprcore.normalising import normalise
from exprcore_numbers import I
Max = declare_function("Max", terms, returns=NumberKind, domain=true)
declare_properties(Max, is_associative=True, is_commutative=True, repetition=Lambda((b, a), a))
print(normalise(Max(I, I)))
```

main prints:

```
domain over a Many: re expects NumberKind, got Many(NumberKind): terms
associative with two parameters: ValueError flat needs a function taking any number of arguments of the kind it returns, and no others, got Max2 of kind FunctionKind((NumberKind, NumberKind), NumberKind)
I
```

### MAIN-21: The same condition is put to ask several times in one call

- Status on main bfacdfd: performance: `Ne(z, 0)` three times for `Mul(z, Pow(z, -1))` with an ask that says True (the template's domain at count -1, at the total 0, and the value of `Pow(z, 0)`). Not wrong: the rulings make ask counts no part of the contract.
- Covered by: ledger only.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind, Pow
z = NumberKind("z")
asked = []
print(normalise(Mul(z, Pow(z, -1)), lambda c: asked.append(c)))
print(len(asked), asked)
asked.clear()
print(normalise(Mul(z, Pow(z, -1)), lambda c: asked.append(c) or True))
print(len(asked), asked)
```

main prints:

```
Mul(z, Pow(z, -1))
1 [Ne(z, 0)]
1
3 [Ne(z, 0), Ne(z, 0), Ne(z, 0)]
```

### MAIN-22: Known slow shapes

- Status on main bfacdfd: performance (rough timings, loaded machine): a sum built with `+` in a loop is quadratic (250/500/900 terms: 127/315/1012 ms) and raises RecursionError at 3,000; a subexpression shared in a DAG is walked once per use (×4 per two more levels); nested `Mul(0, log(log(...)))` is about quadratic with and without an ask; deep expressions raise RecursionError.
- Covered by: issue #106 (a comment adds the shapes it lacked: https://github.com/tilorc-bot/exprcore/issues/106#issuecomment-7301319944). Strict xfails exist for the RecursionError cases: test_normalising.py::test_a_sum_built_term_by_term_in_a_loop, test_traversal.py::test_every_node_walk_deeper_than_the_recursion_limit, test_deep_expressions.py::test_works[rewrite-*], [to_lean-*], [order-*]. No timing tests.

### MAIN-23: `Product(neg(x), 1)` from PR #107's description

- Status on main bfacdfd: obsolete: the step machinery is gone; the equivalent (a unary function beside an identity element) is right.
- Covered by: ledger only.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda
from exprcore.normalising import declare_properties, normalise
from exprcore_numbers import NumberKind, Pow, log
a, b, c, x = (NumberKind(n) for n in "abcx")
neg = declare_function("neg", a, returns=NumberKind, domain=true)
Product = declare_function("Product", a, b, returns=NumberKind, domain=true)
declare_properties(Product, is_commutative=True, identity_element=1, repetition=Lambda((c, a), Pow(a, c)))
print(normalise(Product(neg(x), 1)), normalise(Product(neg(neg(x)), 1)), normalise(Product(neg(x), neg(x))))
print(normalise(Product(log(x), 1)))
```

main prints:

```
neg(x) neg(neg(x)) Pow(neg(x), 2)
log(x)
```

### MAIN-24: A count whose literal type has a + that does not commute is accepted, and the result depends on argument order

- Status on main bfacdfd: limitation, documented ("assumed to commute and associate").
- Covered by: test_normalising_counts_of_any_literal_type.py::test_counts_whose_plus_does_not_commute_are_not_refused_and_are_added_in_the_order_of_the_sorted_arguments.

```python
from exprcore.assumptions import declare_function, true
from exprcore.core import Lambda, Many, declare_kind
from exprcore.normalising import declare_properties, normalise

class Turn:
    def __init__(self, rotation, flipped):
        self.rotation, self.flipped = rotation % 4, flipped
    def __add__(self, other):
        return Turn(self.rotation + (-other.rotation if self.flipped else other.rotation), self.flipped != other.flipped)
    def __eq__(self, other):
        return isinstance(other, Turn) and (self.rotation, self.flipped) == (other.rotation, other.flipped)
    def __hash__(self):
        return hash((self.rotation, self.flipped))
    def __repr__(self):
        return f"Turn({self.rotation}, {self.flipped})"

Turns = declare_kind("Turns", literals=Turn, literal_sort_key=lambda t: (t.flipped, t.rotation), convert={int: lambda n: Turn(n, False)})
Paint = declare_kind("Paint")
count, paint = Turns("count"), Paint("paint")
Tint = declare_function("Tint", count, paint, returns=Paint, domain=true)
Mix = declare_function("Mix", Many(Paint), returns=Paint, domain=true)
Chain = declare_function("Chain", Many(Paint), returns=Paint, domain=true)
declare_properties(Mix, is_associative=True, is_commutative=True, repetition=Lambda((count, paint), Tint(count, paint)))
declare_properties(Chain, is_associative=True, repetition=Lambda((count, paint), Tint(count, paint)))
q, s = Turn(1, False), Turn(0, True)
print(q + s, s + q)
print(normalise(Mix(Tint(s, paint), Tint(q, paint))), normalise(Mix(Tint(q, paint), Tint(s, paint))))
print(normalise(Chain(Tint(s, paint), Tint(q, paint))), normalise(Chain(Tint(q, paint), Tint(s, paint))))
```

main prints:

```
Turn(1, True) Turn(3, True)
Tint(Turn(1, True), paint) Tint(Turn(1, True), paint)
Tint(Turn(3, True), paint) Tint(Turn(1, True), paint)
```

### MAIN-25: `abs(x)`, `2 * A` and `1 + A` give unhelpful errors

- Status on main bfacdfd: `2 * A` and `1 + A`: the message does not say MatMul or MatAdd expects a matrix; `abs(x)`: no operator (limitation).
- Covered by: exprcore_matrices/tests/test_matrices_and_numbers.py, strict xfails test_an_int_times_a_matrix_says_that_matmul_expects_a_matrix and test_an_int_plus_a_matrix_says_that_matadd_expects_a_matrix; abs: ledger only.

```python
from exprcore_matrices import Matrix
from exprcore_numbers import NumberKind
x, A = NumberKind("x"), Matrix("A")
for name, f in [("abs(x)", lambda: abs(x)), ("2 * A", lambda: 2 * A), ("1 + A", lambda: 1 + A), ("A * 2", lambda: A * 2), ("x * A", lambda: x * A)]:
    try:
        print(name, "->", f())
    except Exception as error:
        print(name, "->", type(error).__name__ + ":", error)
```

main prints:

```
abs(x) -> TypeError: bad operand type for abs(): 'exprcore.Expr'
2 * A -> TypeError: unsupported operand type(s) for *: 'int' and 'exprcore.Expr'
1 + A -> TypeError: unsupported operand type(s) for +: 'int' and 'exprcore.Expr'
A * 2 -> TypeError: MatMul expects MatrixKind(NumberKind), got int: 2
x * A -> TypeError: Mul expects NumberKind, got MatrixKind(NumberKind): A
```

### MAIN-26: A domain that normalised to `false` is still put to ask

- Status on main bfacdfd: doubtful: `Mul(0, log(0))` asks about `false`, and an ask that says True to everything then makes it 0. An ask that answers True for `false` is itself wrong, so this costs a call rather than a wrong answer.
- Covered by: ledger only: not worth promising; partly covered by test_number_evaluation.py::test_normalise_does_not_let_zero_absorb_the_logarithm_of_zero.

```python
from exprcore.normalising import normalise
from exprcore_numbers import Mul, NumberKind, log
asked = []
print(normalise(Mul(0, log(0)), lambda c: asked.append(c)), asked)
print(normalise(Mul(0, log(0)), lambda c: True))
```

main prints:

```
Mul(0, log(0)) [false]
0
```

### MAIN-27: property_rules of something that is not a declared function raises an accidental error

- Status on main bfacdfd: message only: `property_rules(x)` raises `TypeError: 'NoneType' object is not callable`, `property_rules(1)` AttributeError.
- Covered by: ledger only (wording alone is not a bug).

```python
from exprcore.normalising import property_rules
from exprcore_numbers import NumberKind
from exprcore_numbers.calculus import NumberFunction
for e in (NumberKind("x"), NumberFunction("f"), 1):
    try:
        print(repr(e), "->", property_rules(e))
    except Exception as error:
        print(repr(e), "->", type(error).__name__ + ":", error)
```

main prints:

```
x -> TypeError: 'NoneType' object is not callable
f -> []
1 -> AttributeError: 'int' object has no attribute 'kind'
```

### MAIN-28: Other behaviours of main found by probing that are accidents or limitations

- Status on main bfacdfd: kind families accept `params=True` (L3); a flat head that is not unordered has no partial matches (L6, limitation); `domain_of` of a lambda and `domain` of a function constant are None (L7); declare_function checks the domain before the name (L8); a rule that swaps arguments loops until RecursionError (L9, limitation); pickling is refused (issue #4 item 4, needs a design); `1 < x` builds `Gt(x, 1)` (issue #4 item 2, documented); repr of a surrogate name raises (LIT-7); evaluate of a Python int raises AttributeError (DEC-9).
- Covered by: ledger only; pinned where noted: test_bool_kind.py::test_true_is_not_pickled_as_before, test_numbers.py (1 < x), test_domains.py (domain of a lambda head).

### MAIN-29: Two strict xfails of the open PR #110 now pass on main

- Status on main bfacdfd: fixed by PR #123: test_normalising_a_sum_near_the_size_limit_twice_is_normalising_it_once and test_a_sum_bracketed_in_three_ways_gives_the_same_result would XPASS.
- Covered by: PR #110 (needs updating).

```python
from exprcore.normalising import normalise
from exprcore_numbers import Add
once = normalise(Add(0, 1, 2 ** 13_999))
print(normalise(once) == once, once.is_literal and once.value == 2 ** 13_999 + 1)
```

main prints:

```
True True
```

## Tests carried over from PRs #113 and #115

Carried over, adapted to today's interface (`ask` for `known`, `exprcore.rewriting` for `exprcore.rules`):

- `test_a_deep_expression_has_a_value_when_the_recursion_limit_allows_it`: #113 R1-4 (now a subprocess; found a new bug in redesign, DEP-3)
- `test_a_deep_expression_in_a_thread_with_a_small_stack_gives_a_result_or_recursion_error`: #113 R1-9
- `test_deeply_nested_domain_conditions_give_a_result_or_recursion_error`: #113 R2-1
- `test_an_associative_function_of_lists_normalises_without_hashing_them`: #113 rust-port 1 (main no longer raises: an associative function of list literals now normalises)
- `test_a_rule_whose_condition_is_true_applies`: #115 C1-7
- `test_a_reflected_operator_may_return_a_python_value_that_the_kind_takes_as_a_literal`: #115 C1-33 (found a new bug in blind-solo, LIT-6)
- `test_a_str_subclass_cannot_be_a_literal_type`: #115 C1-34 (found a new bug in blind-solo, LIT-5)
- `test_properties_equal_themselves`: #115 C1-38
- `test_a_function_of_no_arguments_cannot_be_unordered`: #115 C1-40
- `test_an_object_that_equals_everything_equals_an_expression`: #115 C2-1
- `test_ask_sees_the_context_variables_of_its_caller_in_a_deep_expression`: #115 C2-6
- `test_a_parameter_name_that_starts_with_the_replacement_character_is_reached_as_an_attribute`: #115 C3-5
- `test_a_rule_cannot_put_an_application_where_a_symbol_is_expected`: #115 C3-7
- `test_an_application_whose_domain_holds_once_its_argument_is_put_in_can_be_erased`: #115 C3-8
- `test_the_properties_of_a_function_can_be_put_in_a_set`: #115 C3-9
- `test_a_partial_match_that_changes_nothing_leaves_nested_arguments_alone`: #115 C3-28 (found that blind-solo c307ab7 had it, RUL-17)
- `test_a_partial_match_whose_result_flattens_to_the_same_node_changes_nothing`: #115 C3-29 (found that blind-solo c307ab7 had it, RUL-17)
- `test_a_signal_handler_can_stop_a_rewrite_that_never_ends`: #115 C3-30 (found that blind-solo c307ab7 had it, RUL-16)

Dropped:

- #113 R1-2 (absorbing step comparing equal hashes): main no longer compares those literals, so the expected ArithmeticError is gone: behaviour changed, nothing to carry
- #113 R1-3, R2-2, R3-1, R3-4, R3-5: they register steps or declare properties with `step`/`declare_property`, which no longer exist
- #113 R1-5, R3-2: they reload private modules that no longer exist; reloads are in class (b) (STA-2)
- #113 R1-6: a Python 3.12-only sort order of a partial order; since 3.13 sorted raises, and the order is not worth promising (ORD-4)
- #113 R1-7 (two tests), R1-8: they pin StopIteration ending `all(map(...))` and `groupby` in code that no longer exists; main now gives RuntimeError on that path, which GRD-1 records as a quirk
- #115 C1-15, C1-16, C1-30, C3-14: steps and `apply_property_steps` no longer exist
