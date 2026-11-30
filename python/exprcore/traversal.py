"""Walks over expressions, written from the reference's observable behaviour."""

from ._core import is_lambda

__all__ = ["bottom_up", "bottom_up_every_node"]


def _walker(at_node, cacheable, cache):
    def visit(e):
        if e.is_atom or is_lambda(e):
            return e
        head = e.head
        keep = cache is not None and cacheable(head)
        if keep and e in cache:
            return cache[e]
        new_head = head if head.is_atom or is_lambda(head) else visit(head)
        result = at_node(new_head, [visit(arg) for arg in e.args])
        if keep:
            cache[e] = result
        return result
    return visit


def bottom_up(at_node, cacheable=lambda head: True):
    def walk(e):
        return _walker(at_node, cacheable, {})(e)
    return walk


def bottom_up_every_node(at_node):
    def walk(e):
        return _walker(at_node, None, None)(e)
    return walk
