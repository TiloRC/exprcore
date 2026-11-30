import Exprcore.Equal

namespace Exprcore.TestClaims

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e0_expected0_1 (x y : ℂ) :
    Exprcore.Add [Exprcore.Add [some x, Exprcore.Add [some y, some x]], Exprcore.lit 0] = Exprcore.Add [some x, some x, some y] := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e1_expected1_1 (z y x : ℂ) :
    Exprcore.Mul [Exprcore.Mul [some z, Exprcore.Mul [some y, Exprcore.lit 1]], some x] = Exprcore.Mul [some x, some y, some z] := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e2_0_1 :
    Exprcore.Add [] = Exprcore.lit 0 := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e3_expected3_1 (x : ℂ) :
    Exprcore.Mul [some x] = some x := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e4_1_1 :
    Exprcore.Mul [Exprcore.lit 1, Exprcore.lit 1] = Exprcore.lit 1 := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e5_0_1 (x y : ℂ) :
    Exprcore.Mul [Exprcore.Mul [some x, Exprcore.lit 0], some y] = Exprcore.lit 0 := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e6_0_1 :
    Exprcore.Mul [Exprcore.lit 0, Exprcore.lit 2] = Exprcore.lit 0 := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e7_expected7_1 (q p : Prop) :
    Exprcore.And [some q, Exprcore.Or [some p, Exprcore.false], some q, Exprcore.true] = Exprcore.And [some p, some q] := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e8_expected8_1 (p q : Prop) :
    Exprcore.Or [some p, Exprcore.true, some q] = Exprcore.true := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e9_expected9_1 (p : Prop) :
    Exprcore.And [some p, Exprcore.false] = Exprcore.false := by
  exprcore_equal

theorem test_normalising.test_the_declared_laws_of_numbers_and_booleans_e10_expected10_1 (p q : Prop) :
    Exprcore.Or [some p, Exprcore.Or [some q, some p]] = Exprcore.Or [some p, some q] := by
  exprcore_equal

theorem test_normalising.test_nothing_without_a_value_is_erased_e0_0_1 (x : ℂ) :
    Exprcore.Mul [Exprcore.sin (some x), Exprcore.lit 0] = Exprcore.lit 0 := by
  exprcore_equal

theorem test_normalising.test_nothing_without_a_value_is_erased_e1_0_1 (x : ℂ) :
    Exprcore.Mul [Exprcore.exp (Exprcore.sin (some x)), Exprcore.lit 0] = Exprcore.lit 0 := by
  exprcore_equal

theorem test_normalising.test_nothing_without_a_value_is_erased_e2_expected2_1 (x : ℂ) :
    Exprcore.Mul [Exprcore.log (some x), Exprcore.lit 0] = Exprcore.Mul [Exprcore.lit 0, Exprcore.log (some x)] := by
  exprcore_equal

theorem test_normalising.test_nothing_without_a_value_is_erased_e3_expected3_1 (x y : ℂ) :
    Exprcore.Mul [Exprcore.Mul [Exprcore.tan (some x), some y], Exprcore.lit 0] = Exprcore.Mul [Exprcore.lit 0, some y, Exprcore.tan (some x)] := by
  exprcore_equal

theorem test_normalising.test_nothing_without_a_value_is_erased_e4_expected4_1 (x : ℂ) :
    Exprcore.Mul [some x, Exprcore.Pow (some x) (Exprcore.lit (-1))] = Exprcore.Mul [some x, Exprcore.Pow (some x) (Exprcore.lit (-1))] := by
  exprcore_equal

theorem test_normalising.test_known_conditions_allow_more_1 (x : ℂ) :
    Exprcore.Holds (Exprcore.Ne (some x) (Exprcore.lit 0)) → Exprcore.Mul [Exprcore.log (some x), Exprcore.lit 0] = Exprcore.lit 0 := by
  exprcore_equal

