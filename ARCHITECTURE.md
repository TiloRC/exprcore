# Architecture

## Features and what each needs

An arrow points from a feature to a feature it needs. Blue is implemented in Rust, in the compiled core. A dashed arrow is one that issue 182 does not draw.

```mermaid
flowchart TD
    subgraph asm["exprcore.assumptions"]
        ctx["Context, CExpr<br/>map, extend"]
    end
    subgraph inf["exprcore.inference"]
        eng["Lookup, BackwardChaining<br/>implies"]
    end
    subgraph ess["exprcore.essentials"]
        reg["registration<br/>register, registration_handler<br/>declare_function_attribute"]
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
        app --> ex & sig
        fn --> sig & ex
        lc --> ex & lits
        ex & sig & lits --> kinds
    end
    vals --> bk & lc
    bk --> kinds
    ctx --> ex & bk
    ctx -.-> app
    eng -.-> ex
    app -.-> lits
    reg --> fn & ex
    ops --> app & mac
    ops -.-> pv
    pv --> app & lc
    lam --> app & fn
    mac --> app
    classDef native fill:#dbeafe,stroke:#2563eb,color:#172554
    class app,fn,sig,lc,lits,ex,kinds,ops,pv,mac,eng native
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
| `Context`, `CExpr` | `exprcore.assumptions` | `_context.py` | public names, and `_register_argument_type` for `f(ctx(x))`. An operator on a `CExpr` is the operator of its expressions, so it needs `syntax` loaded by someone else |
| Inference engines | `exprcore.inference` | the crate `exprcore/inference/src`, `inference.rs` | `_Lookup`, `_BackwardChaining`, `_Implication` |
| Registration | `exprcore.essentials.registration` | `registration.py`, attributes in `declared.rs` | `_set_function_attribute`, `_is_function_declaration` |
| Operators | `exprcore.essentials.syntax` | `operators.rs` | `_set_operator` |
| Plain values | `exprcore.essentials.syntax` | `plain_values.rs` | `_accept_plain_values`, `_accepts_plain_values` |
| `Lambda` | `exprcore.essentials.functions` | `functions.py` | public names |
| Function macros | `exprcore.essentials.functions` | `macros.rs` | `_declare_function_macro`, `_FunctionMacro` |

## Above the essentials

Each row imports the core as well. No layer imports from `exprcore.essentials` itself, only from a submodule.

| Package | Imports |
| --- | --- |
| `exprcore.assumptions` | `booleans` |
| `exprcore.inference` | |
| `exprcore.definedness` | `booleans`, `functions`, `registration` |
| `exprcore.evaluating` | `registration` |
| `exprcore.rewriting` | `booleans`, `functions`, `registration`, `syntax`, `exprcore.definedness` |
| `exprcore.normalising` | `functions`, `registration`, `exprcore.rewriting` |
| `exprcore_logic` | any of the above |
| `exprcore_numbers` | any of the above, `exprcore_logic` |
| `exprcore_matrices` | any of the above, `exprcore_logic`, `exprcore_numbers` |

`tests/test_package_dependencies.py` checks what each package imports and which private names of the core it uses.

## The Rust modules of the compiled core

A thin arrow points from a module to a module it imports. An import that follows from drawn arrows is left out, and so is `support.rs`, which every module may use. A dashed arrow is one that issue 182 does not draw. A thick arrow is a hook and not an import: the module it points to declares the hook, `lib.rs` fills it with a function of the module it starts from, and the module it points to does not import that one.

```mermaid
flowchart TD
    subgraph s["Native part of essentials.syntax"]
        operators["operators"]
        plain_values["plain_values"]
    end
    subgraph f["Native part of essentials.functions"]
        macros["macros"]
    end
    subgraph i["Native part of exprcore.inference"]
        inference["inference"]
    end
    crate["the crate in exprcore/inference<br/>imports nothing"]
    subgraph c["exprcore.core"]
        application["application"]
        declared["declared"]
        literal_constants["literal_constants"]
        order["order"]
        repr["repr"]
        expr["expr"]
        literals["literals"]
        kinds["kinds<br/>with signatures"]
        application & declared & literal_constants --> expr
        literal_constants --> literals
        expr & literals --> kinds
        application -.->|error hint| literals
        order & repr -.-> expr
        order -.->|sort keys| literals
        repr -.->|printers| literals
    end
    operators --> macros
    macros --> application
    plain_values --> literal_constants
    operators -.->|accepted kinds| plain_values
    inference -.-> application & crate
    operators ==>|hook for inequalities| expr
    plain_values ==>|hook for conversion| application
    classDef added fill:#fef3c7,stroke:#d97706,color:#78350f
    class order,repr,inference,crate added
```

Yellow is a module with no box in issue 182.

## Methods a module adds to a class of another

Each is compiled in the module of the feature it belongs to, so `expr.rs` and `kinds.rs` import none of these modules.

| Module | Class | Methods |
| --- | --- | --- |
| `literals` | `Kind` | `K(value)`, `K.literals` |
| `literal_constants` | `Expr` | `e.head`, `e.literal` |
| `declared` | `Expr` | `f.names`, `f.params`, attributes by name and their listing in `dir(e)` |
| `application` | `Expr` | `f(x)` |
| `repr` | `Expr` | `repr(e)` |
| `operators` | `Expr` | `+`, `-`, `*`, `/`, `**`, unary `-` |

`tests/test_core_structure.py` checks the imports between the modules and the methods of this table.
