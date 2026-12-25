# exprcore_sympy

Call SymPy's functions on exprcore expressions of any kind. Each argument is
converted to SymPy, the SymPy function runs unchanged, and the result is
converted back. A kind takes part by registering the SymPy counterpart of each
of its functions, symbols and literals.

Nothing here is implemented yet. This file is the proposal.

## Data flow

Each node is data and each arrow is a transformation. The example beside each
node follows one call, `factor(x*x - 1)` with `x` a `NumberKind` symbol.

```mermaid
---
config:
  flowchart:
    wrappingWidth: 300
  themeCSS: |
    .filepath { background: #e5e7eb; color: #4b5563; font: 13px monospace; padding: 1px 4px; border-radius: 3px; white-space: nowrap; }
    .node foreignObject { overflow: visible; }
    .sample { position: absolute; left: calc(50% - 450px); top: 50%; transform: translateY(-50%); width: 261px; padding: 5px 8px; border-left: 3px solid #5494cf; background: rgba(84,148,207,0.10); font: 15px/1.5 monospace; white-space: pre; text-align: left; }
    .sample + br { display: none; }
    .gutter { width: 285px; display: inline-block; }
---
flowchart TD
    margin["<span class='gutter'></span>"]:::blank
    classDef blank fill:none,stroke:none
    C(["<span class='sample'>factor(x*x - 1)</span><br/>Call on exprcore expressions"])
    C -->|Take each argument<br/><span class='filepath'>functions.py</span>| A(["<span class='sample'>Add(Mul(x, x), Mul(-1, 1))</span><br/>exprcore tree, as written"])
    A -->|to_sympy<br/>Build each function with its<br/>SymPy class, leaves first.<br/>SymPy evaluates as it goes<br/><span class='filepath'>conversions.py</span>| S(["<span class='sample'>x**2 - 1</span><br/>Evaluated SymPy expression"])
    S -->|sympy.factor<br/>SymPy's own function| R(["<span class='sample'>(x - 1)*(x + 1)</span><br/>SymPy result"])
    R -->|to_exprcore<br/>Copy SymPy's tree, with<br/>its arguments in order<br/><span class='filepath'>conversions.py</span>| E(["<span class='sample'>Mul(Add(1, x), Add(-1, x))</span><br/>exprcore result"])
```

- **In, with evaluation.** `to_sympy` calls SymPy's ordinary constructors, so
  `Mul(x, x)` becomes `x**2` and `Mul(-1, 1)` becomes `-1` before `factor` sees
  them. SymPy's functions expect expressions in that form.
- **Out, as returned.** `to_exprcore` runs no simplifier. SymPy prints the
  result as `(x - 1)*(x + 1)` but stores the factors and terms in the order the
  exprcore result shows.
- **Symbols.** A SymPy symbol becomes a symbol of the kind it had on the way
  in. A symbol SymPy introduces gets the kind the function around it expects.
- **No rule, no result.** An exprcore function or a SymPy class without a rule
  raises an error that names it. Nothing is dropped or approximated silently.

## Registering a kind

A kind's package states each pair once. The rules serve both directions.

```mermaid
---
config:
  flowchart:
    wrappingWidth: 300
  themeCSS: |
    .filepath { background: #e5e7eb; color: #4b5563; font: 13px monospace; padding: 1px 4px; border-radius: 3px; white-space: nowrap; }
    .node foreignObject { overflow: visible; }
    .sample { position: absolute; left: calc(50% - 630px); top: 50%; transform: translateY(-50%); width: 410px; padding: 5px 8px; border-left: 3px solid #5494cf; background: rgba(84,148,207,0.10); font: 14px/1.5 monospace; white-space: pre; text-align: left; }
    .sample + br { display: none; }
    .gutter { width: 425px; display: inline-block; }
---
flowchart TD
    margin["<span class='gutter'></span>"]:::blank
    classDef blank fill:none,stroke:none
    P(["<span class='sample'>register_function(Add, sympy.Add)<br/>register_function(Mul, sympy.Mul)<br/>register_symbols(NumberKind, sympy.Symbol)<br/>register_literal(NumberKind, int, sympy.Integer)</span><br/>Registrations in a kind's package"])
    P -->|Record each pair,<br/>for both directions<br/><span class='filepath'>registry.py</span>| T(["<span class='sample'>Add             ↔  sympy.Add<br/>Mul             ↔  sympy.Mul<br/>x : NumberKind  ↔  sympy.Symbol('x')<br/>1 : NumberKind  ↔  sympy.Integer(1)</span><br/>Rules read by to_sympy and to_exprcore"])
```

Where the two sides do not have the same shape, `register_function` takes a
pair of callables instead of a SymPy class, one for each direction.

## Dependencies

Each arrow points from a module to one it imports.

```mermaid
flowchart TD
    N["exprcore_numbers.sympy_rules<br/>and the same module in any other kind's package"] --> B["exprcore_sympy"]
    N --> K["exprcore_numbers"]
    B --> X["exprcore"]
    B --> Y["SymPy"]
    K --> X
```

`exprcore_sympy` imports no kind. A kind's package imports `exprcore_sympy`
only in the one module that registers its rules, so the package still imports
without SymPy installed.

## Proposed files

```text
extensions/
├── exprcore_sympy/
│   ├── __init__.py       # register_function, register_constant, register_symbols, register_literal
│   ├── registry.py       # The rules, looked up by function, kind and SymPy class
│   ├── conversions.py    # to_sympy and to_exprcore
│   ├── functions.py      # functions.factor(e) calls sympy.factor through the conversions
│   └── tests/            # Kinds declared in the tests, unlike numbers on purpose
└── exprcore_numbers/
    ├── sympy_rules.py    # The registrations for NumberKind
    └── tests/            # Every declared function has a rule or is listed as left out
```
