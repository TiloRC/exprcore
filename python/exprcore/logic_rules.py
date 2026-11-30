from .functions import Lambda
from .kinds import BoolKind
from .logic import And, Or, false, true
from .properties import declare_properties

count, p = BoolKind("count"), BoolKind("p")
declare_properties(
    And, is_associative=True, is_commutative=True, identity_element=true,
    absorbing_element=false, repetition=Lambda((count, p), p),
)
declare_properties(
    Or, is_associative=True, is_commutative=True, identity_element=false,
    absorbing_element=true, repetition=Lambda((count, p), p),
)
