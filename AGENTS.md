# Style

Write no prose. Show what the code does with an example that a test runs.

## Examples

A file in an `examples` or `internal_examples` folder is the exception. It may have comments and prose, and the check does not count them.
A file in `examples` uses only the public interface and is a promise.
A file in `internal_examples` uses an interface only exprcore's own code calls and may change with it.
Write there for someone who does not know the code: what the thing is for, who calls it, and what to watch for.

## Docstrings

Doctests. One line of text above a group of examples is allowed.

A docstring is not required. Most functions are clearer with an example.
A small function is often clearer with no docstring.

Where the name and the parameters do not say what a function does, the
first line may be one simple sentence that does.

Good:

```python
def domain_of(e):
    """
    >>> domain_of(log(y + 1))
    Ne(Add(y, 1), 0)
    """


def _has_a_value(e, ask):
    """Whether e is known to have a value, given the conditions for which ask returns True.

    >>> _has_a_value(log(x), lambda condition: condition == Ne(x, 0))
    True
    """
```

Bad:

```python
def domain_of(e):
    """Return the domain of the application ``e``: the domain of its head
    with each parameter replaced by the argument in its position.
    """
```

## Parameters and result

A function is user-facing when its docstring has a `Parameters` section,
after the first line and before any examples. Those are the functions in the
documentation. The docstring of any other function, if it has one, is at most
a first line and examples. A function whose name has a leading underscore is
never user-facing.

- A section is its heading, a line of `=` of the same length and a blank line,
  then its entries, in SymPy's layout.
- `Parameters` has one entry for each parameter, in the order of the signature:
  `name : type`, with the description indented under it.
- `Returns` follows unless the function returns nothing. It has one entry: the
  type, with the description indented under it.
- The type is what to pass, as a Python type or a short role: `bool`, `int`,
  `expression`, `function`, `pattern`, `condition`, `callable`,
  `dict of pattern to expression`. Add `, optional` where there is a default.
- No other section and no other paragraph.
- Use what a reader can type and check, such as `e.head` or `ask(condition)`,
  not a term that needs a definition.
- Leave out what an example shows and what reading the code answers.

Good:

```python
def rewrite(e, rules, ask=None):
    """Apply the rules to e until none applies.

    Parameters
    ==========

    e : expression
        The expression to rewrite.
    rules : list of Rule
        The rules to try, in order.
    ask : callable, optional
        Called as ask(condition). Returns True if condition holds, False
        if it does not, and None if it cannot tell. A rule that needs
        condition applies only where ask returns True.

    Returns
    =======

    expression
        The rewritten expression.

    >>> rewrite(x / x, rules, ask=lambda condition: True)
    1
    """
```

Bad:

```python
def rewrite(e, rules, ask=None):
    """Apply the rules to e until none applies.

    The engine walks the expression bottom-up and restarts after each
    rule that applies.

    Args:
        e (Expr): The expression to rewrite.

    Parameters
    ----------
    rules
        The rules to try, in order.
    """
```

## Writing a user-facing docstring

Write it in its own commit, once the function's behaviour is settled. To check
that commit, `pytest tests/test_doctests.py tests/test_prose.py` is enough.

Before writing, put in the pull request description, for each docstring:

- who calls this function and what they already know,
- what they would get wrong from the name and signature alone,
- the one example that shows that.

Then have a new subagent read only the docstring, not the code, and say what
it would pass for each parameter and what it expects back. Rewrite until its
answer is right, and say in the pull request that this was done. Use the most
capable model available for this step.

If the signature already says everything, write no docstring.

## Comments

None, in Python, Rust, Lean, TOML and YAML.

| The comment would say | Do this instead |
|---|---|
| what the code does | rename or restructure the code |
| how the code behaves | add a doctest or a test |
| a decision that is still open | open an issue |

## Markdown

No README and no other Markdown file.
`ARCHITECTURE.md` is the exception, which the owner asked for: diagrams and tables drawn by hand, with at most a few lines above each.

## The check

`tests/test_prose.py` counts the lines of prose in each file and compares
them with `tests/prose_budget.txt`. A file that is not listed has a budget
of 0.

- The first line of a docstring is not counted. Neither are `Parameters` and
  `Returns` where the function has no leading underscore, `Parameters` has
  the parameters in order, each with a type, and `Returns` is there unless
  the function returns nothing. `Args:` and `Returns:` are not counted either
  until the docstrings that have them are converted.
- After removing prose, run `python tests/test_prose.py` and commit the
  lower budget.
- Do not raise a number or add a file to the budget unless the owner asks.

## Layers

`exprcore.core` imports nothing else of exprcore. In `exprcore.essentials`, the submodules `booleans`, `functions`, `registration` and `syntax` import only the core, and `context` imports the core and `booleans`.
Then `exprcore.assumptions`, `exprcore.rewriting` and `exprcore.normalising`: each imports only from the ones before it, and from a submodule of `exprcore.essentials` rather than the package itself.
`exprcore_logic`, `exprcore_numbers` and `exprcore_matrices` import from exprcore, and exprcore imports none of them.
`tests/test_package_dependencies.py` checks this and lists each exception.
