from dataclasses import dataclass
from fractions import Fraction
from functools import reduce
from itertools import permutations
from operator import add, mul
from typing import Callable

import pytest

from exprcore.assumptions import BoolKind, declare_function, true
from exprcore.core import Lambda, Many, declare_kind
from exprcore.normalising import declare_properties, normalise


class Residue:
    modulus = 1

    def __init__(self, number):
        self.number = number % self.modulus

    def __add__(self, other):
        return type(self)(self.number + other.number)

    def __mul__(self, other):
        return type(self)(self.number * other.number)

    def __eq__(self, other):
        return type(other) is type(self) and other.number == self.number

    def __hash__(self):
        return hash((type(self), self.number))

    def __repr__(self):
        return f"{type(self).__name__}({self.number})"


class Modulo7(Residue):
    modulus = 7


class Modulo6(Residue):
    modulus = 6


class PolynomialModuloTSquaredPlusTPlusOne:
    def __init__(self, bits):
        self.bits = bits

    def __add__(self, other):
        return type(self)(self.bits ^ other.bits)

    def __mul__(self, other):
        product = 0
        for shift in range(2):
            if other.bits >> shift & 1:
                product ^= self.bits << shift
        if product & 0b100:
            product ^= 0b111
        return type(self)(product)

    def __eq__(self, other):
        return type(other) is type(self) and other.bits == self.bits

    def __hash__(self):
        return hash((type(self), self.bits))

    def __repr__(self):
        return f"Polynomial({self.bits:#04b})"


t = PolynomialModuloTSquaredPlusTPlusOne(0b10)
t_plus_one = PolynomialModuloTSquaredPlusTPlusOne(0b11)


@dataclass
class CountKind:
    kind: object
    adds: tuple
    cancels: tuple
    makes_one: tuple
    random_value: Callable

    def __post_init__(self):
        K, name = self.kind, self.kind.name
        self.x, self.y = K("x"), K("y")
        count, term = K("count"), K("term")
        self.scale = declare_function(f"Scale{name}", count, term, returns=K, domain=true)
        is_unit = declare_function(f"IsUnit{name}", term, returns=BoolKind, domain=true)
        self.inverse = declare_function(f"Inverse{name}", term, returns=K, domain=is_unit(term))
        repetition = Lambda((count, term), self.scale(count, term))
        self.total = declare_function(f"Total{name}", Many(K), returns=K, domain=true)
        declare_properties(
            self.total, is_associative=True, is_commutative=True, identity_element=0, repetition=repetition,
        )
        self.chain = declare_function(f"Chain{name}", Many(K), returns=K, domain=true)
        declare_properties(self.chain, is_associative=True, identity_element=0, repetition=repetition)

    def __repr__(self):
        return self.kind.name


count_kinds = [
    CountKind(
        declare_kind("Whole", literals=int), (2, 5, 7), (2, -2), (3, -2),
        lambda rng: rng.randint(-3, 3),
    ),
    CountKind(
        declare_kind(
            "Ratio", literals=(int, Fraction),
            convert={Fraction: lambda value: value.numerator if value.denominator == 1 else value},
        ),
        (Fraction(1, 2), Fraction(1, 3), Fraction(5, 6)), (Fraction(1, 2), Fraction(-1, 2)),
        (Fraction(1, 3), Fraction(2, 3)),
        lambda rng: Fraction(rng.randint(-3, 3), rng.randint(1, 3)),
    ),
    CountKind(
        declare_kind(
            "FieldOf7", literals=Modulo7, literal_sort_key=lambda value: value.number, convert={int: Modulo7},
        ),
        (2, 3, 5), (3, 4), (3, 5),
        lambda rng: Modulo7(rng.randrange(7)),
    ),
    CountKind(
        declare_kind(
            "FieldOf4", literals=PolynomialModuloTSquaredPlusTPlusOne, literal_sort_key=lambda value: value.bits,
            convert={int: lambda number: PolynomialModuloTSquaredPlusTPlusOne(number % 2)},
        ),
        (t, 1, t_plus_one), (t, t), (t, t_plus_one),
        lambda rng: PolynomialModuloTSquaredPlusTPlusOne(rng.randrange(4)),
    ),
    CountKind(
        declare_kind(
            "IntegersModulo6", literals=Modulo6, literal_sort_key=lambda value: value.number, convert={int: Modulo6},
        ),
        (2, 2, 4), (2, 4), (4, 3),
        lambda rng: Modulo6(rng.randrange(6)),
    ),
    CountKind(
        declare_kind(
            "GaussianIntegers", literals=complex, literal_sort_key=lambda z: (z.real, z.imag), convert={int: complex},
        ),
        (1j, 2, 2 + 1j), (1j, -1j), (1 + 1j, -1j),
        lambda rng: complex(rng.randint(-2, 2), rng.randint(-2, 2)),
    ),
]
for_every_count_kind = pytest.mark.parametrize("c", count_kinds, ids=repr)


