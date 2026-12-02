import Exprcore.Calculus
import Exprcore.Facts
import Exprcore.Logic

noncomputable example (x y : ℂ) : Exprcore.Number := Exprcore.Add [some x, Exprcore.Mul [Exprcore.lit (-1), some y]]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Mul [some x, Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit (-1))]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Mul [some x, Exprcore.rat (-1/2)], Exprcore.rat (3/4)]
noncomputable example (x y : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Pow Exprcore.E (Exprcore.Mul [Exprcore.I, Exprcore.pi]), Exprcore.log (Exprcore.Add [Exprcore.sin (some x), Exprcore.Mul [Exprcore.cos (some y), Exprcore.tan (some x)]])]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Pow (Exprcore.exp (Exprcore.re (some x))) (Exprcore.lit (-3))
noncomputable example : Exprcore.Number := Exprcore.Mul [Exprcore.Add [], Exprcore.Mul []]
noncomputable example (x y : ℂ) (p q : Prop) : Exprcore.Boolean := Exprcore.And [Exprcore.Eq (some x) (Exprcore.lit 0), Exprcore.Or [some p, Exprcore.Not (some q)], Exprcore.Ne (some x) (some y), Exprcore.true]
noncomputable example (x y : ℂ) : Exprcore.Boolean := Exprcore.Or [Exprcore.Lt (some x) (some y), Exprcore.Le (some x) (some y), Exprcore.Gt (some x) (some y), Exprcore.Ge (some x) (some y), Exprcore.false]
noncomputable example : ℂ → Exprcore.Number := fun x => Exprcore.Mul [some x, some x]
noncomputable example (y : ℂ) : Exprcore.Number := Exprcore.apply (fun x => Exprcore.sin (some x)) (Exprcore.Add [some y, Exprcore.lit 1])
noncomputable example (x y : ℂ) (f : ℂ → Exprcore.Number) : Exprcore.Number := Exprcore.Add [Exprcore.apply f (some x), Exprcore.apply (Exprcore.Derivative f) (some y)]
noncomputable example : ℂ → Exprcore.Number := Exprcore.Derivative (Exprcore.Derivative (fun z => Exprcore.sin (some z)))
noncomputable example : ℂ → Exprcore.Number := fun y => Exprcore.apply (Exprcore.Derivative (fun x => Exprcore.Mul [some x, some y])) (some y)
noncomputable example (I pi «fun» «at» «x 1» «θ» : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Mul [some I, Exprcore.I], some pi], some «fun»], some «at»], some «x 1»], some «θ»]
noncomputable example (true Not : Prop) : Exprcore.Boolean := Exprcore.And [some true, some Not, Exprcore.true]

section
open Exprcore

noncomputable example (x y : ℂ) : Exprcore.Number := Exprcore.Add [some x, Exprcore.Mul [Exprcore.lit (-1), some y]]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Mul [some x, Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit (-1))]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Mul [some x, Exprcore.rat (-1/2)], Exprcore.rat (3/4)]
noncomputable example (x y : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Pow Exprcore.E (Exprcore.Mul [Exprcore.I, Exprcore.pi]), Exprcore.log (Exprcore.Add [Exprcore.sin (some x), Exprcore.Mul [Exprcore.cos (some y), Exprcore.tan (some x)]])]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Pow (Exprcore.exp (Exprcore.re (some x))) (Exprcore.lit (-3))
noncomputable example : Exprcore.Number := Exprcore.Mul [Exprcore.Add [], Exprcore.Mul []]
noncomputable example (x y : ℂ) (p q : Prop) : Exprcore.Boolean := Exprcore.And [Exprcore.Eq (some x) (Exprcore.lit 0), Exprcore.Or [some p, Exprcore.Not (some q)], Exprcore.Ne (some x) (some y), Exprcore.true]
noncomputable example (x y : ℂ) : Exprcore.Boolean := Exprcore.Or [Exprcore.Lt (some x) (some y), Exprcore.Le (some x) (some y), Exprcore.Gt (some x) (some y), Exprcore.Ge (some x) (some y), Exprcore.false]
noncomputable example : ℂ → Exprcore.Number := fun x => Exprcore.Mul [some x, some x]
noncomputable example (y : ℂ) : Exprcore.Number := Exprcore.apply (fun x => Exprcore.sin (some x)) (Exprcore.Add [some y, Exprcore.lit 1])
noncomputable example (x y : ℂ) (f : ℂ → Exprcore.Number) : Exprcore.Number := Exprcore.Add [Exprcore.apply f (some x), Exprcore.apply (Exprcore.Derivative f) (some y)]
noncomputable example : ℂ → Exprcore.Number := Exprcore.Derivative (Exprcore.Derivative (fun z => Exprcore.sin (some z)))
noncomputable example : ℂ → Exprcore.Number := fun y => Exprcore.apply (Exprcore.Derivative (fun x => Exprcore.Mul [some x, some y])) (some y)
noncomputable example (I pi «fun» «at» «x 1» «θ» : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Mul [some I, Exprcore.I], some pi], some «fun»], some «at»], some «x 1»], some «θ»]
noncomputable example (true Not : Prop) : Exprcore.Boolean := Exprcore.And [some true, some Not, Exprcore.true]

