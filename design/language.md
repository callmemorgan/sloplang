# Slop language design

This is a **design proposal** with notes on what the current compiler already supports. To write a program, start with the [language guide](../GUIDE.md) or [native language card](card.md#native-compiler). The [example index](../examples/README.md) shows which files you can run, verify or parse.

| Question | Native compiler on `main` | Proposed design |
| --- | --- | --- |
| What happens if I omit an effect list? | The compiler infers effects. Write `!{}` to forbid services. | An omitted list means no effects. |
| What type does `1` have without context? | `usize`. Negative integer literals default to `i64`. | `i32` if representable. |
| What happens if I add two integers? | Arithmetic is checked at runtime with [specific exceptions](../bootstrap/README.md#runtime-checks). | Direct addition needs a proof. Fallible, wrapping and saturating operations have separate spellings. |
| Can I write a contract? | [Focus proofs](verification.md#what-focus-proves-today) check calls in a limited subset. Ordinary builds reject contracts. | Extend these guarantees to more types, effects and control flow. |

[Native features](#records-and-local-modules) · [Ownership](#ownership-without-stored-loans) · [Functional programming](#functional-programming-under-an-explicit-cost-model) · [Effects](#effects-and-totality) · [Costs](#machine-behavior-and-costs)

**Optimize the cost of a correct edit.** A short answer is a loss if the model must read a whole module or retry five times. Give functions small, stable interfaces, make the ordinary spelling predictable and keep proof obligations local. When goals conflict, preserve safety and the stated contract first, expose resource costs second, and break ties with measured token and repair costs.

## Reading a definition

The [native version](../examples/pipeline.slop) accepts an empty or nonempty slice. It checks the [`Copy` bound](card.md#generics). Focus proves [the generic contract below](../examples/contracts/generic_first.slop) for the `u16` and `u32` callers in that example. Another [version](../examples/contracts/first.slop) returns the failed index with `Result[u32,usize]`. [`std.vec.first`](../std/vec.slop) works on a whole vector or a borrowed range.

```slop
fn first[T:Copy](in xs:[T])->Option[T]
  ensures out == (if xs.len == 0 then None else Some(xs[0]))
= if xs.len == 0 then None else Some(xs[0])
```

`T:Copy` lets the function take a value out of a shared slice without taking ownership of the element. `xs.len` has type `usize`. The index is valid only on the nonempty path. A borrowed result would require a lifetime relation to the input. The core excludes such results.

The following grammar sketches the proposed syntax. The [lab grammar](../lab/scalar.lark) is executable. A file is a module. Imports name their dependencies, as in `use data.bytes.{Reader,read}`. Definitions are private unless marked `pub`. No wildcard imports, user-defined operator precedence, implicit conversions or text macros in the core.

```ebnf
file       = {import} {function | type_decl}
import     = "use" name {"." name} "." "{" name {"," name} "}"
function   = ["pub"] "fn" name [generics] "(" [params] ")" "->" type
             [effects] {"requires" logic} {"ensures" logic} ["decreases" measure]
             "=" expr
params     = group {"," group}
group      = ["in" | "mut"] name {name} ":" type
generics   = "[" binding {"," binding} "]"
binding    = name [":" bound {"+" bound}]
effects    = "!{" [label {"," label}] ["|" rowvar] "}"
label      = name | "drop" "[" type "]"
type_decl  = ["pub"] "type" name [generics] "=" (["private"] record | variant {"|" variant} | callback) ["where" logic]
callback   = ["static"] "fn" "(" [type {"," type}] ")" "->" type effects
type_args  = "[" type {"," type} "]"
call       = name [type_args] "(" [argument {"," argument}] ")"
variant    = Tag ["(" type {"," type} ")"]
record     = "{" field {"," field} "}"
field      = name ":" type
```

- **Names and layout.** ASCII identifiers, lower snake case for values and PascalCase for types and constructors. UTF-8 data in strings. `//` starts a comment. Braces delimit blocks and matches. A newline ends a complete statement in a block. Inside parentheses or brackets whitespace can wrap a line. A leading pipe continues the previous expression. Put other continuing operators at the end of the previous line. A leading `-` after a complete statement starts a new unary expression. Block indentation has no semantic role. A definition ends when its expression is complete and the next declaration or end of file is reached.
- **Local proofs.** The reserved word `prove` starts a [proof statement](verification.md#local-proof-statements) in a block. Its Boolean expression uses contract arithmetic and has no runtime effects. The reserved word `ghost` introduces a [proof snapshot](verification.md#proof-snapshots) with `ghost name = expression`.
- **Contract words.** In `ensures`, `out` is the result. In a postcondition, loop invariant or proof statement, `old(x)` reads the value at entry. Elsewhere both are ordinary names. The compiler refuses a clause that could also mean the program's own `out` or `old` and says what to rename.
- **One source form.** Format parameters as `lo hi:u32`, calls as `f(lo,hi)`, arithmetic as `lo+(hi-lo)/2` and comparisons as `lo <= hi`. Use full `requires` and `ensures`. Preserve spaces where tokens would merge. The compiler elaborates sugar to a typed core. Models can use source spans and errors without maintaining a second source dialect.
- **Evaluation.** Strict, left to right, callee before arguments. `let x = e` binds an immutable local. `let mut x = e` creates a writable local. Assignment is a statement. The last expression in a block is its value, otherwise the value is `()` of type `Unit`. Only the selected arm of `if` or `match` executes. `&&` and `||` short circuit. Comparison chains evaluate each reached operand once. No implicit truthiness, null or exceptions.
- **Binding strength**, tightest first, is calls/fields/index/postfix `?`, unary `-` and `!`, multiplicative, additive, comparisons, `&&`, `||`, pipe `|>`, then logical implication `==>` in specs. Arithmetic variants share their base operator's precedence. Binary arithmetic and pipes associate left. Implication associates right. Parenthesize a conditional used as an operand. `x |> f(a,b)` evaluates `x` once and calls `f(x,a,b)`.
- **Grouping conditions.** In `x>=1 & x<=9`, `&` works on bits and binds more tightly than a comparison, so write `x>=1 && x<=9` to combine the two checks. For two separate rules, write `(p ==> a) && (q ==> b)`. Without parentheses, the second `==>` depends on `p`, `a` and `q` together. Slop reports both mistakes as `grouping`. When the input to a pipe is a comparison or uses `&&` or `||`, wrap it in parentheses, as in `(a==b) |> f`.
- **Types.** Fixed-width `i8` through `i64`, `u8` through `u64`, target-sized `usize` and `isize`, `Bool`, `Unit`, tuples, records, sums and functions. `[T,N]` is an inline fixed array, `[T]` an unsized slice accepted by loan modes. `Vec[T]` owns capacity and elements. A target's word width and layout are part of its compilation key. Floating point needs separate IEEE rules before proof admission.
- **Inference.** All named functions, including recursive functions, give parameter modes, argument and result types, public bounds and effects. Omitted rows are empty. Check expressions against expected types and synthesize remaining local types by unification. Generalize only immutable, syntactic values with no captured loan, affine resource or mutable state. Numeric literals use the expected type or default to `i32` if representable. Resolve trait calls from the resulting types. Never infer a conversion, clone or effect to rescue an ambiguous call. Report the first unresolved type and where to annotate it.

## Records and local modules

This section and the next four describe working native Slop. Each record declaration creates a distinct type. `FileId(7)` and `ByteOffset(7)` carry the same integer and have different types. A constructor evaluates its arguments once in field order. Read a nested field with `span.start.raw`. In the native subset, you can replace a mutable copyable record as a whole or pass a field as a writable argument. Owned vector fields have mutating methods. Direct field assignment stays private to the compiler host.

[Local modules](../bootstrap/README.md#local-modules) resolve project paths from the project root and `std.*` paths from the selected standard library. A file cannot belong to both in one compilation. Within either root, two paths to the same file share its types, while separate declarations with identical names and fields remain distinct. Only explicit public names can be imported. Importing a type brings its public constructors into scope. Private helpers remain local, public signatures must use public types, and imports do not create reexports. Two modules can import each other. A name conflict is a compile error.

Write `pub type Status = private {code:u32}` to let clients read a field while keeping construction inside the defining module. `private` has this meaning only between `=` and `{`. A `private` record, generic or concrete, must have plain fields, with no owners or resource handles at any depth. Even the defining module must replace the whole value to update it. A writable argument cannot reach through a read-only field.

The [verifier](verification.md#private-record-invariants) can also check a `where` clause on a nongeneric private record. A private constructor alone makes no promise about which inputs the module accepts.

Use `pub type Store[T] = opaque {rows:Vec[T]}` when the implementation needs to own or update storage. Only the defining module can construct the record or access fields, including through a nested path or a generic helper. It may use a private type in the hidden layout. The ordinary move, loan, equality and cleanup rules still apply to the whole record. Like `private`, `opaque` has this meaning only between `=` and `{`. Focus contract proofs currently reject opaque records.

Today a field can hold an integer, `Bool`, `f64`, `Bytes`, an ordinary tagged union or another record. A record becomes an owner if any field owns storage. Forward declarations work. Recursive layouts and structural subtyping remain open.

A tagged union owns its storage if any case holds a `Vec`, `ByteVec` or another owner, even when the current case is empty. In `type Packet = Empty | Rows(Vec[usize])`, `match p` borrows the payload so you can keep using `p`, while `match move(p)` takes ownership of the rows. Matching a fresh result also transfers its payload. Cover every case. The compiler frees the active payload on exit unless you move it out.

For an owning union, `let xs=match move(p) { Rows(v)=>move(v), Empty=>Vec[usize]() }` transfers the vector to `xs`. A local match on a plain value still cannot yield an owner. Views and scoped callbacks cannot escape a match.

## Native guards, shared arms and equality

A braced `if p { ... }` is a statement. Its Boolean condition runs once. Only the selected block executes, with its usual local scope and cleanup. The optional `else` takes a block or another `if`. The old `if p then action() else ()` remains valid. Keep `if p then a else b` for a value.

Each `match` evaluates its subject once and must cover every variant exactly once. Variants without a payload can [share one arm](../GUIDE.md#compare-values-and-share-a-match-arm), as in `Offline | TimedOut => 0`. The checker counts each label separately, rejects duplicates and reports the first missing variant in declaration order. A new variant always requires a decision.

A pattern gives the whole payload a name. It has no nested patterns, so `Just(Red)` would name the payload `Red` and accept every `Just`. The compiler refuses the name of a case there, whether that case belongs to the payload's type or to any type in scope. It also refuses a name that starts with a capital letter, which could be a misspelled case or one from a type that isn't imported. The error has the code `payload_name`. A parameter, `let`, `for`, `ghost` or lambda can still reuse the name of a case, because each of them clearly declares a new name.

Focus checks the same rules in [contracts for user-defined unions](verification.md#user-defined-tagged-unions), including shared labels and active payloads.

In ordinary programs, a `match` can also [initialize a local](../GUIDE.md#bind-a-match-result) or replace the value of a writable local. An annotation or assignment target supplies the type. Otherwise the checker looks for an arm with a concrete type before defaulting literals. In the [adjustment example](../examples/adjust.slop), `Some(n) => n` gives the zero in `None => 0` the type `i16`.

An arm may end in a nested match or a block. The last expression supplies the value. An arm that exits through `return`, `break` or `continue` supplies no value. At least one arm must produce a value. The selected arm can work with owned data. The result must be an ordinary value that can leave that scope. The compiler copies that value before releasing arm locals. A [match inside an expression](../GUIDE.md#use-a-match-in-an-expression) follows the same rules.

Use a match directly in a call argument, a condition or an index. Wrap it in parentheses inside a larger arithmetic expression. If a later arm updates a local from an earlier argument, that earlier argument keeps its value. A live loan still prevents overlapping writes. If an argument could change an implicit `self`, pass the value explicitly first. An arm in a loop header cannot jump into that loop with `break` or `continue`. A skipped operand of `&&`, `||` or `if` performs no reads or writes.

For `==` and `!=`, both operands evaluate once, from left to right, and must have the same concrete type. Records compare their fields in declaration order. A union compares its tag first and then the active payload when the tags agree. Byte sequences compare by contents, including embedded zeros. Each scalar follows its own rules, including floating-point equality. A NaN field compares unequal even to itself.

The rule extends recursively to plain generic instances and `Result`, including `Result[Unit,E]`. Owners, views, callbacks and shared resource handles anywhere in the layout rule out comparison, even in inactive variants. This grants no ordering operation on records or unions.

## Native integer types and bindings

Ordinary programs support `u8`, `u16`, `u32`, `u64`, `usize`, `i8`, `i16`, `i32`, `i64` and `isize`. The last type in each family follows the target word size. A local binding may include its type after the name, as in `let mut x:i32 = -1`. Context constrains bare literals before the defaults of `usize` for positive and zero literals and `i64` for negative literals. Use an explicit call such as `u16(x)` to change the type of a value. Mixed-width arithmetic requires an explicit conversion.

The [native compiler](../bootstrap/README.md#runtime-checks) checks integer ranges and uses runtime guards. For addition, subtraction and multiplication, [choose a suffix](card.md#choose-an-overflow-policy) to return a result, wrap or saturate. The proposed proof profile below would check ordinary arithmetic before execution.

## Native generics

The [native subset](../bootstrap/README.md#generics) supports type parameters on records, unions, functions and named callback types. Type identity includes both the resolved declaration and the ordered list of concrete arguments. `Option[FileId]` and `Option[ByteOffset]` remain distinct even if they have the same layout. Generic parameters are local to their declaration and cannot themselves take type arguments. Records, tagged unions and functions can specialize on owned values, including [nested vectors](../examples/transpose.slop). A `Box[usize]` stays copyable, while a `Box[Vec[usize]]` owns its vector when `Box[T]` holds a `T`. Callbacks still require copyable payloads. The built-in `Result` accepts an owner in `Ok`.

An explicit application like `identity[u8](65)` supplies every argument. Otherwise the expected result, arguments and provider signatures guide inference. A typed argument can constrain an earlier literal. Inference does not change left-to-right evaluation or insert a conversion. An unresolved parameter requires an explicit type or a stronger context. The compiler checks a separate concrete body for each specialization it needs. Trait bounds and the full design's rules for dropping arbitrary owned values are still proposals.

## Counted loops and receivers

The native compiler implements both features below. [Counting overlapping matches](../examples/overlap.slop) uses them together.

```slop
fn count(in self:[u8],pattern:Bytes)->usize = {
  let mut hits = 0
  for i in 0..self.len {
    if starts_with(i,pattern) then { hits = hits+1 } else ()
  }
  hits
}
```

`for i in lo..hi { ... }` evaluates both `usize` bounds once from left to right before the index enters scope. It visits `lo` through `hi-1` and skips empty or reversed ranges. The immutable index cannot shadow an active binding and disappears at the closing brace. A `for` loop needs no `decreases` clause. A `while c decreases m { ... }` loop evaluates `c` first and exits if it is false. When `c` is true, the loop evaluates the `usize` measure `m` once. From the second iteration on, the new value must be strictly smaller than the previous one. The loop then runs the body and tests `c` again. A `continue` goes straight to that test.

When both caller and callee declare a first parameter named `self`, a call with exactly one fewer argument supplies the caller's `self` first. Here `starts_with(i,pattern)` means `starts_with(self,i,pattern)`. Full calls use the arguments as written. No later parameter or local may be named `self`. Types and modes must match. A writable context can be reborrowed for reading. A read-only context cannot be upgraded.

In the native subset, `contains`, `starts_with` and compiler-only context primitives opt in. A writable compiler context must be the only context parameter and requires a `Unit` result. The [scalar lab](lab.md) has neither receivers nor loops.

Spacing and indentation are style choices within the layout rules above. Check [multiple tokenizers and task success](../benchmarks/README.md) before standardizing a shorter spelling.

## Ownership without stored loans

Native code lends owners to functions with `in` or `mut` and uses `move` for explicit transfers. A [typed slice](card.md#typed-slices) borrows a range of copyable elements, and a [writable slice](card.md#writable-slices) lets a function replace them. The table below describes a broader design. See [storage and borrowing](../bootstrap/README.md#storage-and-borrowing) for the rules enforced today.

Ordinary values have one owner. Moving a value invalidates the source until reinitialized. `Copy` is restricted to plain duplicable values with no destructor or unique state. Only the compiler can establish this property. Larger structural copies must be visible in the cost report. Other duplication requires a named operation with declared effects.

| Parameter | Call | Access during call | After return |
| --- | --- | --- | --- |
| `x:T` | `f(x)` | Takes the value | Moved unless `Copy` |
| `in x:T` | `f(x)` | Shared read, no mutation through any alias | Unchanged |
| `mut x:T` | `f(mut x)` | Exclusive read and write of an initialized place | Caller sees the new valid value |

A **place** is a storage location such as a local or a record field. A loan is scoped access to a place. It cannot be stored in a record, returned as data, captured by an escaping closure or held across suspension. The caller can pass a temporary to `in` for the duration of the call. A `mut` argument needs a writable place. Argument evaluation acquires each loan as it goes. Release loans on return from the enclosing call, including error returns. The scoped producer rule below identifies that call for fused iteration. A nested reborrow suspends incompatible access through its parent.

```slop
transfer(mut pair.left,mut pair.right,3)
transfer(mut a,mut a,3)                 // reject, overlapping writes
transfer(mut xs[i],mut xs[j],3)         // reject unless disjointness is proved
```

**Scoped producers.** [The native example](../examples/stream.slop) borrows a vector through one call to [`std.stream`](../std/stream.slop). A filter must be the first argument of `try_fold`, `try_fold_at` or `collect`. The compiler resolves the consumer and passes the vector and predicate as separate arguments. No producer value is stored. Focus can show the stage as `scoped Producer[T]` and identify its consumer. A second filter in the same chain is outside this first version.

The [slice example](../examples/pipeline.slop) uses library functions with ordinary callback parameters. A [separate proof](verification.md#checked-folds-over-borrowed-slices) checks its sum and the indexed variant. A more general design could expose the following interfaces.

```slop
fn filter[T:Copy](in xs:[T],p:Fn(T)->Bool)->scoped Producer[T]
fn try_fold[T:Copy,A,E](s:scoped Producer[T],init:A,step:Fn(A,T)->Result[A,E])->Result[A,E]
```

A `scoped Producer[T]` is an intermediate in the typed call tree. It must feed a scoped parameter directly, in the same expression, by nesting or pipe. It may propagate through scoped stages, but the chain must end in a consumer with an ordinary result. It cannot be bound, stored, returned from a user function, captured or suspended. Only compiler-recognized prelude stages and consumers could declare scoped producer results or parameters under this proposal. User functions can use the pipeline but cannot declare those interfaces.

For `try_fold(filter(xs,p),z,f)`, the loan of `xs`, the predicate and its captures belong to the outer consumer's evaluation scope. Keep them live while evaluating `z` and `f` and running the loop. Prevent conflicting accesses throughout. On all exits, perform pending cleanup and release the loans. This gives the pipe its usual call expansion without constructing a record containing a reference.

Treat a path and its prefix as overlapping. Distinct record fields are disjoint. Array elements require stable indices, valid bounds and a proof of inequality. Block mutation, moves and resizing of the owner while a conflicting view lives. Reject moving a non-Copy value out through a loan. Use a swap with a replacement instead. Track initialization on every control-flow edge. A place must be initialized on every incoming path before use. Assignment evaluates the replacement before dropping an initialized old value. A consuming match moves the scrutinee and distributes its fields once. Matching through `in` borrows payloads.

Owners drop exactly once on normal and early exits unless moved, in reverse binding order. Fields drop in reverse declaration order. Drops must be total and infallible, and their effects count against the enclosing row. Operations that can fail, such as flushing a file, need explicit calls. Owning cycles via shared handles can leak. A memory-safety claim does not imply leak freedom.

Trees can own children through `Box[T]`. Graphs can use an arena owner plus checked generational handles. A handle lookup validates arena identity, slot and generation. Retire a slot before generation wrap. This buys short signatures at the cost of an indirection and sometimes a check. This design leaves out self-referential records and general borrowed return types.

## Functional programming under an explicit cost model

Native code can pass a named function or a [scoped lambda](card.md#scoped-lambdas) to [`std.option.map`](../std/option.slop) or use [`std.iter`](../std/iter.slop) to select and reduce a vector in one pass. The compiler turns `x |> f(y)` into the ordinary call `f(x,y)` before type checking. The left side is the first written argument. Implicit `self`, effects, moves, loans and short-circuiting follow the same rules as for a direct call. A bare name, a call with arguments, or an explicitly specialized name such as `keep[usize]` can follow the pipe. A trailing `?` applies to the result of that step. Wrap the pipeline in parentheses before applying arithmetic or a comparison.

The [working report](../examples/report.slop) uses named callbacks. [A second version](../examples/threshold.slop) captures an immutable duration threshold in a lambda. The compiler checks the body as a separate function with its own effects, return paths and cleanup. Copies of immutable values can travel through a chain of calls. A callback cannot escape that chain. [Focus](../tools/focus.md#inspect-callback-effects) can show which values a lambda captures.

The following sketch explores a callback that can consume its captures.

```slop
type Option[T] = None | Some(T)
type Result[T,E] = Ok(T) | Err(E)

fn map_option[A,B](x:Option[A],f:Once(A)->B)->Option[B]
= match x {
  None => None,
  Some(a) => Some(f(a))
}
```

The [meter sketch](../examples/meter.slop) assumes a proposed set of standard operations. `min` and `max` select the lesser and greater integer, `Overflow` is the checked arithmetic error and `is_err` tests a result's tag.

Generic parameters use commas. Adjacent value parameters can share a type. Matches cover every constructor, with a diagnostic for a missing or unreachable case. Pattern guards cannot establish coverage on their own. Record updates consume the old value and move unchanged fields. The [native equality rules](#native-guards-shared-arms-and-equality) cover plain values. User-defined ordering and trait instances remain proposals. Logical equality on modeled values denotes equality of mathematical representations.

- **Functions.** Lambdas such as `|acc x| acc +? x` infer parameter types from the call. `Fn` is callable repeatedly with shared access to its environment, `FnMut` requires exclusive access, and `Once` can consume captures. A closure that captures by loan is confined to its scope and may flow only to a parameter whose interface guarantees no escape. A function-typed parameter such as `f:Once(A)->B` or `f:Fn(A)->B` is scoped by default. A stored callback requires an owned concrete type or an explicit owned trait object. Use `move |x| ...` to take ownership of captures. Repeated calls cannot consume the same affine capture. Fixed arity avoids implicit closure construction. Write partial application explicitly as `|x| f(a,x)`. Functions compose through pipes or ordinary higher-order functions.
- **Type classes.** A trait declares methods and associated types. Permit one coherent implementation per trait and type tuple, defined with the trait or the principal type. No overlapping instances or specialization by import order. A derived instance expands to ordinary checked code. A law, such as associativity, can guide optimization only after proof for the particular instance. Checked machine addition is not a total monoid operation.
- **Iteration.** The [pipeline example](../examples/pipeline.slop) uses a scoped producer. `filter` reads each element in order and invokes its downstream consumer only for hits. `try_fold` threads one accumulator and stops on `Err`. The scoped producer rule above lets the compiler lower the chain to one loop. Consuming iteration moves elements. `collect` explicitly allocates. Generic fusion must preserve short circuiting, order, drops and effects.
- **Laziness.** Evaluation stays strict. Explicit thunks give call-by-name. A library `Lazy[T]` owns a suspended computation and memoizes on exclusive force, with storage and forcing effects in its API. An owned stream carries state and a step function. Infinite streams require a finite consumer or a divergence effect. No automatic heap allocation for closures or implicit global sharing.
- **Computation expressions.** `?` on `Result[T,E]` matches `Ok(x)` to `x` and returns `Err(e)` immediately on failure, with the same error type. It performs normal cleanup. `Option` works analogously in an `Option` function. No silent error conversion. More general `do` builders based on `bind` and `pure`, higher-kinded trait parameters, active patterns, GADTs and rank-N polymorphism are extensions to evaluate after the first core. They must elaborate to the same ownership and effect checks.
- **Units.** A proposed library-facing type extension tracks compile-time dimensions, for example `u32[m]` and `u32[s]`. Addition requires equal dimensions. Multiplication combines dimensions. Conversion scales are explicit and overflow checked. Erase dimensions before code generation.

## Effects and totality

```slop
fn each[T,e](in xs:[T],f:Fn(in T)->Unit !{|e})->Unit !{|e}
```

The [native compiler](card.md#effects-and-storage) infers effects when you omit the list. A callback type has a fixed upper bound. When a helper might invoke a callback, Slop uses the specific provider's effects at each call, including through forwarding.

The proposed interface above goes further by naming the effect-row variable `e`. In this proposal an omitted row forbids ambient effects. An abstract callback type bounds both invocation and destruction effects. For example, the callback in `map_option` must be pure to drop even on the `None` path. Generic code that drops an unconstrained `T` must propagate its drop effects or require an effect-free drop. In an effect row, `drop[T]` expands to the union of effects from destroying a value of `T`. For example, `fn discard[T](x:T)->Unit !{drop[T]} = ()` exposes the cost of the implicit drop. `!{io,alloc}` permits these two effects. A pure expression has an empty ambient row **and** no externally visible write or other state capability. Exclusive `mut` parameters are a separate write set. Local mutation that cannot escape may implement a pure result.

A row is an upper bound on observable operations, including implicit drops and callback invocations. `alloc` covers heap allocation, `io` external interaction, `sync` synchronization, `suspend` yielding a task, `diverge` possible nontermination and `foreign` unverified calls. An effect does not grant access to a resource. Pass an explicit handle as well. Allocation failure and domain failures are typed results. No implicit unwind. By default a loop needs a variant, and a recursive component needs a well-founded descent proof. Otherwise expose `diverge`. Effectful functions can call verified kernels. A partial or external computation cannot supply a logical fact just by returning a value.

A proposed async library lowers tasks to owned state machines. Spawn transfers owned `Send` captures. A value is `Send` only if ownership can safely cross threads, and `Sync` only if simultaneous shared access is safe. Safe code cannot declare arbitrary types `Send` or `Sync`. Derive them structurally or require an audited primitive. No unsynchronized shared writes. Shared state requires audited synchronization primitives with the `sync` effect. Reading a shared handle leaves its value unchanged but its external state is not a stable logical value. Reject suspension with a live scoped loan. Cancellation drops initialized fields exactly once. Locks, atomics and shared mutable handles sit outside the first proof fragment.

## Machine behavior and costs

These rules apply to the proposed verified language. [Native arithmetic](#native-integer-types-and-bindings) and [the scalar lab](lab.md) have separate behavior today.

| Operation | Meaning | Required evidence or cost |
| --- | --- | --- |
| `a+b`, `a-b`, `a*b` | Exact machine result | Prove every intermediate fits |
| `a +? b` | `Result[T,Overflow]` | Detect overflow, return a tag |
| `a +% b`, `a +\| b` | Wrap modulo the width, or saturate | Explicit arithmetic semantics |
| `a/b`, `a%b` | Truncate toward zero, remainder has dividend sign | Prove nonzero divisor and representable quotient |
| `a & b`, `a \| b`, `a ^ b`, `~a` | Two's complement bits | No proof rules yet |
| `a << n`, `a >> n` | Drop bits past the top, or copy the sign down | Prove the count is less than the width |
| `xs[i]`, `get(xs,i)` | Direct access, or optional access | Prove bounds, or branch at runtime |
| `Box`, `Vec`, shared handles | Explicit storage policies | Allocation, capacity and retain/release appear in the interface or cost report |

Overflow modes extend to subtraction and multiplication. Guard uncertain division before evaluating it. For unsigned values, `if d == 0 then None else Some(n/d)` makes failure explicit. Signed division also needs to exclude the minimum value divided by `-1`. No build mode silently changes arithmetic. An unproved direct operation is a compile error, including when the solver runs out of budget. An explicit fallible operation can omit its runtime check only when a proof establishes success, preserving the declared result type. Narrowing is a checked conversion or a proof. `usize` follows the target. Machine operations in the automatic proof profile must have supported semantics in the solver.

Lower typed code to explicit moves, loans, matches, control flow and drops, then to specialized native code. Default to unboxed values, static dispatch and monomorphization. Type erasure removes ghost values and dimensions. `dyn` requests an indirect call. A boxed closure requests storage. No mandatory garbage collector, task runtime or implicit collection between pipeline stages. A stable foreign layout requires an explicit representation. A raw pointer dereference or imported function belongs in an audited boundary with a validity, ownership and effect contract.

A proposed cost report lists allocation sites, indirect calls, explicit runtime checks, copied bytes where statically known, and unknowns per specialization. A row excluding allocation is a compile-time constraint. Inlining, vectorization, exact stack size, instruction count and speed depend on the target. Specialization can increase build time and binary size. Measure these alongside throughput before adding automatic specialization heuristics.

## Beyond the first core

The broader functional layer has to earn its place by lowering to checkable code. These sketches reserve no syntax yet.

**Haskell-style abstraction.** Represent a unary type constructor as a parameter of kind `Type -> Type`, for example `F[_]`. A mapping trait can offer `map(F[A],Fn(A)->B)->F[B]` for owned containers, with effects bounded separately for the instance, callback and drops. A container with at most one element can additionally accept a consuming `Once` callback. A general list cannot promise this. Prove identity and composition for pure, total maps before fusing two passes. An effectful map can change observable order when fused.

**F#-style builders.** A builder declares its bind and return operations. For a one-shot builder the line `let! x = v` followed by `rest` expands to `bind(v,|x| rest)`. A builder that can resume multiple times must require a reusable closure and cannot capture an affine resource by move and then consume it on every resumption. The standard result builder can compile directly to the same branch as `?`.

**Active patterns and indexed data.** A partial recognizer is a named, total, pure function from a shared input to an owned `Option[T]`. Matching invokes it once at its position in source order. It cannot establish exhaustiveness without a checked coverage argument. An indexed constructor may later bring equality facts into one match arm, such as a nonempty vector's positive length. Keep those equalities local to that arm and require explicit result types where they would escape.

**Tail calls.** A direct self tail call can lower to an explicit loop after evaluating the new arguments and completing required cleanup. A future guaranteed tail-call annotation must reject pending drops, outstanding loans and incompatible calling conventions. Keep stack use visible for ordinary recursion.