@for_every_count_kind
def test_copies_and_counted_copies_add_with_the_literals_own_plus(c):
    a, b, total = c.adds
    assert normalise(c.total(c.scale(a, c.x), c.y, c.scale(b, c.x))) == c.total(c.y, c.scale(total, c.x))


@for_every_count_kind
def test_a_count_that_reaches_zero_removes_a_base_that_has_a_value(c):
    a, b = c.cancels
    assert normalise(c.total(c.scale(a, c.x), c.y, c.scale(b, c.x))) == c.y


@for_every_count_kind
def test_a_count_that_reaches_zero_keeps_a_base_that_may_have_no_value(c):
    a, b = c.cancels
    copies = c.total(c.scale(a, c.inverse(c.x)), c.scale(b, c.inverse(c.x)))
    assert normalise(copies) == c.scale(0, c.inverse(c.x))


@for_every_count_kind
def test_a_count_that_reaches_zero_removes_a_base_known_to_have_a_value(c):
    a, b = c.cancels
    copies = c.total(c.scale(a, c.inverse(c.x)), c.scale(b, c.inverse(c.x)))
    assert normalise(copies, lambda condition: True) == c.kind(0)


@for_every_count_kind
def test_a_count_of_one_writes_the_bare_base(c):
    a, b = c.makes_one
    assert normalise(c.total(c.scale(a, c.x), c.scale(b, c.x))) == c.x


@for_every_count_kind
def test_a_function_that_is_not_commutative_combines_neighbouring_copies(c):
    a, b, total = c.adds
    assert normalise(c.chain(c.scale(a, c.x), c.scale(b, c.x), c.y)) == c.chain(c.scale(total, c.x), c.y)


@for_every_count_kind
def test_a_function_that_is_not_commutative_leaves_copies_that_are_not_neighbours_apart(c):
    a, b, _ = c.adds
    e = c.chain(c.scale(a, c.x), c.y, c.scale(b, c.x))
    assert normalise(e) == c.chain(c.scale(a, c.x), c.y, normalise(c.scale(b, c.x)))


@for_every_count_kind
def test_copies_that_become_neighbours_when_the_copies_between_them_vanish_combine(c):
    a, b = c.cancels
    e = c.chain(c.scale(a, c.x), c.scale(a, c.y), c.scale(b, c.y), c.scale(b, c.x), c.y)
    assert normalise(e) == c.y


@for_every_count_kind
def test_normalising_counted_copies_twice_changes_nothing(c):
    a, b, _ = c.adds
    once = normalise(c.total(c.scale(a, c.x), c.x, c.y, c.scale(b, c.x), c.y))
    assert normalise(once) == once


@for_every_count_kind
def test_the_order_of_counted_copies_in_a_commutative_function_does_not_matter(c):
    a, b, _ = c.adds
    args = [c.scale(a, c.x), c.x, c.y, c.scale(b, c.x), c.scale(b, c.y)]
    assert len({normalise(c.total(*order)) for order in permutations(args)}) == 1


@pytest.mark.parametrize("c", [c for c in count_kinds if c.kind.name != "FieldOf4"], ids=repr)
def test_three_copies_are_written_with_the_count_three(c):
    assert normalise(c.total(c.x, c.x, c.x)) == c.scale(3, c.x)


