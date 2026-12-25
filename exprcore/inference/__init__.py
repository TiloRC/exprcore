from exprcore.core import _BackwardChaining as BackwardChaining
from exprcore.core import _Implication
from exprcore.core import _Lookup as Lookup

__all__ = ["BackwardChaining", "Lookup", "implies"]


def implies(premises, conclusion):
    return _Implication(premises, conclusion)
