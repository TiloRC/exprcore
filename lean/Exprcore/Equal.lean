import Exprcore.Calculus
import Exprcore.Logic
import Mathlib.Tactic.Ring
import Mathlib.Tactic.NormNum
import Mathlib.Tactic.SplitIfs
import Mathlib.Tactic.Tauto

open Classical

namespace Exprcore

theorem lit_eq_rat (n : ℤ) : lit n = rat n := by simp [lit, rat]

theorem add_nil : Add [] = rat 0 := by simp [Add, rat]

theorem add_rat (a : ℚ) : Add [rat a] = rat a := by simp [Add, rat]

theorem add_rat_rat (a b : ℚ) (rest : List Number) :
    Add (rat a :: rat b :: rest) = Add (rat (a + b) :: rest) := by
  cases h : rest.mapM id <;> simp [Add, rat, h, add_assoc]

theorem mul_nil : Mul [] = rat 1 := by simp [Mul, rat]

theorem mul_rat (a : ℚ) : Mul [rat a] = rat a := by simp [Mul, rat]

theorem mul_rat_rat (a b : ℚ) (rest : List Number) :
    Mul (rat a :: rat b :: rest) = Mul (rat (a * b) :: rest) := by
  cases h : rest.mapM id <;> simp [Mul, rat, h, mul_assoc]

theorem pow_rat_int (a b : ℚ) (h : b.den = 1) :
    Pow (rat a) (rat b) = if a ≠ 0 ∨ 0 < b then rat (a ^ b.num) else none := by
  obtain ⟨n, rfl⟩ : ∃ n : ℤ, b = n := ⟨b.num, (Rat.coe_int_num_of_den_eq_one h).symm⟩
  by_cases ha : a = 0
  · by_cases hn : 0 < n
    · simp [Pow, withDomain₂, powDomain, powTotal, rat, ha, hn, zero_zpow n hn.ne']
    · simp [Pow, withDomain₂, powDomain, rat, ha, hn]
  · have hc : (a : ℂ) ≠ 0 := by exact_mod_cast ha
    have : Complex.exp ((n : ℂ) * Complex.log (a : ℂ)) = (a : ℂ) ^ n := by
      rw [Complex.exp_int_mul, Complex.exp_log hc]
    simp [Pow, withDomain₂, powDomain, powTotal, rat, ha, hc, this]

theorem re_rat (a : ℚ) : re (rat a) = rat a := by simp [re, rat]

theorem eq_rat (a b : ℚ) : Eq (rat a) (rat b) = some (a = b) := by simp [Eq, rat]

theorem ne_rat (a b : ℚ) : Ne (rat a) (rat b) = some (a ≠ b) := by simp [Ne, rat]

theorem lt_rat (a b : ℚ) : Lt (rat a) (rat b) = some (a < b) := by simp [Lt, rat]

theorem le_rat (a b : ℚ) : Le (rat a) (rat b) = some (a ≤ b) := by simp [Le, rat]

theorem and_nil : And [] = some True := by simp [And]

theorem and_cons_some (a : Prop) (rest : List Boolean) :
    And (some a :: rest) = if a then And rest else some False := by
  by_cases h : a
  · have : (∃ p, some p ∈ some a :: rest ∧ ¬p) ↔ ∃ p, some p ∈ rest ∧ ¬p :=
      ⟨fun ⟨p, hp, hn⟩ => ⟨p, by simpa [h, hn] using hp, hn⟩,
        fun ⟨p, hp, hn⟩ => ⟨p, List.mem_cons_of_mem _ hp, hn⟩⟩
    simp only [And, this]
    simp [h]
  · have : ∃ p, some p ∈ some a :: rest ∧ ¬p := ⟨a, List.mem_cons_self, h⟩
    simp only [And, this]
    simp [h]

theorem or_nil : Or [] = some False := by simp [Or]

theorem or_cons_some (a : Prop) (rest : List Boolean) :
    Or (some a :: rest) = if a then some True else Or rest := by
  by_cases h : a
  · have : ∃ p, some p ∈ some a :: rest ∧ p := ⟨a, List.mem_cons_self, h⟩
    simp only [Or, this]
    simp [h]
  · have : (∃ p, some p ∈ some a :: rest ∧ p) ↔ ∃ p, some p ∈ rest ∧ p :=
      ⟨fun ⟨p, hp, hn⟩ => ⟨p, by simpa [h, hn] using hp, hn⟩,
        fun ⟨p, hp, hn⟩ => ⟨p, List.mem_cons_of_mem _ hp, hn⟩⟩
    simp only [Or, this]
    simp [h]

macro "exprcore_unfold" : tactic => `(tactic|
  simp_all [Add, Mul, Pow, sin, cos, tan, exp, log, re, withDomain, withDomain₂, powDomain,
    tanDomain, logDomain, rat, lit, pi, E, I, Eq, Ne, Lt, Le, Gt, Ge, Not, and_nil,
    and_cons_some, or_nil, or_cons_some, Exprcore.true, Exprcore.false, Holds])

macro "exprcore_equal_steps" : tactic => `(tactic|
  first
  | rfl
  | (intros
     try norm_num [lit_eq_rat, add_nil, add_rat, add_rat_rat, mul_nil, mul_rat, mul_rat_rat,
       pow_rat_int, re_rat, eq_rat, ne_rat, lt_rat, le_rat, Gt, Ge] at *
     try exprcore_unfold
     try split_ifs at * <;> try exprcore_unfold
     try ring_nf
     try tauto))

open Lean Elab Tactic in
elab "exprcore_equal" : tactic => do
  evalTactic (← `(tactic| exprcore_equal_steps))
  let goals ← getUnsolvedGoals
  unless goals.isEmpty do
    throwError "no Lean proof for {(← Term.getDeclName?).getD .anonymous}: exprcore_equal does not prove it, so it is false or needs a proof by hand. It leaves\n{goalsToMessageData goals}"

example : ¬ ∀ (x : ℂ), Exprcore.Mul [Exprcore.lit 0, Exprcore.log (some x)] = Exprcore.lit 0 :=
  fun h => by simpa [Mul, log, withDomain, logDomain, lit] using h 0

end Exprcore