FieldOf4 = count_kinds[3]


def test_two_copies_in_a_field_of_four_elements_vanish():
    assert normalise(FieldOf4.total(FieldOf4.x, FieldOf4.y, FieldOf4.x)) == FieldOf4.y


def test_three_copies_in_a_field_of_four_elements_are_one_copy():
    assert normalise(FieldOf4.total(FieldOf4.x, FieldOf4.x, FieldOf4.x)) == FieldOf4.x


IntegersModulo6 = count_kinds[4]


def test_counts_modulo_six_that_are_zero_divisors_add_to_zero():
    x, scale = IntegersModulo6.x, IntegersModulo6.scale
    assert normalise(IntegersModulo6.total(scale(3, x), scale(3, x))) == IntegersModulo6.kind(0)


Field7 = declare_kind("Field7", literals=Modulo7, literal_sort_key=lambda value: value.number, convert={int: Modulo7})
Exponent = declare_kind("Exponent", literals=int)
x7, y7, term7, factor7, count7, exponent = Field7("x"), Field7("y"), Field7("term"), Field7("factor"), Field7("count"), Exponent("exponent")
Pow7 = declare_function("Pow7", factor7, exponent, returns=Field7, domain=true)
Mul7 = declare_function("Mul7", Many(Field7), returns=Field7, domain=true)
declare_properties(
    Mul7, is_associative=True, is_commutative=True, identity_element=1, absorbing_element=0,
    repetition=Lambda((exponent, factor7), Pow7(factor7, exponent)),
)
Add7 = declare_function("Add7", Many(Field7), returns=Field7, domain=true)
declare_properties(
    Add7, is_associative=True, is_commutative=True, identity_element=0,
    repetition=Lambda((count7, term7), Mul7(count7, term7)),
)


def test_a_kind_that_converts_ints_turns_an_int_into_its_literal():
    assert Field7(10) == Field7(Modulo7(3))


def test_three_and_five_copies_in_the_field_of_seven_are_one_copy():
    assert normalise(Add7(Mul7(3, x7), Mul7(5, x7))) == x7


def test_seven_copies_in_the_field_of_seven_vanish():
    assert normalise(Add7(*[x7] * 7)) == Field7(0)


def test_eight_copies_in_the_field_of_seven_are_one_copy():
    assert normalise(Add7(*[x7] * 8, y7)) == Add7(x7, y7)


def test_a_count_in_the_field_of_seven_is_read_where_the_function_that_writes_copies_is_commutative():
    assert normalise(Add7(Mul7(x7, 4), Mul7(5, x7))) == Mul7(2, x7)


def test_seven_copies_in_a_product_in_the_field_of_seven_stay_a_seventh_power():
    assert normalise(Mul7(*[x7] * 7)) == Pow7(x7, 7)


def test_counts_without_a_sort_key_or_a_less_than_cannot_be_put_in_order():
    Unordered = declare_kind("UnorderedGaussian", literals=complex, convert={int: complex})
    term, count = Unordered("term"), Unordered("count")
    scale = declare_function("ScaleUnordered", count, term, returns=Unordered, domain=true)
    total = declare_function("TotalUnordered", Many(Unordered), returns=Unordered, domain=true)
    declare_properties(total, is_commutative=True, is_associative=True, repetition=Lambda((count, term), scale(count, term)))
    message = r"^UnorderedGaussian: its literals 1j and 2j are not ordered by <, so declare literal_sort_key$"
    with pytest.raises(ValueError, match=message):
        normalise(total(scale(2j, term), scale(1j, term)))


class Colour:
    def __init__(self, number):
        self.number = number

    def __eq__(self, other):
        return type(other) is Colour and other.number == self.number

    def __hash__(self):
        return hash(self.number)

    def __repr__(self):
        return f"Colour({self.number})"


Paint = declare_kind("Paint")


def mixes(name, count_kind, body=None):
    count, paint = count_kind("count"), Paint("paint")
    mix = declare_function(name, Many(Paint), returns=Paint, domain=true)
    tint = declare_function(f"Tint{name}", count, paint, returns=Paint, domain=true)
    template = Lambda((count, paint), paint if body is None else body(tint, count, paint))
    return mix, template