theorem test_normalising.test_other_heads_only_get_normal_arguments_e0_expected0_1 (x : ℂ) :
    Exprcore.Pow (some x) (Exprcore.lit 1) = Exprcore.Pow (some x) (Exprcore.lit 1) := by
  exprcore_equal

theorem test_normalising.test_other_heads_only_get_normal_arguments_e1_expected1_1 (x : ℂ) :
    Exprcore.Pow (Exprcore.Mul [some x, Exprcore.lit 1]) (Exprcore.Add [Exprcore.lit 0, Exprcore.Mul [Exprcore.lit 1]]) = Exprcore.Pow (some x) (Exprcore.lit 1) := by
  exprcore_equal

theorem test_normalising.test_other_heads_only_get_normal_arguments_e2_expected2_1 (x y : ℂ) :
    Exprcore.Pow (Exprcore.lit 1) (Exprcore.Add [some x, some y]) = Exprcore.Pow (Exprcore.lit 1) (Exprcore.Add [some x, some y]) := by
  exprcore_equal

theorem test_normalising.test_other_heads_only_get_normal_arguments_e3_expected3_1 (p : Prop) :
    Exprcore.Not (Exprcore.Not (some p)) = Exprcore.Not (Exprcore.Not (some p)) := by
  exprcore_equal

theorem test_normalising.test_other_heads_only_get_normal_arguments_e4_expected4_1 (q p : Prop) :
    Exprcore.Not (Exprcore.And [some q, some p, Exprcore.true]) = Exprcore.Not (Exprcore.And [some p, some q]) := by
  exprcore_equal

theorem test_normalising.test_other_heads_only_get_normal_arguments_e5_expected5_1 (y : ℂ) :
    Exprcore.exp (Exprcore.log (Exprcore.Add [some y, Exprcore.lit 0])) = Exprcore.exp (Exprcore.log (some y)) := by
  exprcore_equal

theorem test_normalising.test_an_absorbing_element_beside_an_argument_without_a_value_erases_nothing_1 (x y : ℂ) :
    Exprcore.Mul [Exprcore.Mul [Exprcore.log (some x), Exprcore.lit 0], some y] = Exprcore.Mul [Exprcore.lit 0, some y, Exprcore.log (some x)] := by
  exprcore_equal

theorem test_normalising.test_an_absorbing_element_beside_an_argument_without_a_value_erases_nothing_2 (x y : ℂ) :
    Exprcore.Mul [Exprcore.log (some x), Exprcore.lit 0, some y] = Exprcore.Mul [Exprcore.lit 0, some y, Exprcore.log (some x)] := by
  exprcore_equal

theorem test_normalising.test_an_absorbing_element_erases_the_arguments_inside_its_own_brackets_1 (x y : ℂ) :
    Exprcore.Mul [Exprcore.log (some x), Exprcore.Mul [Exprcore.lit 0, some y]] = Exprcore.Mul [Exprcore.lit 0, Exprcore.log (some x)] := by
  exprcore_equal

