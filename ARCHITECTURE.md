# Architecture

## Features and what each needs

An arrow points from a feature to a feature it needs. Blue is implemented in Rust, in the compiled core. A dashed arrow is one that issue 182 does not draw.

```mermaid
flowchart TD
    subgraph ess["exprcore.essentials"]
        reg["registration<br/>register, registration_handler<br/>declare_function_attribute"]
        ctx["context<br/>Context, CExpr<br/>map, extend"]
        subgraph bools["booleans"]
            vals["true, false<br/>bool literal"]
            bk["BoolKind"]
        end
        subgraph syn["syntax"]
            ops["Operators<br/>set_operator"]
            pv["Plain values<br/>accept_plain_values"]
        end
        subgraph funcs["functions"]
            lam["Lambda<br/>is_lambda"]
            mac["Function macros<br/>declare_function_macro"]
        end
    end
    subgraph core["exprcore.core"]
        app["Function application"]
        fn["Declared functions and constants<br/>declare_function, declare_constant"]
        sig["FunctionKind<br/>Signatures"]
        lc["Literal constants<br/>literal_constant"]
        lits["Literal<br/>declare_literal"]
        ex["Expr, symbol<br/>Equality and hashing"]
        kinds["Kinds and kind families<br/>declare_kind"]
        app --> ex
        app --> sig
        fn --> sig
        fn --> ex
        sig --> kinds
        lc --> ex
        lc --> lits
        lits --> kinds
        ex --> kinds
    end
    vals --> bk
    vals --> lc
    bk --> kinds
    ctx --> ex
    ctx --> bk
    ctx -.-> app
    reg --> fn
    reg --> ex
    ops --> app
    ops --> mac
    ops --> pv
    pv --> app
    pv --> lc
    lam --> app
    lam --> fn
    mac --> app
    mac --> fn
    classDef native fill:#dbeafe,stroke:#2563eb,color:#172554
    class app,fn,sig,lc,lits,ex,kinds,ops,pv,mac native
```

## Where each feature lives

A name with a leading underscore is a private name of `exprcore.core` that exists for the one module listed.

| Feature | Imported from | Implemented in | Reaches the core through |
| --- | --- | --- | --- |
| Kinds, kind families, function kinds | `exprcore.core` | `kinds.rs` | |
| Literals and their declarations | `exprcore.core` | `literals.rs` | |
| `Expr`, symbols, equality, hashing | `exprcore.core` | `expr.rs` | |
| Literal constants | `exprcore.core` | `literal_constants.rs` | |
| Declared functions and constants | `exprcore.core` | `declared.rs` | |
| Function application | `f(x)` | `application.rs` | |
| Ordering of expressions | no public name | `order.rs` | |
| `repr` | `repr(e)` | `repr.rs` | |
| Booleans | `exprcore.essentials.booleans` | `booleans.py` | public names |
| `Context`, `CExpr` | `exprcore.essentials.context` | `context.py` | public names, and `_register_argument_type` for `f(ctx(x))` |
| Registration | `exprcore.essentials.registration` | `registration.py`, attributes in `declared.rs` | `_set_function_attribute`, `_is_function_declaration` |
| Operators | `exprcore.essentials.syntax` | `operators.rs` | `_set_operator` |
| Plain values | `exprcore.essentials.syntax` | `plain_values.rs` | `_accept_plain_values`, `_accepts_plain_values` |
| `Lambda` | `exprcore.essentials.functions` | `functions.py` | public names |
| Function macros | `exprcore.essentials.functions` | `macros.rs` | `_declare_function_macro`, `_FunctionMacro` |

## Above the essentials

Each row imports the core as well. No layer imports from `exprcore.essentials` itself, only from a submodule.

| Package | Imports |
| --- | --- |
| `exprcore.assumptions` | `booleans`, `functions`, `registration` |
| `exprcore.rewriting` | `booleans`, `functions`, `registration`, `syntax`, `exprcore.assumptions` |
| `exprcore.normalising` | `functions`, `registration`, `exprcore.rewriting` |
| `exprcore_logic`, `exprcore_numbers`, `exprcore_matrices` | any of the above |

`tests/test_package_dependencies.py` checks what each package imports and which private names of the core it uses.

## The Rust modules of the compiled core

An arrow points from a module to a module it imports. An import that follows from two drawn arrows is left out, and so is `support.rs`, which every module may use. A dashed arrow is one that issue 182 does not draw. A hook is declared by the module the arrow points to and filled in `lib.rs`, so the lower module imports nothing.

```mermaid
flowchart TD
    subgraph s["Native part of essentials.syntax"]
        operators["operators"]
        plain_values["plain_values"]
    end
    subgraph f["Native part of essentials.functions"]
        macros["macros"]
    end
    subgraph c["exprcore.core"]
        application["application"]
        declared["declared"]
        literal_constants["literal_constants"]
        order["order"]
        repr["repr"]
        expr["expr"]
        literals["literals"]
        kinds["kinds<br/>with signatures"]
        application --> expr
        declared --> expr
        literal_constants --> expr
        literal_constants --> literals
        expr --> kinds
        literals --> kinds
        application -.->|error hint| literals
        order -.-> expr
        order -.->|sort keys| literals
        repr -.-> expr
        repr -.->|printers| literals
    end
    operators --> macros
    macros --> application
    plain_values --> literal_constants
    operators -.->|accepted kinds| plain_values
    operators -.->|hook for inequalities| expr
    plain_values -.->|hook for conversion| application
    classDef added fill:#fef3c7,stroke:#d97706,color:#78350f
    class order,repr added
```

Yellow is a module with no box in issue 182.

## Methods a module adds to a class of another

Each is compiled in the module of the feature it belongs to, so `expr.rs` and `kinds.rs` import none of these modules.

| Module | Class | Methods |
| --- | --- | --- |
| `literals` | `Kind` | `K(value)`, `K.literals` |
| `literal_constants` | `Expr` | `e.head` of a literal constant, `e.literal` |
| `declared` | `Expr` | `f.names`, `f.params`, attributes by name |
| `application` | `Expr` | `f(x)` |
| `repr` | `Expr` | `repr(e)` |
| `operators` | `Expr` | `+`, `-`, `*`, `/`, `**`, unary `-` |

`tests/test_core_structure.py` checks the imports between the modules and the methods of this table.