def test_a_count_whose_kind_takes_no_int_is_refused_where_the_count_is_written():
    Colours = declare_kind("Colours", literals=Colour)
    mix, template = mixes("MixColours", Colours, lambda tint, count, paint: tint(count, paint))
    message = (
        r"^the count of the repetition of MixColours has Colours, which cannot write 0, 1 and 1 \+ 1 as literals: "
        r"Colours takes a name \(a str\) or a literal of type Colour, got int: 0$"
    )
    with pytest.raises(TypeError, match=message):
        declare_properties(mix, is_associative=True, repetition=template)


def test_a_count_whose_literals_cannot_be_added_is_refused_where_the_count_is_written():
    Colours = declare_kind("ConvertedColours", literals=Colour, convert={int: Colour})
    mix, template = mixes("MixConvertedColours", Colours, lambda tint, count, paint: tint(count, paint))
    message = (
        r"^the count of the repetition of MixConvertedColours has ConvertedColours, which cannot write 0, 1 and "
        r"1 \+ 1 as literals: unsupported operand type\(s\) for \+: 'Colour' and 'Colour'$"
    )
    with pytest.raises(TypeError, match=message):
        declare_properties(mix, is_associative=True, repetition=template)


def test_a_repetition_that_does_not_use_the_count_works_for_a_kind_whose_literals_cannot_be_added():
    Colours = declare_kind("UnusedColours", literals=Colour)
    mix, template = mixes("MixUnusedColours", Colours)
    declare_properties(mix, is_associative=True, is_commutative=True, repetition=template)
    p, q = Paint("p"), Paint("q")
    assert normalise(mix(p, q, p, q, p)) == mix(p, q)


def test_convert_must_map_a_type_to_a_function():
    message = (
        r"^Broken: convert must be a dict from a type to a function from a value of that type to the value of a "
        r"literal, got \{<class 'int'>: 3\}$"
    )
    with pytest.raises(TypeError, match=message):
        declare_kind("Broken", literals=Modulo7, convert={int: 3})


WronglyConverted = declare_kind("WronglyConverted", literals=Modulo7, convert={int: str})


def test_convert_that_returns_a_value_the_kind_does_not_accept_is_an_error():
    with pytest.raises(TypeError, match=r"^WronglyConverted: convert turned 3 into '3', which is not a literal of type Modulo7$"):
        WronglyConverted(3)


def test_a_repetition_whose_count_kind_converts_ints_to_values_it_does_not_accept_is_refused():
    term, count = Field7("term"), WronglyConverted("count")
    scale = declare_function("ScaleWronglyConverted", count, term, returns=Field7, domain=true)
    total = declare_function("TotalWronglyConverted", Many(Field7), returns=Field7, domain=true)
    message = (
        r"^the count of the repetition of TotalWronglyConverted has WronglyConverted, which cannot write 0, 1 and "
        r"1 \+ 1 as literals: WronglyConverted: convert turned 0 into '0', which is not a literal of type Modulo7$"
    )
    with pytest.raises(TypeError, match=message):
        declare_properties(total, is_associative=True, repetition=Lambda((count, term), scale(count, term)))


class AtMostThree(Residue):
    modulus = 100

    def __add__(self, other):
        if self.number + other.number > 3:
            raise OverflowError(f"{self} + {other} is more than 3")
        return AtMostThree(self.number + other.number)


def test_an_error_from_the_counts_own_plus_reaches_the_caller_unchanged():
    Small = declare_kind("Small", literals=AtMostThree, literal_sort_key=lambda value: value.number, convert={int: AtMostThree})
    term, count = Small("term"), Small("count")
    scale = declare_function("ScaleSmall", count, term, returns=Small, domain=true)
    total = declare_function("TotalSmall", Many(Small), returns=Small, domain=true)
    declare_properties(total, is_associative=True, repetition=Lambda((count, term), scale(count, term)))
    with pytest.raises(OverflowError, match=r"^AtMostThree\(2\) \+ AtMostThree\(2\) is more than 3$") as raised:
        normalise(total(scale(2, term), scale(2, term)))
    assert raised.type is OverflowError


