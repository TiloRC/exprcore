import Exprcore.Calculus
import Exprcore.Facts
import Exprcore.Logic

namespace Exprcore.ArithmeticRules.Statement

abbrev add_identity : Prop :=
  ∀ (a : Exprcore.Number), Exprcore.Add [a, Exprcore.lit 0] = a

abbrev add_self : Prop :=
  ∀ (a : Exprcore.Number), Exprcore.Add [a, a] = Exprcore.Mul [Exprcore.lit 2, a]

abbrev add_inverse : Prop :=
  ∀ (a : Exprcore.Number), a ≠ none → Exprcore.Add [a, Exprcore.Mul [Exprcore.lit (-1), a]] = Exprcore.lit 0

abbrev mul_identity : Prop :=
  ∀ (a : Exprcore.Number), Exprcore.Mul [a, Exprcore.lit 1] = a

abbrev mul_absorbing : Prop :=
  ∀ (a : Exprcore.Number), a ≠ none → Exprcore.Mul [a, Exprcore.lit 0] = Exprcore.lit 0

abbrev mul_inverse : Prop :=
  ∀ (a : Exprcore.Number), Exprcore.Holds (Exprcore.Ne a (Exprcore.lit 0)) → a ≠ none → Exprcore.Mul [a, Exprcore.Pow a (Exprcore.lit (-1))] = Exprcore.lit 1

abbrev pow_one : Prop :=
  ∀ (a : Exprcore.Number), Exprcore.Pow a (Exprcore.lit 1) = a

abbrev pow_zero : Prop :=
  ∀ (a : Exprcore.Number), Exprcore.Holds (Exprcore.Ne a (Exprcore.lit 0)) → a ≠ none → Exprcore.Pow a (Exprcore.lit 0) = Exprcore.lit 1

abbrev exp_log : Prop :=
  ∀ (a : Exprcore.Number), Exprcore.Holds (Exprcore.Ne a (Exprcore.lit 0)) → Exprcore.exp (Exprcore.log a) = a

abbrev add_unordered : Prop :=
  Exprcore.Unordered Exprcore.Add

abbrev add_flat : Prop :=
  Exprcore.Flat Exprcore.Add

abbrev mul_unordered : Prop :=
  Exprcore.Unordered Exprcore.Mul

abbrev mul_flat : Prop :=
  Exprcore.Flat Exprcore.Mul

end Exprcore.ArithmeticRules.Statement

namespace Exprcore.ArithmeticRules

structure Proved : Prop where
  add_identity : Statement.add_identity
  add_self : Statement.add_self
  add_inverse : Statement.add_inverse
  mul_identity : Statement.mul_identity
  mul_absorbing : Statement.mul_absorbing
  mul_inverse : Statement.mul_inverse
  pow_one : Statement.pow_one
  pow_zero : Statement.pow_zero
  exp_log : Statement.exp_log
  add_unordered : Statement.add_unordered
  add_flat : Statement.add_flat
  mul_unordered : Statement.mul_unordered
  mul_flat : Statement.mul_flat

end Exprcore.ArithmeticRules
