import exprcore_numbers._numbers

from ._core import _set_evaluate, normalise
from .logic import And, Or, false, true
from .properties import declare_properties

__all__ = ["normalise"]

# normalise evaluates numbers with the function exprcore_numbers has now.
_set_evaluate(exprcore_numbers._numbers.evaluate)

declare_properties(
    And, is_associative=True, is_commutative=True, identity_element=true,
    absorbing_element=false, is_idempotent=True,
)
declare_properties(
    Or, is_associative=True, is_commutative=True, identity_element=false,
    absorbing_element=true, is_idempotent=True,
)