class SquareSymmetry:
    def __init__(self, rotation, is_reflection):
        self.rotation, self.is_reflection = rotation % 4, is_reflection

    def __mul__(self, other):
        turn = -other.rotation if self.is_reflection else other.rotation
        return type(self)(self.rotation + turn, self.is_reflection != other.is_reflection)

    def __pow__(self, exponent):
        inverse = self if self.is_reflection else type(self)(-self.rotation, False)
        return reduce(mul, [self if exponent > 0 else inverse] * abs(exponent), type(self)(0, False))

    def __eq__(self, other):
        return type(other) is type(self) and (other.rotation, other.is_reflection) == (self.rotation, self.is_reflection)

    def __hash__(self):
        return hash((type(self), self.rotation, self.is_reflection))

    def __repr__(self):
        return f"r**{self.rotation}" + ("*s" if self.is_reflection else "")


identity, r, s = SquareSymmetry(0, False), SquareSymmetry(1, False), SquareSymmetry(0, True)
Square = declare_kind("SquareSymmetries", literals=SquareSymmetry)
g, h, element, power = Square("g"), Square("h"), Square("element"), Exponent("power")
Power = declare_function("Power", element, power, returns=Square, domain=true)
HasSquareRoot = declare_function("HasSquareRoot", element, returns=BoolKind, domain=true)
SquareRoot = declare_function("SquareRoot", element, returns=Square, domain=HasSquareRoot(element))
Compose = declare_function("Compose", Many(Square), returns=Square, domain=true)
declare_properties(
    Compose, is_associative=True, identity_element=identity, repetition=Lambda((power, element), Power(element, power)),
)


def test_neighbouring_copies_of_a_symmetry_combine():
    assert normalise(Compose(g, g, h)) == Compose(Power(g, 2), h)


def test_copies_of_a_symmetry_that_are_not_neighbours_stay_apart():
    assert normalise(Compose(g, h, g)) == Compose(g, h, g)


def test_neighbouring_copies_of_a_literal_symmetry_combine_without_putting_literals_in_order():
    assert normalise(Compose(s, r, r, s)) == Compose(s, Power(r, 2), s)


def test_copies_of_a_literal_symmetry_that_are_not_neighbours_stay_apart():
    assert normalise(Compose(r, s, r)) == Compose(r, s, r)


def test_the_order_of_symmetries_is_kept():
    assert normalise(Compose(s, h, r, g)) == Compose(s, h, r, g)


def test_a_symmetry_next_to_its_inverse_leaves_the_identity():
    assert normalise(Compose(Power(g, -1), g)) == Square(identity)


def test_a_symmetry_next_to_its_inverse_is_removed_from_between_others():
    assert normalise(Compose(h, g, Power(g, -1), s)) == Compose(h, s)


def test_a_symmetry_that_may_have_no_value_next_to_its_inverse_is_kept_as_a_power_of_zero():
    root = SquareRoot(g)
    assert normalise(Compose(root, Power(root, -1))) == Power(root, 0)


def test_a_symmetry_known_to_have_a_value_next_to_its_inverse_leaves_the_identity():
    root = SquareRoot(g)
    assert normalise(Compose(root, Power(root, -1)), lambda condition: True) == Square(identity)


def test_symmetries_that_become_neighbours_when_a_symmetry_and_its_inverse_between_them_vanish_combine():
    assert normalise(Compose(r, g, Power(g, -1), r)) == Power(r, 2)


def test_four_quarter_turns_stay_written_as_a_fourth_power():
    assert normalise(Compose(r, r, r, r)) == Power(r, 4)


def test_normalising_symmetries_twice_changes_nothing():
    once = normalise(Compose(g, g, Power(g, -1), r, r, s, Compose(s, h), h))
    assert normalise(once) == once


class SquareSymmetryAddedByComposing(SquareSymmetry):
    __add__ = SquareSymmetry.__mul__