end

namespace Exprcore

noncomputable example (x y : ℂ) : Exprcore.Number := Exprcore.Add [some x, Exprcore.Mul [Exprcore.lit (-1), some y]]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Mul [some x, Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit (-1))]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Mul [some x, Exprcore.rat (-1/2)], Exprcore.rat (3/4)]
noncomputable example (x y : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Pow Exprcore.E (Exprcore.Mul [Exprcore.I, Exprcore.pi]), Exprcore.log (Exprcore.Add [Exprcore.sin (some x), Exprcore.Mul [Exprcore.cos (some y), Exprcore.tan (some x)]])]
noncomputable example (x : ℂ) : Exprcore.Number := Exprcore.Pow (Exprcore.exp (Exprcore.re (some x))) (Exprcore.lit (-3))
noncomputable example : Exprcore.Number := Exprcore.Mul [Exprcore.Add [], Exprcore.Mul []]
noncomputable example (x y : ℂ) (p q : Prop) : Exprcore.Boolean := Exprcore.And [Exprcore.Eq (some x) (Exprcore.lit 0), Exprcore.Or [some p, Exprcore.Not (some q)], Exprcore.Ne (some x) (some y), Exprcore.true]
noncomputable example (x y : ℂ) : Exprcore.Boolean := Exprcore.Or [Exprcore.Lt (some x) (some y), Exprcore.Le (some x) (some y), Exprcore.Gt (some x) (some y), Exprcore.Ge (some x) (some y), Exprcore.false]
noncomputable example : ℂ → Exprcore.Number := fun x => Exprcore.Mul [some x, some x]
noncomputable example (y : ℂ) : Exprcore.Number := Exprcore.apply (fun x => Exprcore.sin (some x)) (Exprcore.Add [some y, Exprcore.lit 1])
noncomputable example (x y : ℂ) (f : ℂ → Exprcore.Number) : Exprcore.Number := Exprcore.Add [Exprcore.apply f (some x), Exprcore.apply (Exprcore.Derivative f) (some y)]
noncomputable example : ℂ → Exprcore.Number := Exprcore.Derivative (Exprcore.Derivative (fun z => Exprcore.sin (some z)))
noncomputable example : ℂ → Exprcore.Number := fun y => Exprcore.apply (Exprcore.Derivative (fun x => Exprcore.Mul [some x, some y])) (some y)
noncomputable example (I pi «fun» «at» «x 1» «θ» : ℂ) : Exprcore.Number := Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Add [Exprcore.Mul [some I, Exprcore.I], some pi], some «fun»], some «at»], some «x 1»], some «θ»]
noncomputable example (true Not : Prop) : Exprcore.Boolean := Exprcore.And [some true, some Not, Exprcore.true]

end Exprcore