theorem test_normalising.test_an_argument_that_becomes_the_same_head_once_normal_is_spliced_1 (x y z : ℂ) :
    Exprcore.Add [some x, Exprcore.Mul [Exprcore.lit 1, Exprcore.Add [some y, some z]]] = Exprcore.Add [some x, some y, some z] := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_adds_integers_1 :
    Exprcore.Add [Exprcore.lit 2, Exprcore.lit 3] = Exprcore.lit 5 := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_multiplies_integers_1 :
    Exprcore.Mul [Exprcore.lit 2, Exprcore.lit 3] = Exprcore.lit 6 := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_turns_a_division_of_integers_into_a_rational_literal_1 :
    Exprcore.Mul [Exprcore.lit 3, Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit (-1))] = Exprcore.rat (3/2) := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_turns_a_reciprocal_into_a_rational_literal_1 :
    Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit (-1)) = Exprcore.rat (1/2) := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_evaluates_operators_between_literals_1 :
    Exprcore.Pow (Exprcore.Add [Exprcore.Mul [Exprcore.lit 1, Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit (-1))], Exprcore.Mul [Exprcore.lit (-1), Exprcore.Mul [Exprcore.lit 1, Exprcore.Pow (Exprcore.lit 3) (Exprcore.lit (-1))]]]) (Exprcore.lit 2) = Exprcore.rat (1/36) := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_evaluates_from_the_innermost_arguments_outwards_1 :
    Exprcore.Add [Exprcore.Mul [Exprcore.lit 2, Exprcore.lit 3], Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit 3), Exprcore.rat (1/2)] = Exprcore.rat (29/2) := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_evaluates_nested_sums_as_one_sum_1 :
    Exprcore.Add [Exprcore.Add [Exprcore.lit 1, Exprcore.lit 2], Exprcore.Add [Exprcore.lit 3, Exprcore.lit 4]] = Exprcore.lit 10 := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_evaluates_the_numbers_inside_an_expression_with_a_symbol_1 (x : ℂ) :
    Exprcore.sin (Exprcore.Add [some x, Exprcore.Mul [Exprcore.lit 2, Exprcore.lit 3]]) = Exprcore.sin (Exprcore.Add [Exprcore.lit 6, some x]) := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_decides_a_comparison_of_numbers_1 :
    Exprcore.Lt (Exprcore.rat (1/3)) (Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit (-1))) = Exprcore.true := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_decides_an_equation_of_numbers_reached_differently_1 :
    Exprcore.Eq (Exprcore.Add [Exprcore.rat (1/3), Exprcore.rat (1/6)]) (Exprcore.Mul [Exprcore.lit 3, Exprcore.Pow (Exprcore.lit 6) (Exprcore.lit (-1))]) = Exprcore.true := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_evaluates_the_real_part_of_a_number_1 :
    Exprcore.Gt (Exprcore.re (Exprcore.lit 2)) (Exprcore.lit 0) = Exprcore.true := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_leaves_zero_to_the_power_minus_one_as_written_1 :
    Exprcore.Pow (Exprcore.lit 0) (Exprcore.lit (-1)) = Exprcore.Pow (Exprcore.lit 0) (Exprcore.lit (-1)) := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_does_not_let_zero_absorb_a_power_without_a_value_1 :
    Exprcore.Mul [Exprcore.lit 0, Exprcore.Pow (Exprcore.lit 0) (Exprcore.lit (-1))] = Exprcore.Mul [Exprcore.lit 0, Exprcore.Pow (Exprcore.lit 0) (Exprcore.lit (-1))] := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_lets_zero_absorb_a_logarithm_of_a_nonzero_number_1 :
    Exprcore.Mul [Exprcore.lit 0, Exprcore.log (Exprcore.lit 2)] = Exprcore.lit 0 := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_does_not_let_zero_absorb_the_logarithm_of_zero_1 :
    Exprcore.Mul [Exprcore.lit 0, Exprcore.log (Exprcore.Add [Exprcore.lit 1, Exprcore.lit (-1)])] = Exprcore.Mul [Exprcore.lit 0, Exprcore.log (Exprcore.lit 0)] := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_leaves_a_square_root_as_written_1 :
    Exprcore.Pow (Exprcore.lit 4) (Exprcore.rat (1/2)) = Exprcore.Pow (Exprcore.lit 4) (Exprcore.rat (1/2)) := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_leaves_a_power_above_the_size_limit_as_written_1 :
    Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit 14001) = Exprcore.Pow (Exprcore.lit 2) (Exprcore.lit 14001) := by
  exprcore_equal

theorem test_number_evaluation.test_normalise_of_a_literal_result_changes_nothing_1 :
    Exprcore.rat (1/2) = Exprcore.rat (1/2) := by
  exprcore_equal

end Exprcore.TestClaims