def test_counts_whose_plus_does_not_commute_are_not_refused_and_are_added_in_the_order_of_the_sorted_arguments():
    quarter_turn, reflection = SquareSymmetryAddedByComposing(1, False), SquareSymmetryAddedByComposing(0, True)
    Turns = declare_kind(
        "Turns", literals=SquareSymmetryAddedByComposing,
        literal_sort_key=lambda value: (value.is_reflection, value.rotation),
        convert={int: lambda number: SquareSymmetryAddedByComposing(number, False)},
    )
    count, paint = Turns("count"), Paint("paint")
    tint = declare_function("TintTurns", count, paint, returns=Paint, domain=true)
    mix = declare_function("MixTurns", Many(Paint), returns=Paint, domain=true)
    declare_properties(mix, is_associative=True, is_commutative=True, repetition=Lambda((count, paint), tint(count, paint)))
    assert quarter_turn + reflection != reflection + quarter_turn
    assert normalise(mix(tint(reflection, paint), tint(quarter_turn, paint))) == tint(quarter_turn + reflection, paint)


def value_of(e, values):
    if e.is_literal:
        return e.value
    if e.is_symbol:
        return values[e]
    args = [value_of(arg, values) for arg in e.args]
    return values[e.head](*args)


def count_kind_values(c, rng):
    zero = c.kind(0).value
    return {
        c.x: c.random_value(rng), c.y: c.random_value(rng),
        c.total: lambda *args: reduce(add, args, zero), c.chain: lambda *args: reduce(add, args, zero),
        c.scale: mul,
    }


def counted_copies(c, rng, depth=2):
    args = [
        rng.choice([c.x, c.y, c.x, c.scale(c.random_value(rng), rng.choice([c.x, c.y]))])
        for _ in range(rng.randint(0, 6))
    ]
    if depth and rng.random() < 0.3:
        args.append(counted_copies(c, rng, depth - 1))
    return rng.choice([c.total, c.chain])(*args)


@pytest.mark.fuzz
@for_every_count_kind
def test_normalising_counted_copies_keeps_the_value_and_normalising_twice_changes_nothing(fuzz, c):
    def holds(e, rng):
        once = normalise(e)
        if normalise(once) != once:
            return f"normalising {once!r} again gives {normalise(once)!r}"
        values = count_kind_values(c, rng)
        if value_of(once, values) != value_of(e, values):
            return f"{e!r} is {value_of(e, values)!r} but {once!r} is {value_of(once, values)!r}"
        return True

    fuzz.check(lambda rng: counted_copies(c, rng), holds)


@pytest.mark.fuzz
@for_every_count_kind
def test_the_order_of_counted_copies_in_a_commutative_function_never_matters(fuzz, c):
    def holds(e, rng):
        args = list(e.args)
        rng.shuffle(args)
        shuffled = normalise(e.head(*args))
        return shuffled == normalise(e) or f"{e.head(*args)!r} gives {shuffled!r}"

    fuzz.check(lambda rng: c.total(*counted_copies(c, rng).args), holds)


def word(rng, depth=2):
    letters = [Square(r), Square(s), g, h]
    args = [
        rng.choice([*letters, Power(rng.choice(letters), rng.randint(-3, 4))])
        for _ in range(rng.randint(0, 7))
    ]
    if depth and rng.random() < 0.3:
        args.insert(rng.randint(0, len(args)), word(rng, depth - 1))
    return Compose(*args)


@pytest.mark.fuzz
def test_normalising_words_of_symmetries_keeps_the_value_and_normalising_twice_changes_nothing(fuzz):
    def holds(e, rng):
        once = normalise(e)
        if normalise(once) != once:
            return f"normalising {once!r} again gives {normalise(once)!r}"
        values = {
            g: SquareSymmetry(rng.randrange(4), rng.random() < 0.5),
            h: SquareSymmetry(rng.randrange(4), rng.random() < 0.5),
            Compose: lambda *args: reduce(mul, args, identity), Power: pow,
        }
        if value_of(once, values) != value_of(e, values):
            return f"{e!r} is {value_of(e, values)!r} but {once!r} is {value_of(once, values)!r}"
        return True

    fuzz.check(word, holds)
