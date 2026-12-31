# The proof kernel

A saved proof is a file from anywhere. Slop trusts none of it. It rebuilds every question from the source. A small checker then reads the file's evidence and decides whether it settles the question. That checker is the proof kernel. It checks source proofs for `slop check`, `slop build` and `slop verify`. The much larger code that builds the questions [isn't part of it](#what-it-leaves-to-others).

For supported units, `slop check FILE --proof CERT` uses `slopc` and `build/slop-verify` to rebuild the questions and check the answers without Python or Z3. For certified WebAssembly libraries that carry optional `slop-wasm-code-1` code evidence inside `slop.evidence`, `slop verify LIB.wasm` (with optional `--component` pins) also runs through `slopc` and `build/slop-verify --verify-bundle` without Python, Z3, or Zig. Lean proves the rules of a separate checker. The native binary, both source encoders, the WebAssembly instruction executor, and the proof-composition rules remain trusted.

This page walks through each rule and explains why it holds. The reference kernel lives in six Python files under `lab/`. A standalone native Slop implementation in [tools/native_kernel/](../tools/native_kernel/main.slop) compiles offline to `build/slop-verify` and follows the same rules and numbering without Python. The rules also have a [machine-checked proof in Lean](../proofs/kernel/README.md) for a third checker that follows them rule by rule. The [table near the end](#every-rule-and-its-theorem) lists the Python function and Lean theorem for each rule.

1. [What the kernel promises](#what-the-kernel-promises)
2. [What it leaves to others](#what-it-leaves-to-others)
3. [The certificate file](#the-certificate-file)
4. [Questions](#questions)
5. [Which rules a question gets](#which-rules-a-question-gets)
6. [Witnesses for scalars](#witnesses-for-scalars)
7. [Rows](#rows)
8. [From nodes to clauses](#from-nodes-to-clauses)
9. [Products and derived bounds](#products-and-derived-bounds)
10. [Division by a variable](#division-by-a-variable)
11. [Refutations](#refutations)
12. [Array reads](#array-reads)
13. [Ranges and computed arrays](#ranges-and-computed-arrays)
14. [Byte counts](#byte-counts)
15. [Rules for linked code](#rules-for-linked-code)
16. [Every rule and its theorem](#every-rule-and-its-theorem)
17. [Where soundness is not obvious](#where-soundness-is-not-obvious)
18. [How to change a rule](#how-to-change-a-rule)

## What the kernel promises

A **question** is a closed list of facts about unknown integers, Booleans and integer arrays. The source checker asks whether some assignment makes all of them true. To prove a claim, it asks about the known facts together with the claim's negation. The certificate adds one piece of **evidence** for each question.

- **Refutation.** If the kernel accepts it, no assignment makes the question true.
- **Witness.** If the kernel accepts it, some assignment makes the question true.

A rejection proves nothing in either case. It stops the build.

Some divisions have no defined value, such as `x/0`. Take any three functions `div0`, `mod0` and `quot0` on pairs of integers and use them wherever a division is undefined. Both promises hold for every such choice. A refutation covers all choices at once. A witness says that each choice has an assignment, and that assignment may depend on the choice. For `a[x/0+1] = 5 and a[x/0+2] = 6` the kernel accepts a witness, but which array works depends on the value of `x/0`.

The kernel does not prove that a program avoids undefined divisions. The source checker asks for that separately.

### Why a refutation can be trusted

Take any assignment `M` that makes the question true. The kernel invents extra unknowns: an integer for each product, quotient and conditional, a Boolean for each inequality and conjunction and a few more for ranges and counts. Give each of them the value that its definition has under `M`. Call the result the **extension** of `M`.

> **Main lemma.** If `M` makes the question true, its extension makes every clause true. Whenever a case of a case split fits the extension, every row that the kernel derives in that case is also true under the extension.

A finished refutation shows that no assignment can do that. So `M` cannot exist. Every rule below only has to preserve the main lemma. Three things follow.

- The kernel may always leave out a clause or a row. It may never invent one.
- The extension depends only on the question. Evidence can choose *which* rule to apply. It can never supply a formula.
- Some clauses hold because the question is true and not by definition. They must never be used for another question.

## What it leaves to others

| Part | Role |
| --- | --- |
| `slopc` and the C toolchain | **Trusted.** The compiler resolves and types the sources and checks package locks. The C toolchain builds both the compiler and the verifier. |
| Source rules and runtime models in [Slop](../tools/native_kernel/encode.slop) or [Python](../lab/contracts.py) | **Trusted** on whichever path uses them. They choose the questions, translate runtime helpers into arithmetic, and decide which answers prove a claim. |
| [Native encoder](../tools/native_kernel/terms.slop) and [Python encoder](../lab/replay_terms.py) | **Trusted** on their respective paths to turn facts into nodes in the right order. |
| [Native verifier](../tools/native_kernel/main.slop) (`build/slop-verify`) | **Trusted.** It checks certificate and bundle formats and limits, matches units and questions, replays source proofs, unpacks carried sources and locked packages, validates component graphs, and checks every witness and refutation. |
| WebAssembly instruction model and proof-composition rules in [Slop](../tools/native_kernel/wasm_exec.slop) or [Python](../lab/wasm_code_cert.py) | **Trusted** on whichever path verifies linked WebAssembly code. They decode the closed Wasm profile, rewrite machine words as integers, follow instructions and loop bounds, and apply three proof-composition rules outside Lean (`cut` to reuse a proved lemma as a fact, `open` to prove a universal claim for a fresh index, and `free` to abstract a subterm outside binders as an unknown). |
| Python and its standard library | **Trusted** for the Python source rules, encoding, and replay. That covers fallback cases (legacy certified bundles without `slop-wasm-code-1` code evidence, or `slop verify` with `--expect`, `--json`, `--max-seconds`, or `--max-memory`), fresh proof generation with Z3 or `--no-z3`, file and worker effect contracts, and separate checks of native executables, native libraries, and uncertified Wasm modules. |
| **The Python kernel:** [integer](../lab/integer_kernel.py), [product](../lab/product_kernel.py), [division](../lab/division_kernel.py), [slices](../lab/slice_terms.py), [ranges](../lab/range_kernel.py) and [counts](../lab/count_kernel.py) | **Trusted** in the default Python replay path. This page. About 1,600 lines with comments. |
| The search in `integer_search.py`, `local_ranges.py`, `range_search.py`, `wasm_code_cert.py` and others | **Never trusted.** It proposes evidence. |
| The certificate file and optional `code_certificate` (`slop-wasm-code-1`) | **Never trusted.** |

Everything the search proposes goes back through the kernel, which rebuilds its tables from the question.

The native encoder rebuilds all 2,079 questions across the 52 saved proofs from the checked units that `slopc` exports with `--proof-unit` or `--proof-library`. `build/slop-verify --encode-unit UNIT` prints the descriptor and questions, and `--verify-unit UNIT CERT` rebuilds them and checks the certificate directly. For certified WebAssembly libraries, `slop wasm --certified` embeds optional untrusted `slop-wasm-code-1` code evidence in the `code_certificate` field of `slop.evidence`. `build/slop-verify --verify-bundle` checks carried sources, locked packages, component DAGs, and linked WebAssembly instructions with no search and without Python, Z3, or Zig. Always export fresh compiler output from the sources you plan to check, because the verifier trusts `slopc`'s resolved tree and its link to the source bytes.

Because `slop.evidence` rejects unknown fields, older versions of Slop (`<= 0.5.1`) reject new certified libraries that carry `code_certificate`. Current Slop still accepts older certified libraries without `code_certificate` by falling back to the Python verifier.

The runtime models assume the reviewed helpers and successful operations such as allocation and output, and the standalone verifier does not inspect the C headers. The [parity tests](../tools/test_native_kernel.py) compare the native questions with Python's and send the same questions and evidence to the pinned Lean checker when it is built.

## The certificate file

The file is one JSON object in UTF-8 of at most 8 MiB.

```text
{"unit": {...}, "questions": [ROW, ...]}
ROW = {"question": HEX, "witness": EVIDENCE} or {"question": HEX, "refutation": EVIDENCE}
```

- Other keys are errors. So are repeated keys and numbers that are not integers.
- There are 1 to 8,192 rows. Row `n` answers question `n`. The replay counts its own questions and rejects a file with too few or too many rows.
- `unit` must equal the description that the replay works out itself: the format, the target, the word size, the entry function and the SHA-256 of every source file in import order.
- When `slop.packages` is present, the descriptor also binds every package digest and the module IDs in import order. Even an unimported source file inside a locked package can change its digest.
- `question` is the SHA-256 of the question and its place in the source, as compact JSON. It gives early and clear errors. Soundness does not depend on it, because the kernel looks at the nodes that the replay built.

All rows share a work budget of 20,000,000 units. No number may have more than 2,048 bits. These limits and the ones below only make the kernel reject more.

## Questions

A question is a list of **nodes**. Each node is an operator with arguments. A child is the position of an earlier node. The last node is the question itself.

There are three types. `Int` means all mathematical integers, without a width and without wrapping. `Bool` is true or false. `Array` is a function from all integers to integers. Lengths and byte ranges are separate facts.

In this table `a` and `b` are integer children, `p` and `q` are Boolean children and `s` and `t` are array children. `n` and `v` are literals.

| Node | Type | Meaning |
| --- | --- | --- |
| `["int",n]`, `["bool",v]` | Int, Bool | A literal. |
| `["Int",name]`, `["Bool",name]` | Int, Bool | An unknown. Only one node may have this name and operator. |
| `["and",p,...]`, `["or",p,...]` | Bool | Any number of children. An empty `and` is true. An empty `or` is false. |
| `["not",p]`, `["=>",p,q]` | Bool | Negation and implication. |
| `["if",p,x,y]` | type of `x` | `x` if `p` holds, otherwise `y`. Both are Int or both are Bool. |
| `["=",x,y]`, `["!=",x,y]` | Bool | Two Ints or two Bools. Arrays are never compared. |
| `["<=",a,b]`, `["<",a,b]`, `[">=",a,b]`, `[">",a,b]` | Bool | Order on integers. |
| `["neg",a]`, `["+",a,b]`, `["-",a,b]`, `["*",a,b]` | Int | Exact integer arithmetic. |
| `["div",a,b]`, `["mod",a,b]` | Int | Division rounded down and its remainder. Defined only for `b > 0`. |
| `["quot",a,b]` | Int | Division rounded toward zero. Defined only for `b != 0`. |
| `["read",name,a]` | Int | Cell `a` of the unknown array `name`. |
| `["array",name]` | Array | The same unknown array as a whole. |
| `["fill",a]` | Array | `a` in every cell. |
| `["store",s,a,b]` | Array | `s` with `b` in cell `a`. |
| `["array_if",p,s,t]` | Array | `s` if `p` holds, otherwise `t`. |
| `["lambda",a]` | Array | Cell `i` is the value of `a`, where `["bound",0]` stands for `i`. |
| `["select",s,a]` | Int | Cell `a` of an array expression. |
| `["prefix",s,b,a]` | Int | How many cells of `s` before position `a` hold `b`. |
| `["forall",p]` | Bool | `p` holds for every integer `i`, where `["bound",0]` stands for `i`. |
| `["bound",k]` | Int | The index of the `k`th enclosing `forall` or `lambda`, counted outward from 0. |

`prefix(s,b,e)` counts the `i` with `0 <= i < e` and `s[i] = b`. For a negative `e` it is **minus** the number of `i` with `e <= i < 0` and `s[i] = b`. So `prefix(s,b,e2) - prefix(s,b,e1)` counts the matches in `[e1,e2)` on either side of zero.

The source language has more words. The encoder expands them. For example, `all(lo,hi,|i| P)` becomes `forall i. (lo <= i and i < hi) => P`, and `s[i]` on a slice becomes a read at the slice's start plus `i`.

The numbering is part of the format. The encoder joins all facts with one `and`, visits children from left to right and gives equal nodes one number. Certificates name ground nodes, atoms, variables, clauses and rows by number, and all of those follow from the nodes.

### The shape of a question

`well_formed` in `integer_kernel.py` checks every question before any evidence is used. It requires 1 to 4,096 nodes, known operators, children that appear earlier and have the right types, one node for each unknown, no `bound` outside its binder and a Boolean at the end. Without it, the witness `[0,1]` would prove `a < a` for two nodes named `a`, and `[]` would prove `true < 2`, because Python treats `True` as 1.

The kernel derives other questions from a checked one, for example one without array reads. It marks them as a `Question` and does not check them again.

## Which rules a question gets

The replay picks the rules from the program and never from the file.

| Checker | Questions | Refutation | Witness |
| --- | --- | --- | --- |
| `scalar` | Integers and Booleans | Clauses at level `source` | [Evaluate it](#witnesses-for-scalars) |
| `slices` | Also reads from typed slices | [Remove the reads](#array-reads), then as above | The same |
| `ranges` | Quantifiers, bytes, vectors, output, counts or parallel folds | [Ground nodes](#ranges-and-computed-arrays), then as above | [Refute the opposite](#witnesses-with-ranges) |
| `model` | Claims about a runtime model | Clauses at level `model` | Evaluate it |
| `operand` | One operand of a linked instruction | Remove the reads, then level `linear` | None |
| `linked` | Other claims about linked code | Remove the reads, then level `instruction` | None |

`linear`, `model`, `source` and `instruction` are four levels of one clause builder. Each adds rules to the one before. Saved proofs use only the first four checkers. Checks of linked code use the last two, or `ranges` for a claim with a range. The checks of a program's exit status can also use `scalar`, for refutations and for witnesses. All of them build and check their evidence in memory.

## Witnesses for scalars

The evidence is a list with one value for each `Int` and `Bool` node in order. The kernel evaluates every node. An undefined division has the value **undefined**. That spreads through every operator, except where the other inputs settle the answer.

- A false child decides `and`. A true child decides `or`.
- A false premise or a true conclusion decides `=>`.
- `if` with a defined test takes the chosen arm.

The kernel accepts only if the last node is true. Both false and undefined are rejected.

> **Why.** A node that gets a value has that value for every choice of `div0`, `mod0` and `quot0`, because an undefined child is ignored only when no value of it could change the result.

## Rows

Variables are numbered from 1. A **form** is a sum of variables with coefficients and a constant. A **row** is a form with the meaning `form <= 0`.

| Function | What it does | Why it is right |
| --- | --- | --- |
| `normalize` | Divide by the greatest common divisor `g` of the coefficients. Round the constant `c` up to `ceil(c/g)`. | For an integer `x`, `g*x + c <= 0` exactly when `x + ceil(c/g) <= 0`. |
| `opposite` | `1 - form` | For an integer `f`, `f > 0` exactly when `1 - f <= 0`. |
| `eliminate` | Scale two rows by positive integers so that one variable cancels, then add them. | A sum of nonnegative multiples of true rows is true. |
| `impossible` | The form is a positive constant. | `c <= 0` is false for `c > 0`. |

The multipliers must be positive, because a negative one would turn the inequality around.

## From nodes to clauses

An **atom** stands for a truth value. A **literal** is a signed number: `+k` says that atom `k` is true and `-k` says that it is false. Atom 1 is always true. A **clause** is a list of literals of which at least one holds.

`Problem` turns every node into a literal or a form, in node order. It fills a list of clauses that starts with `(1)`, and a map from atoms to rows. Such an atom is true exactly when its row holds.

| Node | Result | New clauses |
| --- | --- | --- |
| `int`, `bool` | A constant form, or literal `1` or `-1` | |
| `Int`, `Bool` | A new variable or a new atom | |
| `not p` | `-p` | |
| `and` | Drop repeats and `1`. If `-1` or both signs of an atom occur, the result is `-1`. One literal stands for itself, and none gives `1`. Otherwise the result is a new atom `r`. | `(-r,p)` for each `p` in ascending order, then `(r,-p,...)` |
| `or` | The negation of `and` over the negated children | |
| `p => q` | `or(-p,q)` | |
| `a <= b` | Normalize the row `a - b`. A constant row gives `1` or `-1`. Otherwise use the atom of that row, or minus the atom of its opposite, or a new one. | |
| `a >= b`, `a < b`, `a > b` | `b <= a`, not `b <= a`, not `a <= b` | |
| `a = b` | For integers `and(a<=b, b<=a)`. For Booleans `and(or(-a,b), or(a,-b))`. | |
| `a != b` | The negation of `=` | |
| `if p a b` | If `p` is constant or both arms are the same, take the arm. For Booleans `and(or(-p,a), or(p,b))`. For integers a new variable `r`. | `r <= a` and `a <= r` if `p`, then the same for `b` if not `p` |
| `+`, `-`, `neg` | Combine the forms | |
| `a * b` | If one side is constant, scale the other. Otherwise see [products](#products-and-derived-bounds). | |
| `div`, `mod` by a constant `n > 0` | One new variable `q` for each dividend and `n`. The remainder is the form `a - n*q`. | `0 <= a - n*q` and `a - n*q <= n - 1` |
| Other divisions | See [division](#division-by-a-variable). Levels `linear` and `model` reject them. | |

At the end the builder adds the clause `(root)`, which says that the question is true.

> **Why.** Under the extension, each literal has the truth value of its node and each form has its value. The clauses only state definitions, so they always hold. `(root)` holds because `M` makes the question true. Exactly one integer `q` satisfies `0 <= a - n*q <= n - 1`, and it is the floor of `a/n`.

An atom and its opposite row share one number. That is exact because the variables are integers. Over fractions it would be wrong.

## Products and derived bounds

A product of two forms expands into a sum over pairs of variables. Each unordered pair `{x,y}` gets one new variable, defined as `x*y`. The kernel knows only some consequences of that equation. So it can fail to refute a question, but expansion itself is exact.

If the finished tables contain a product, the builder propagates once with nothing assumed. The rows it finds are **mandatory**: they hold whenever the question is true. Then it adds clauses in this order. Level `model` has only the signs. None of these rules creates a new product.

1. **Choice bounds.** For an integer conditional `r = if p then a else b`, take an upper bound of `a` given `p` and one of `b` given not `p`. Then `r` is at most the larger one. The same goes for `-r`.
2. **Squares.** `x*x` is at least `x`, `-x` and 0.
3. **Equal factors.** If `x <= y` and `y <= x` are mandatory, `x` and `y` are equal. Products with equal factors are equal.
4. **Tighter bounds.** Combine bounds on one variable with rows in two variables, for up to four rounds. Then bound each product by its **corners**: if `l1 <= x <= h1` and `l2 <= y <= h2`, then `x*y` lies between the least and the greatest of `l1*l2`, `l1*h2`, `h1*l2` and `h1*h2`.
5. **Signs.** For mandatory rows `A <= 0` and `B <= 0`, `A*B >= 0`.
6. **Quotients.** See [the next section](#quotients-against-products).

> **Why.** A function that is linear in each argument takes its extremes over a rectangle at the corners. If a rectangle is empty because `l > h`, no assignment satisfies the mandatory rows, so any conclusion is right.

## Division by a variable

This applies from level `source` on. Take `q = a op d` and its remainder `r`.

1. `quot` of two constants is computed.
2. A constant 0 divisor gives a new variable with no clauses. So does a negative constant divisor for `div` or `mod`. The value is undefined, so nothing is known about it.
3. Otherwise there is one entry for each kind of rounding, dividend and divisor.
4. If both kinds of rounding exist for the same operands, they agree when `0 <= a` and `d > 0`.

For `div` and `mod`, where `q` is the floor of `a/d`:

| If | Then |
| --- | --- |
| `d>0` | `a - q*d = r`, `0 <= r`, `r < d` |
| `d>0`, `a>=0` | `0 <= q`, `q <= a`, `r <= a` |
| `d>0`, `a<0` | `a <= q`, `q < 0` |
| `d>0`, `d<=1` | `q = a`, `r <= 0` |
| `d>0`, `a>=0`, `a<d` | `q <= 0`, `a <= r` |
| `a>=0`, `d>=2` | `2*q <= a` |

For `quot`, let `x` be the size of `a` and `y` the size of `d`. Let `Q` and `R` be `q` and `r` with the signs that make them nonnegative. In each of the four sign cases:

| If also | Then |
| --- | --- |
| `y>0` | `0 <= Q`, `Q <= x`, `0 <= R`, `R <= x`, `R < y` |
| `y=1` | `x <= Q`, `R <= 0` |
| `y>=2`, `x>0` | `Q < x` |
| `y>0`, `x<y` | `Q <= 0`, `x <= R` |

> **Why.** For `y > 0` and `x >= 0` there is exactly one pair with `x = Q*y + R` and `0 <= R < y`. Rounding toward zero divides the sizes. The quotient gets the sign of `a*d` and the remainder gets the sign of `a`.

### Quotients against products

A common overflow guard compares `x` with `limit/d`. Take each `div` entry with a variable divisor `d` and each product `x*d` already in the question. With `q` as the floor of `a/d`:

- If `d > 0`, then `x <= q` exactly when `x*d <= a`.
- If `a` contains `d` with coefficient -1, the same holds for `a+d` and `q+1`. Adding one divisor adds one to the quotient and leaves the remainder unchanged.

## Refutations

The evidence is a tree called `steps`.

```text
steps   = ["resolve", [i,j,p], ...]            only at the root
        | [atom, steps, steps]                 case split on an atom
        | rows                                 arithmetic
rows    = [[i,j,x], ...]                       combine rows
        | ["cut", x, k, rows, rows]            split on x <= k
        | ["ordered", rows]                    add product rows, level source and above
```

**Propagation.** A case has a set of literals that hold in it. If a clause has no true literal and all but one are false, the last one must be true. The kernel repeats this until nothing changes. If a clause has only false literals, the case is closed. Otherwise the case gets its rows: the row of each true atom and the opposite row of each false one.

Below the root, a case in a question with products gets more rows from level `source` on. Where the case decides the test of a conditional factor, the product with the selected arm equals the original product. The corners of the case's own bounds count too.

**Case split.** `[atom,L,R]` names an atom that the case has not decided. `L` must close the case where it is true and `R` the case where it is false. One of the two fits any assignment.

**Combining rows.** Each `[i,j,x]` adds two earlier rows so that `x` disappears. The last row must be impossible.

**Cut.** `["cut",x,k,L,R]` closes `L` with the extra row `x <= k` and `R` with `x >= k+1`. Every integer satisfies one of them.

**Ordered products.** Read each row of the shape `x + g <= y` as a step of size `g` from `x` to `y`. The sizes along a chain add up. If `x + g <= y` with `g >= 0` and the sign of `w` is known, then `x*w + g*w <= y*w` for `w >= 0`, and the other way around for `w <= 0`. The kernel finds these rows itself. The evidence only asks for them.

**Resolution.** Each `[i,j,p]` takes a clause with `p` and a clause with `-p`, then adds a clause with all their other literals. Whatever the value of `p`, one of the two clauses is true through another literal. The last clause must be empty. Clauses that contain both signs of an atom are rejected, just to keep proofs tidy.

Two more steps can come before the tree in a question with ranges.

- **Fewer clauses.** `clauses` lists the clause numbers to keep, in increasing order and starting with 0. Dropping facts cannot make a true question look impossible.
- **A learned conflict.** `[[literal,...],rows]` names some signed bounds, and `rows` must refute them. Then at least one of them is false, and the kernel adds that clause.

The tree of cases and the tree of cuts share a depth limit of 128.

## Array reads

`slice_terms.lower` replaces each read by an integer and says when two of them must agree. For a pair of reads from the **same** array it adds the rule "if the indices are equal, the cells are equal".

Without a list of pairs, the kernel uses all pairs except those that can never meet. It writes each index as a base node plus a literal. Two reads with the same base and different literals need no rule. A refutation may instead list the pairs that it needs.

> **Why, for a refutation.** Every real array satisfies all these rules. Leaving a pair out only admits more assignments.
>
> **Why, for a witness.** With all pairs present, the cells fit into arrays. Put zero everywhere else, and the arrays satisfy the original question. That is why a witness can never choose its own pairs.

## Ranges and computed arrays

The evidence is an object with these keys.

| Key | Meaning |
| --- | --- |
| `instances` | Steps `[q]`, `[q,t]` or `[q,"int",n]`. At most 512 and no repeats. |
| `steps` | A [refutation](#refutations). |
| `values` | Only for a witness, and required there. One value for each unknown. |
| `pairs` | Only for a refutation. The pairs of [reads](#array-reads) to use. |
| `count_span` | Only for a refutation with a `prefix`. A number from 1 to 8. |
| `clauses`, `conflicts` | See [refutations](#refutations). `conflicts` needs `clauses`. |

`Ground` copies the question into a new list of **ground** nodes without quantifiers, binders or computed arrays. Equal nodes share one number. Node 0 is always the literal 0.

- **Scope.** Each source node is copied together with the ground nodes that its enclosing binders stand for. `["bound",k]` becomes entry `k`. The same source node in another scope is a separate copy. At most 16 binders can be nested.
- **Reads of computed arrays.** A read moves through the array expression. A store becomes `if index = at then value else` a read of the array before it. A choice becomes an `if` of two reads. A fill becomes its value, and a lambda becomes its body with the index in place of the binder.
- **Universal claims.** Each copy of a `forall` becomes a new Boolean `q`. The kernel remembers its body and scope.

The instance steps give `q` its meaning.

- `[q,t]` adds `q => body(t)` for a ground integer node `t` that already exists. `[q,"int",n]` does the same for a literal.
- `[q]` creates a new integer `k` and adds `body(k) => q`.

> **Why.** Give `q` the truth value of the claim in its scope. If the claim is false, let `k` be an index where the body fails. If it is true, let `k` be 0. Then `q => body(t)` holds for every `t`. `body(k) => q` holds because `body(k)` is false whenever `q` is.

The evidence must not choose `k`. With a chosen index, `body(k) => q` would conclude a claim about all indices from one case. For the same reason two claims must not share a `k`. Its name is the number of its claim, so they can't.

After the instances, the question is the copied root together with all rules. Then its reads are removed, and it gets clauses at level `source`.

### Witnesses with ranges

A witness fixes every unknown. The value of an array is `[default,[[i,v],...]]` with increasing `i` and at most 256 entries. The array holds `default` before the first `i` and then each `v` from its `i` up to the next one. That fixes a cell at every integer index.

The kernel puts in the values, **negates** the question and requires a refutation of that. Looking at the cells that a proof happens to read would not be enough, because one bad cell elsewhere can break a claim about all indices.

> **Why.** With all unknowns fixed, the question is either true or false. If its opposite is impossible, it is true. Undefined divisions stay open, so this holds for every choice of them.

## Byte counts

`count_kernel.py` replaces `prefix(s,b,e)`. A witness gets the exact count. A refutation gets an unknown integer with some true facts about it.

### In a refutation

The kernel starts by shortening the end position with the first rule that fits. `P(e)` stands for `prefix(s,b,e)`.

| `e` is | Replace `P(e)` by |
| --- | --- |
| `if p then x else y` | `if p then P(x) else P(y)` |
| `x + (y - x)` | `P(y)` |
| `(u + x) + (y - x)` | `P(u + y)` |
| `x + (if p then y else z)` | `if p then P(x+y) else P(x+z)` |
| `x + (y + 1)` | `P((x+y) + 1)` |
| `x + 0` | `P(x)` |
| `x + 1` | `P(x) + (if s[x] = b then 1 else 0)` |

If nothing fits and `e` is 0, the count is 0. Otherwise it is a new integer. Without `count_span` nothing more is known about it.

With `count_span = n`, the kernel relates it to `P(0) = 0` and to every earlier count of the same byte in the same array. Take an earlier position `u` with count `U` and the new position `e` with count `E`. Let `d = e - u` and `c = E - U`.

- `d >= 0 => 0 <= c <= d` and `d < 0 => d <= c <= 0`.
- For `1 <= m <= n`, if `d = m` then `c` is the number of matches in cells `u` to `u+m-1`.
- For `1 <= m <= n`, if `-d = m` then `-c` is the number of matches in cells `e` to `e+m-1`.

> **Why.** `c` is the signed number of matches between the two positions. These facts hold for every array.

### In a witness

All values are known, so the count follows from the shape of the array. Lengths are **signed**: a run of cells below zero counts negatively.

- **Unknown array.** Start as if the default filled all of `[0,e)`. At a breakpoint `i`, the part of `[0,e)` from `i` on has the signed length `max(e-i,0) - max(-i,0)`. Take that length away from the previous value and give it to the new one.
- **Fill.** `e` if the value equals `b`, otherwise 0.
- **Store at `i`.** Cell `i` has the signed length `(1 if e > i else 0) - (1 if 0 > i else 0)`. Take away the old cell and add the new one.
- **Choice.** An `if` of the two counts.
- **Lambda.** Only if `e` has a known value of at most 128 in size. Read each cell and add up.

## Rules for linked code

The checks of WebAssembly and x86 code use level `instruction`. It adds these rules after those of level `source`. They stay out of saved proofs, because new clauses would change the clause numbers there.

- **Signs.** For a product `z = x*y`: if `0 <= x` and `0 <= y`, then `0 <= z`. The other sign cases follow the same pattern.
- **Quotients that are not 0.** For `div` with `d > 0`, if `d <= a` then `q > 0`.
- **Negated factors.** The comparison of [quotients and products](#quotients-against-products) also holds with a negated factor or divisor.
- **Rounding toward zero.** For a `quot` entry with a variable divisor `d` and a product `z = x*d`:

| Sign of `d` | Sign of `a` | `q` is | Rule |
| --- | --- | --- | --- |
| `d > 0` | `a >= 0` | rounded down | `x <= q` exactly when `z <= a` |
| `d > 0` | `a < 0` | rounded up | `q <= x` exactly when `a <= z` |
| `d < 0` | `a >= 0` | rounded up | `q <= x` exactly when `z <= a` |
| `d < 0` | `a < 0` | rounded down | `x <= q` exactly when `a <= z` |

Machine words are rewritten as integers before they reach the kernel, in [machine_words.py](../lab/machine_words.py) on the Python path and [wasm_words.slop](../tools/native_kernel/wasm_words.slop) on the native path. When `slop wasm --certified` embeds `slop-wasm-code-1` evidence, `build/slop-verify --verify-bundle` replays each instruction proof using the same `linked` and `ranges` kernel rules plus the three composition rules (`cut`, `open`, and `free`) in [wasm_cert.slop](../tools/native_kernel/wasm_cert.slop) and [wasm_state.slop](../tools/native_kernel/wasm_state.slop). The machine-word rewrites, the WebAssembly executor, and those three composition rules are trusted and have no proof in Lean.

## Every rule and its theorem

**Definition** means that the rule holds for every assignment once each new unknown has its defined value. **Consequence** means that it holds for every assignment that makes the question true. **Case** means that it holds in the current case.

| Rule | Python | Kind | Lean |
| --- | --- | --- | --- |
| Evaluate a witness | `operation_value` | | `Node.known_ok`, `evalAll_ok` |
| Conjunction and disjunction | `Problem.both`, `either` | Definition | `both_spec`, `either_spec` |
| Inequality and its opposite | `Problem.le`, `opposite` | Definition | `le_spec` |
| Rounding a row | `normalize` | Definition | `normalize_iff` |
| Integer conditional | `Problem.operation` | Definition | `conditional_spec` |
| Division by a positive constant | `Problem.operation` | Definition | `floorByConstant_spec` |
| Product of two forms | `ModelProblem.expand` | Definition | `multiply_spec` |
| Quotient rounded down | `floor` | Definition | `floored_spec` |
| Quotient rounded toward zero | `truncate` | Definition | `truncated_spec` |
| Both kinds of rounding agree | `division_kernel.Problem.operation` | Definition | `agree_spec` |
| Equal operands share a quotient | `division_kernel.Problem.operation` | Definition | `divide_spec` |
| Quotient against product | `division_kernel.Problem.strengthen` | Definition | `linkQuotient_spec` |
| Squares | `product_kernel.Problem.strengthen` | Definition | `squares_spec` |
| Choice bounds | `choice_bounds` | Consequence | `choiceBounds_spec` |
| Equal factors | `equal_products` | Consequence | `equalProducts_spec` |
| Tighter bounds | `tighten` | Consequence | `tighten_spec` |
| Signs of two rows | `ModelProblem.strengthen` | Consequence | `signs_spec` |
| Corners | `corners` | Consequence or case | `corners_ok` |
| Propagation | `Problem.propagate` | Case | `propagate_ok` |
| Selected arms | `product_kernel.Problem.propagate` | Case | `armRows_ok` |
| Ordered products | `ordered_products` | Case | `orderedProducts_ok` |
| Combining rows | `eliminate` | Case | `eliminate_le` |
| Case split | `Problem.refute` | | `refuteTree_ok` |
| Cut | `Problem.refute_rows` | | `refuteRows_ok` |
| Resolution | `Problem.resolve` | | `resolveAll_ok` |
| Fewer clauses | `Problem.subset` | | `keepOnly_ok` |
| Learned conflict | `Problem.conflict` | Definition | `conflict_ok` |
| Equal indices give equal cells | `lower` | Definition | `lowerReads_ok` |
| Pairs that need no rule | `aliases` | | `allPairs_ok`, `lowerReads_back` |
| Read of a computed array | `Ground.select` | Definition | `cell_spec` |
| Instances and new indices | `Ground.instance` | Definition | `instantiate_spec` |
| Refute the opposite for a witness | `Ground` | | `refuteRanges_sound`, `witnessRanges_sound` |
| Count as an unknown | `free` | Definition | `unknownCount_spec`, `relate_spec` |
| Shorter end position | `reduced` | Definition | `reducedCount_spec` |
| Exact count | `actual` | Definition | `exactCount_spec` |
| Signs in linked code | `InstructionProblem.strengthen` | Definition | `productSign_spec` |
| Negated factors | `magnitude_limits` | Definition | `linkMagnitudes_spec` |
| Quotients rounded toward zero in linked code | `signed_limits` | Definition | `linkSign_spec` |

## Where soundness is not obvious

**Undefined divisions are functions.** Equal operands share one quotient, even when the divisor can be zero. The kernel refutes `x/y != (x+0)/y` without knowing that `y` is not zero. That would be wrong if each division by zero could give a different result.

**Binders go by name in the encoder.** `ForAll` and `Lambda` in `replay_terms.py` bind every integer of that name in their body. If a source rule used the same name for an outer and an inner index and meant the outer one inside, the question would change silently. The source checker numbers the index of each `all`. The rules for byte strings, vectors and output use a few fixed names. A review of every use found no clash, but nothing enforces it.

**Some clauses need the whole question.** The derived bounds for products hold for assignments that satisfy the question. So `clauses` may drop other clauses afterwards, but a derived bound must never move to another question.

**Everything relies on integers.** Sharing a number with the opposite row, rounding a constant and the cut are all wrong for fractions. Every new variable must be an integer.

**Rows can contradict each other.** An interval may be empty, and a chain of rows may run in a circle and grow. The results then look absurd, but they still follow from the rows of that case. Don't assume `low <= high` when you change these rules.

**Witnesses and refutations need different shortcuts.** Leaving out read pairs, instance rules or facts about counts is right for a refutation and wrong for a witness. With ranges, a witness is itself a refutation of the opposite question, so the shortcuts are right again. `pairs` and `count_span` are still refused there.

**Counts below zero.** A program never asks about negative positions on a path it can reach. A dead branch can, and a witness still has to get it right.

## How to change a rule

A certificate names clauses, atoms and rows by number. Changing the order in which the kernel creates them breaks every saved proof, even if the change is right.

1. Update the Python kernel, the native Slop kernel in `tools/native_kernel/`, and this page.
2. Update the checker in `proofs/kernel` to match. All three checkers must number everything the same way.
3. Repair the proof. If it can't be repaired, the rule may be wrong.
4. Add a good and a bad example to [cases.json](../proofs/kernel/cases.json) if no saved proof uses the rule. All three checkers have to agree on it. The cases there use the same numbers as a certificate, so if the order changes, update their evidence by hand. `lab.test_integer_kernel` names each case with a different answer. A bad case can also start failing for a different reason than the one it names, so check those too.
5. Run `make check-kernel-proof`, `make check-native-kernel`, `make check-certificate`, and `python3 -m unittest tools.test_native_kernel`.
