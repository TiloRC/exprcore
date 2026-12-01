from exprcore.rewriting import rule

from .arithmetic import Add, Mul, Pow
from .constants import I
from .elementary import Abs, conjugate, sign
from .kinds import NumberKind
from .relational import Eq, Ge, Gt, Le, Lt, im, re

a, b = NumberKind("a"), NumberKind("b")
a_is_real = Eq(re(a), a)

about_abs = [
    rule(Abs(Abs(a)), Abs(a), name="abs_abs"),
    rule(Abs(Mul(a, b)), Mul(Abs(a), Abs(b)), name="abs_mul"),
    rule(Abs(Pow(a, b)), Pow(Abs(a), b), when=Eq(re(b), b), name="abs_pow_real"),
    rule(Abs(a), a, when=Ge(a, 0), name="abs_nonnegative"),
    rule(Abs(a), Mul(-1, a), when=Le(a, 0), name="abs_nonpositive"),
    rule(Abs(conjugate(a)), Abs(a), name="abs_conjugate"),
    rule(Abs(I), 1, name="abs_I"),
]
about_sign = [
    rule(sign(a), 1, when=Gt(a, 0), name="sign_positive"),
    rule(sign(a), -1, when=Lt(a, 0), name="sign_negative"),
    rule(Mul(sign(a), Abs(a)), a, name="sign_times_abs"),
]
about_re = [
    rule(re(a), a, when=a_is_real, name="re_real"),
    rule(re(conjugate(a)), re(a), name="re_conjugate"),
    rule(re(I), 0, name="re_I"),
]
about_im = [
    rule(im(a), 0, when=a_is_real, name="im_real"),
    rule(im(conjugate(a)), Mul(-1, im(a)), name="im_conjugate"),
    rule(im(I), 1, name="im_I"),
]
about_conjugate = [
    rule(conjugate(a), a, when=a_is_real, name="conjugate_real"),
    rule(conjugate(conjugate(a)), a, name="conjugate_conjugate"),
    rule(conjugate(Add(a, b)), Add(conjugate(a), conjugate(b)), name="conjugate_add"),
    rule(conjugate(Mul(a, b)), Mul(conjugate(a), conjugate(b)), name="conjugate_mul"),
    rule(Mul(a, conjugate(a)), Pow(Abs(a), 2), name="mul_conjugate"),
    rule(conjugate(I), Mul(-1, I), name="conjugate_I"),
]

rules = about_abs + about_sign + about_re + about_im + about_conjugate
