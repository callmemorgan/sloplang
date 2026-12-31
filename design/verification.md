# Proofs and model edits

This page documents the design, proof rules, trust boundaries, and runtime models behind Slop's verifier. For a task-oriented guide to verifying programs, see [docs/verification.md](../docs/verification.md). For worked examples, see [examples/contracts/README.md](../examples/contracts/README.md). For the original single-function experiment, see [lab.md](lab.md).

- [Verified builds and check removal](#verified-builds-and-check-removal)
- [Contract strength and versioning](#contract-strength-and-versioning)
- [Source proof certificates and local search](#source-proof-certificates-and-local-search)
- [Linked-code and binary proofs](#linked-code-and-binary-proofs)
- [Language features in the verifier](#language-features-in-the-verifier)
- [Translated Go runtime proofs](#translated-go-runtime-proofs)
- [Standalone proof jobs and runtime models](#standalone-proof-jobs-and-runtime-models)
- [Semantics and background](#semantics-and-background)

## Verified builds and check removal

### Verified builds

The [verified build](../docs/verification.md#verify-a-program-before-you-run-it) is the default for `./slop check`, `build`, `run`, `wasm` and programs compiled by `test`. A failed proof stops the command. Pass `--no-verify` to allow a build without a proof, even when a contract is false. Environment settings and cached translations on disk cannot opt out. The [policy tests](../lab/test_policy.py) exercise those boundaries.

The verifier checks one executable program at a time. The compiler resolves imports, specializes generic functions and data, checks types and loans, and computes effects once for the candidate. It exports both the proof input and candidate C from that tree. The backend emits only runtime fields and function bodies. A record's `where` clause and function contracts stay in the tree for the verifier.

The [build driver](../lab/verified.py) checks **every** function in the loaded modules, including unused helpers. All declared contracts must hold. For a public function or `main`, the [contract must constrain every return value and writable parameter](#cover-each-output). The process has no verified caller, so `main` cannot declare preconditions. A function that prints must also [specify what it writes](#output-contracts), even if it returns `Unit`. A private helper or a `Unit` function without writable arguments can prove safety alone when it has no output. The report lists every function checked that way. A proof can establish exactly what a weak contract promises and still miss the behavior the author intended.

`check` stops before invoking the C compiler. For `build`, `run` and `wasm`, the driver releases the candidate to the C compiler only after the proof succeeds. An unresolved obligation, stale input, missing dependency or unsupported feature stops the build. The driver rechecks the revision after proof and again after linking. It checks the candidate's digest, enforces the proved word size at C compilation and records the executable digest before installation. The [build tests](../lab/test_verified.py) include a changed dependency during compilation and an inconclusive solver result. Run `make check-verified` to try them.

WebAssembly proof requests use the 32-bit target even on a 64-bit host. The target is part of the revision. Try `./slop wasm examples/contracts/service.slop --json -o build/service.wasm` with Zig installed. The launcher supplies the proved candidate to Zig on stdin.

The offline bootstrap, prebuilt tools and raw `build/slopc` translator carry no proof claim. An edit checked by Focus without `--prove` carries none either. See [how test builds work](../tools/testing.md).

`./slop fuzz` [tests a contract on generated inputs](../docs/simulation.md#test-a-contract-on-generated-inputs) and makes no proof claim. The verifier never reads its results, and its JSON report always says `"proof": false`.

A report labeled `verification: source` refers to the checked Slop program. The digests identify the bytes involved. Only a separate `executable_proof` checks properties of the linked instructions. A source proof trusts the compiler, verifier, solver, runtime and toolchain. An explicitly selected [proof cache](#when-a-proof-can-be-reused) must also be trusted. The internal compiler options `--proof-unit` and `--proof-library` export inputs for these checks. They carry no proof verdict.

#### Checking a project you don't trust

Use a trusted copy of Slop to run `slop check` on a downloaded project. Slop takes these steps to keep the project separate from the tools that check it.

- Python ignores search settings such as `PYTHONPATH` and `PYTHONHOME`. Packages installed with `pip install --user` still work if your interpreter normally loads them and you haven't set `PYTHONUSERBASE` to another folder.
- While [loading Z3](../lab/solver.py), Slop switches to its own folder and hides `PATH` and `PYTHONPATH`. If Slop can't find Z3, install it in Slop's `.venv` or set `PYTHON` to an interpreter that can import it.
- Slop skips empty and relative entries in `PATH`, `CPATH`, `C_INCLUDE_PATH`, `LIBRARY_PATH` and `COMPILER_PATH`. It also ignores `OPENSSL_CONF`, `GCC_EXEC_PREFIX` and [similar settings](../slop) unless they hold an absolute path. Programs that `run` and `test` start still get your values.
- Zig gets a fresh local cache for each build unless you set `ZIG_LOCAL_CACHE_DIR` to an absolute path.

Use absolute paths or command names like `clang` for `PYTHON`, `SLOPC`, `CC` and `ZIG`. A relative path like `.venv/bin/python` runs a file from the current folder. Slop trusts the tools you pick, your home folder, absolute paths in the settings above and `Z3_LIBRARY_PATH`. Check your system's library search path too. Empty or relative entries in `LD_LIBRARY_PATH` affect the shell before Slop even starts.

The commands `run`, `test`, `fuzz`, `cover`, `receipt`, `changes` and `mcp` can run a project's own code, so only use them once you trust the project.

See the [isolation tests](../tools/test_isolation.py) for the settings and commands covered.

### Dropping overflow checks

A verified native program has a range proof for every `+`, `-` and `*` that would otherwise stop on overflow. The [build driver](../lab/proven_arithmetic.py) uses the runtime's wrapping operations instead. If any such operation in a function has no range proof, the verifier rejects it. That way, a gap in the verifier's walk stops the build.

**A mistaken proof can give a wrong number. It cannot turn an overflow into undefined behavior in C.** Slop keeps every index check it had before, so a wrapped index can't read outside the data. It either stops the program or reads the wrong element. The [tests](../lab/test_proven_arithmetic.py) break a precondition from C to check both cases. They also compare both builds on every permitted pair of `u8` and `i8` inputs.

This applies to native programs that need the C runtime. Outside callers can ignore a library's preconditions, so the [native libraries](#native-library-proofs) that `slop lib` builds keep their checks. WebAssembly keeps them too. A command that Slop [checks down to its exit instructions](#native-command-proofs) already has no reachable checks left. The JSON report counts these operations under `arithmetic`. A proof cache can now affect which checks a program keeps. That is another reason to use a directory only you can write to.

A verified native command or a `--partial` build also drops a `while` loop's [progress check](#progress-in-while-loops) once the proof shows that the measure stays in range and gets smaller between successive entries to the body. Pass `--keep-checks` if you want to keep those checks. WebAssembly, `--library`, `--module-proofs` and independent checks of linked code keep them too.

A proved function can have a `requires` clause, a loop and index checks in its own body or in a function it calls. If that clause [has a quick test](#proving-one-function-at-a-time), the C code tests it at the start, even though every caller has already proved it. That way, the C compiler knows it is true too and can drop index checks. The C code skips that test if the only index checks are for slices the function cuts itself, such as `a[lo..hi]`. The C compiler already knows how long those are.

#### Counters in `for` loops

Some additions can't overflow, no matter what the rest of the program does. The [compiler](../compiler/successor.slop) leaves out the check for these two, even in a program without contracts:

- In `for i in a..b`, `i+1` fits because `i` is less than `b`.
- A counter fits if it goes up at most once per pass. It has to be a local `usize` that starts at 0. The next statement that changes it has to be a `for` loop in the same block, with at most 16 other statements in between. That loop may change it in only one place, with `n=n+1` or `n=1+n`, and not in an inner loop.

At the start of a pass, the counter is at most the number of passes before it. That number is smaller than the loop's limit, which is a `usize`, so there is room for one more. A counter that could go up twice in one pass keeps its check. So does one that has another type or starts at another number.

Only the compiler knows this rule. To prove a function with a counter like this, you still need an invariant such as `n<=i`. Without one, the report says `n+1` can leave the `usize` range, because the proof can't rule it out.

Every build relies on these rules, so they have a proof of their own. `make prove-successor` [compares them with a reviewed copy](../lab/prove_successor.py) and uses Z3 to prove that the sum fits, for both 32-bit and 64-bit numbers. The [tests](../lab/test_prove_successor.py) also run random loops that compare each counter like this with the number of passes.

#### More counters in native builds

In ordinary native builds, the [compiler](../compiler/host_counters.slop) also recognizes a counter that can reset to zero or decrease by one. Neither `n=0` nor `n=n-1` raises the counter. Subtraction still checks for underflow. The counter must start at zero and have just one place where it can grow, written `n=n+1`.

For a `while` loop, the measure must have the form `end-i`, with a fixed limit and a test that can't rewind `i`. Each completed pass raises `i`, so the counter is at most `i` when the next pass begins. Even the final pass needs room for one more. A test like `i<end` supplies that bound. So can a helper that has already advanced the index before the counter goes up, as in the [lexer](../benchmarks/kernels/lexer/kernel.slop). If the counter itself is the index, the compiler looks for a return when it reaches the limit, as in [tree lookup](../benchmarks/kernels/tree_lookup/kernel.slop).

`make prove-successor` checks the reviewed rules and verifies the arithmetic at 32 and 64 bits. WebAssembly and builds that use proofs keep the original rules for counted loops. Compile with `-DSLOP_KEEP_CHECKS` to restore the checks.

#### Progress in `while` loops

In `while c decreases m { ... }`, Slop reads `m` each time `c` is true, before the body runs. The first reading can be any `usize`. Each later reading must be smaller, or the program stops with `loop measure did not decrease`. A `continue` goes back to the test. A false test exits without evaluating `m`. For example, `while bits.len%8!=0 decreases 8-bits.len%8 { bits.push(0) }` stops as soon as the length reaches a multiple of eight, without checking the measure again.

Often the measure is a limit minus an index, such as `a.len-i`. If the loop never changes that limit, the measure gets smaller exactly when the index goes up without passing the limit. For a simple index, the [runtime](../bootstrap/runtime.h) can check this directly. The limit can be a number, a local, a field such as `t.src.len` or a sum or difference of these.

In ordinary native builds, the [compiler](../compiler/host_progress.slop) can sometimes show progress directly from the checked code. For example, when `i<end` holds, `i=i+1` can't go past `end`. A loop with `decreases end-i` needs no runtime comparison when every continuing path makes that one step and the limit stays fixed. The compiler also recognizes a [binary search](../benchmarks/kernels/lower_bound/kernel.slop) that computes `mid=lo+(hi-lo)/2` and sets either `lo=mid+1` or `hi=mid`. It always evaluates the measure on entry to a pass. A limit like `end+1` can still overflow there.

When a helper advances the index, the compiler may know only that the index goes up. It still evaluates the subtraction to catch an overshoot if the loop continues. The analysis looks through one direct call, and only when edits always recheck the caller. [Tests](../lab/test_prove_progress.py) cover changes to the helper, early exits and overshoots. Compile the C with `-DSLOP_KEEP_CHECKS` to restore the comparison.

WebAssembly, `--library`, `--module-proofs` and `--keep-checks` keep the runtime progress check. For verified native commands and `--partial` builds, the [module proof driver](../lab/module_proofs.py) still passes `--keep-progress`, so the compiler emits every check and records the exact byte ranges of both arithmetic checks and `while`-loop progress checks in the module map (`sites`). The build driver then drops only the progress checks that the proof rules out. If a loop's measure can still overflow on entry (such as `src.len+1-i`) while the proof shows the comparison with the previous reading can't fail, the build keeps the entry check and drops only the comparison.

#### Versions for newer processors

An x86-64 program has to run on any x86-64 processor, so a C compiler normally limits SIMD to 16 bytes at a time. Many processors also have AVX2, which works on 32. Without overflow checks, C compilers can use it for a lot of simple loops. So a build that drops checks [writes an extra version](../lab/versions.py) of some functions for AVX2, and the program picks one while it runs.

A function gets an AVX2 version if it has no effects and contains a loop that could use SIMD, with no overflow checks left in that loop. That kind of loop counts up by one, always runs to the end and has no inner loops. Checks outside the loop stay in both versions unless a proof rules them out. A function with no overflow checks also gets an AVX2 version if it has another kind of loop and calls a function with an AVX2 version. With `--partial`, functions without a proof can get one too. If you list libraries instead, only functions from those libraries can.

The program picks a version just before the first loop. If the processor has AVX2 and the loop has at least 128 steps to go, the function starts over in the AVX2 version. That's safe because a function without effects hasn't changed anything yet. It's also quick, because the code before the loop has only computed some values. If that code or the loop's condition calls a function that could take a while, the program picks a version at the start of the function instead, no matter how long the loop is. If a long loop contains a loop with only a few steps, the AVX2 version can be slower than the usual one.

Both versions come from the same C code. Only the instructions the C compiler can use are different. Fused multiply-add stays off because it would round some `f64` results differently. Before `main` starts, a [small header](../bootstrap/versions.h) asks the processor and the operating system if they support AVX2. A build for another kind of processor or without an operating system includes only the usual version. The same goes if the C compiler fails on the AVX2 versions. The build then tries again without them and lets you know. GCC 16 can crash on a few unusual loops. The [tests](../lab/test_versions.py) run both versions of many loops and compare their results.

#### In a partly verified program

There are two ways to speed up a program that Slop can't prove as a whole. [`--partial`](#proving-one-function-at-a-time) looks for functions that it can prove on their own. `--module-proofs` replays the saved proofs of the libraries you list.

A build with [listed libraries](#check-selected-libraries) drops overflow checks only in the functions that their proofs cover. The driver first matches the C code for those functions to the proof. It then switches each function body to wrapping operations and switches back to checked ones right after it. The rest of the C code stays byte-for-byte the same. The compiler [records where each function's C code starts and ends](#match-generated-code-to-a-module). If one of those sections doesn't contain exactly one proved function, it keeps its checks.

The report counts the checks removed from the C code. A `while` loop evaluates its measure once on each entry to the body. The report counts each arithmetic check where it appears in the C code. [Simple counters and `i+1`](#counters-in-for-loops) in a `for` loop don't count, because the compiler writes no check for them. `--keep-checks` doesn't add one either. The report for a fully verified program counts each operation in the source once, including these. There, `--keep-checks` checks all of them. With `--partial`, the JSON report has three numbers under `arithmetic`. `sites` counts the checks that were removed, or all of them with `--keep-checks`. `tested` counts the checks that only run after a call breaks a `requires` clause. `total` counts all of them. If calls test the clause to rule out index checks, that function's entry says `"index_checks": "tested"`.

Code without a proof can still call these functions, because every public function in a listed library has to work for any input of the right type. A private record with a `where` rule is safe too. Only the module that defines it can build one, and the proof covers that module. The [tests](../lab/test_module_proofs.py) trigger overflows in the code before and after the proved functions, try to forge a private record, and run both builds of [an example](../docs/verification.md#speed-up-one-part-of-a-program) on the same files.

A proof assumes that nothing outside the program changes a slice during a call. If a private record has a `where` rule about bytes it holds, those bytes must stay the same for as long as the program uses the record. Both matter for a file opened with [`mapped`](../std/io.slop). If another process writes to the file, a proved function may return a wrong number where a checked build might have stopped. Reads still stay inside the slice.

#### Proving one function at a time

With [`--partial`](../docs/verification.md#speed-up-one-part-of-a-program), the [driver](../lab/partial_proofs.py) gets the C and the [checked syntax tree](../bootstrap/README.md#find-the-source-of-generated-c) of the whole program from one run of the compiler. It then tries to prove each function that has a contract, a `prove` statement or an overflow check, after the functions it mentions. Each proof sees that function's body and the types it uses, but only the headers of the functions it mentions. If a name in a contract could also refer to a type or one of its cases, the proof sees that type too. That way, a contract means the same thing in every proof. A header keeps its contract only if that function already has a proof. A call to any other function can return any value of its type. No proof can be circular. Any function that depends on itself gets no proof, even if the only link is a contract or a `prove` statement.

A proof can rely on conditions that other parts of the program have to meet. Slop starts with all the proofs it found and drops any where a condition fails, repeating until nothing changes:

- If a function has a `requires` clause and drops all its checks, every caller also drops all its checks. Those callers prove the condition. The function isn't `main`, and nothing stores it or passes it on.
- If a proof uses a private record with a `where` rule, every function that builds that record drops all its checks. Those functions prove the rule.
- If a proof uses another function's contract, that function's own proof holds too.

The remaining proofs hold at every step of a run. As long as these conditions have held so far, only proved code can make the next call like that or build the next record like that.

If not all callers prove a function's `requires` clause, the function keeps its checks. Its contract still holds whenever that clause is true. The C code gets a second version of the function without the checks. Code that runs without checks calls that version directly, because its proof covers the clause. If the function has a loop, any other call tests the clause first and switches to the second version if it is true. A call that breaks the clause runs the first version, which behaves the same as in a build without proofs. A function without overflow checks also gets a second version if it has a loop and index checks [that the clause could rule out](#dropping-overflow-checks).

The driver [compiles the clause to a C condition](../lab/promises.py). Each number gets a C type with room for all values it can have, so a sum in the clause can't wrap. The test takes constant time and doesn't read any items from a slice. The second version then tests the clause again when it starts. This lets the C compiler rely on the clause. The test would also stop the program if a call without a proof ever reached the second version. If the clause can't be tested this way or the function has no loop, neither version tests it and only code without checks calls the second version. The [tests](../lab/test_promises.py) compare hundreds of random clauses with exact arithmetic.

This covers functions whose effects stay within `state` and `alloc` (such as `mut` parameters and owned vectors). It still excludes writable slices (`mut xs:[T]`), I/O and other effects, recursion, stored functions, and functions with more than 10,000 nodes in their syntax tree. The longest one in this repository has 1,915.

With Z3, if a function has no handwritten contracts or `prove` statements and doesn't pass a full proof on its own, a bounded per-check safety pass takes over. It keeps any runtime check it can't prove and drops only the individual overflow, `while`-loop progress, index, slice, `Vec.set`, `Vec.pop`, and variable-divisor `usize` division or remainder checks that it can. It relies on surviving checks only across guaranteed C sequence points (never between unsequenced operands in one expression), infers simple inductive loop invariants and unconditional post-return callee summaries, and applies sound linear bounds for symbolic unsigned `&` and `%`. It also models vectors of records or unions using the runtime's `PTRDIFF_MAX` length limit and uses the native command `Bytes.len <= PTRDIFF_MAX` limit (enforced across `read_stdin`, `SLOP_STDIN_LIMIT`, file walks, and allocations, with a `_Static_assert` on target widths). For closed, contract-free helpers (never `main`, never stored or passed, and never recursive), a second pass can also assume entry facts proved at every call site across every caller from the first pass; it does not update callee summaries during this pass, so proofs can't become circular. Every per-check removal, callee summary, and caller entry-fact dependency goes through the same dependency settlement as full proofs, so an unproved contract, summary, caller witness, or private record `where` builder invalidates everything that relies on it. Functions with `requires` clauses keep their existing runtime check and `requires`-testing behavior rather than rewriting index sites directly. With `--no-z3`, `--partial` sticks to full function proofs with certificate replay, while still dropping proved `while`-loop progress checks and, for functions without `requires` clauses, proved bounds and division checks.

If a proof fails for any reason, including a solver limit, the unproved checks simply stay. Passing `--keep-checks` (or compiling with `-DSLOP_KEEP_CHECKS`) restores every removed check, and WebAssembly, `--library`, and `--module-proofs` keep their checks. The C stays byte-for-byte the same except for the bodies of functions that lose checks, the extra versions and tests, and a few target assertions at the end. As with a list, the driver compares the sources and the C again before and after the C compiler runs. The [tests](../lab/test_partial_proofs.py) break each condition from unproved code, exercise unsequenced operands, mutating loop conditions, and private-callee callers, and confirm that every kept check still stops the program.

## Contract strength and versioning

### Cover each output

For each return value, writable argument or written stream that needs a contract, Slop asks whether changing just that output could break the contract. Slop holds the inputs and other outputs fixed, starting from an outcome that meets **all** the clauses together. Changing that one output needs to matter for at least one allowed outcome. The contract can still allow more than one result.

For example, a function can promise `out==0` and `out==0 || stdout=="ok"`. Both clauses hold for any bytes on stdout when the exit status is zero. Slop rejects this with `vacuous_output`. [A swap](../examples/contracts/swap.slop) that promises only the new left value gets `vacuous_postcondition` for the right argument. One clause can cover two writable arguments if it relates them, such as `ensures left==right`. The length of a [writable slice](#writable-slices) never changes, so a clause about its length alone promises nothing.

With Z3, Slop also checks each `ensures` clause and each side of a top-level `&&` on its own. For example, `requires n<10` makes `ensures n>=10 ==> out==0` true for every result. Slop rejects the empty clause even when another clause pins down the result. A promise like `stdout==""` still counts because it rules out printing, even if the current body prints nothing.

This extra check has its own solver and a smaller budget. If the solver can't decide, Slop leaves that clause alone. It also skips lemmas, generic functions (a clause may matter for only some types) and proofs without Z3. The ordinary checks of the whole contract still apply.

The [tests](../lab/test_output_coverage.py) cover all nonempty relations on two Boolean outputs, including promises that constrain an output only for some inputs. A return value or writable record counts as one output. This check does not require a separate promise for each field or ensure a unique result. You still choose what the program promises.

### What a contract leaves open

A contract can [cover every output](#cover-each-output) and still allow several results. Add `--outcomes` to `check` or `focus --prove` to [ask whether one input can have two](../lab/outcomes.py). The question takes any arguments that meet the preconditions and any two outcomes that meet the postconditions. An outcome is everything a caller can observe. That includes the return value, the final value of each writable argument and the bytes written to stdout and stderr. The function's body does not matter here, so a draft that prints nothing yet gets the same answer as the finished code. A function can write only to a stream that its contract mentions, and only if its signature allows `io`. Any other stream stays empty.

| `status` | Meaning |
| --- | --- |
| `unique` | A proof rules out two different outcomes for the same input. |
| `open` | The report shows an input with two allowed outcomes. `differs` names the parts that change. |
| `none` | The body failed on this input, and a proof rules out every outcome for it. No body can meet the contract there. |
| `unknown` | The search stopped without an answer. `detail` says why. |

An [evaluator](../lab/evaluate.py) then tests the example without a solver. It works out the contract on those exact values and sets `confirmed` if the contract accepts both outcomes. If the example is too large to work through, `detail` says so. The evaluator also runs the body on the same input. It reports the result as `computed`, and `accepted` says whether the contract allows it. Z3 treats a [byte count](#byte-count-certificates) as an unknown number and can propose one that no string has. An example that depends on byte counts must be confirmed before Slop shows it.

`check --outcomes` covers `main`, each public function in the entry file and the function you name with `--library`. Focus covers the selected function. If the body fails its proof, Focus first checks whether the contract allows any outcome for the failing input. The evaluator must agree that the input meets the preconditions. The answers never change the exit status or replace a proof error. With `--no-z3` or `--proof`, the [local search](#local-proof-search) answers with a separate budget for each function. These questions never enter the source certificate.

For a shorter search across all modules, use `slop check --outcomes=all`. [Receipts](../tools/receipt.md#allowed-results) use this search too. [`slop changes`](../tools/changes.md#allowed-results) asks only about new or changed contracts and choice marks. An equation that pins down the only output can settle the question right away. Otherwise Slop tries small inputs and checks possible results against the contract. Two different results show a choice. Failing to find two never proves there is only one. The short search can report `unknown` for a large clause, a byte count or a call in a contract. It can show two allowed results without running the body.

Some contracts get no answer. A clause that can divide by zero or read past the end of a slice has no fixed meaning. A helper that a contract uses needs its own proof first. A result can also hold a [stored function](#stored-functions). The proof covers only the functions that the program currently stores, and another body could store a different one. In that case, Slop can still show two allowed results, but it never says that there is only one or none. An argument can hold one too, and a caller in another file could pass a function that this program never stores. Slop then says that there is only one result if the contract settles it for every function, and `unknown` otherwise. It doesn't try to settle a contract that calls the argument.

The [tests](../lab/test_outcomes.py) use both routes to ask about choices hidden in an error, a writable argument, written bytes and a string. They also check that Slop never shows an example that the evaluator rejects.

### Comparing two versions

An edit can weaken a contract and its code together, and the proof still passes. Add `--baseline OLD` to `check` to [compare the contracts of two versions](../lab/baseline.py). The new version needs its own proof first. Slop then takes `main` and each public function in the old entry file and looks for the function with the same name in the new one. Every input that meets the old preconditions must meet the new ones. For those inputs, every outcome that the new postconditions allow must meet the old ones. An outcome covers the same parts as [above](#what-a-contract-leaves-open). The first broken promise ends the check with status 1:

| `code` | Meaning |
| --- | --- |
| `stronger_precondition` | The new version refuses an input that the baseline accepted. |
| `weaker_postcondition` | The new contract allows an outcome that the baseline ruled out, including output on a stream that the baseline left empty. |
| `weaker_invariant` | A type that only its own module can construct can now hold a value that its `where` clause ruled out. |
| `changed_type` | A record or union in a signature has different fields, cases or access, or one of its type parameters accepts fewer types. |
| `changed_signature` | The number, order, types or modes of the parameters changed, the result type changed or a type parameter accepts fewer types. Parameter names can change. |
| `added_effect` | The function gained an effect such as `io`. |
| `removed_function` | The function is gone or no longer public. |
| `missing_instance` | The old version uses a generic function with a type that the new version never uses, so there is no proof to compare. |
| `changed_definition` | A contract uses a [function that calls itself](#recursive-functions-in-contracts), and the new version doesn't define it the same way. |
| `empty_domain` | No input in the new version meets the old preconditions, so there is nothing to compare. |
| `unknown` | The search stopped without an answer. |

The first three show an input. After a `weaker_postcondition`, Slop also runs the new code on that input and reports its result under `replay`. The `status` there is `reproduced` if the baseline rules out what the code returned, `not_reproduced` if the baseline allows it and `unknown` if the code couldn't run.

The old version supplies its types and contracts. Its code has to compile, but Slop never proves it, so a false contract in an old file still counts as a promise. If the old code writes to a stream that its contract never mentions, the baseline promised nothing about that stream. A clause that can divide by zero or read past the end of a slice has no fixed meaning, so the comparison stops there. A passing report lists the compared functions under `functions` and new public ones under `added`. It adds a `warning` if the baseline promised nothing about a function's results or about what it prints. A clause that is always true promises nothing. With `--no-z3` or `--proof`, the comparison finds its own steps and then checks them again from their saved form. These steps never enter the source certificate. With Z3, comparing contracts about [bits at any position](#bits-at-any-position) uses the same rules as a proof. With `--no-z3` or `--proof`, it sticks to the ordinary rules and more of these questions stay open.

The comparison has limits.

- It covers the public functions of one file. Compare an imported module by naming its own file. That matters most if it defines a private type with a stricter `where` clause, because its constructor may now refuse some inputs.
- A generic function is only checked for the types the old version uses it with. A contract that got weaker for other types still passes. So does a parameter or field that changed from `T` to the one type the old version uses.
- A type is only checked if a compared function mentions it. Moving a type to another module changes the signature.
- A signature with a [stored function](#stored-functions) stops the comparison.
- Two contracts that say the same thing in very different ways can end as `unknown`.
- Two [recursive definitions](#recursive-functions-in-contracts) count as the same only if they match word for word, apart from names. The error shows small arguments where they differ, if it finds any.

The [tests](../lab/test_baseline.py) generate 100 pairs of small contracts and check each verdict against a full table of their inputs and outcomes, with Z3 and without it. They do the same for every pair of four claims about each output stream.

[`slop changes`](../tools/changes.md) uses the same contract comparison across whole projects, covering private functions, imported modules, renamed or moved declarations and `where` clauses on types. It doesn't yet use the rules for [bits at any position](#bits-at-any-position) when comparing contracts, so it can say `Can't tell` for a change that `--baseline` accepts.

### Return values and writes

A call can return a value and change one or more arguments. Each argument runs once, from left to right. Once a call reaches a writable argument, the compiler rejects any later access to an overlapping place during that call. Earlier reads keep their values. The verifier [collects the results](../lab/contracts.py) and applies all the callee's promises together. In those promises, `out` is the returned value and `old(x)` refers to the argument at the start of the call.

Only the selected branch of an expression changes the caller's state. An early return or a failed `?` keeps the writes made so far and skips the remaining operands. The [tests](../lab/test_mut_contracts.py) check that a failed call can update the cursor, that disjoint fields stay independent and that every output of a public function matters to its contract.

[Try a cursor update](../examples/contracts/README.md#prove-a-cursor-update). The [linked code check](#local-state-in-linked-code) covers internal mutation, and a WebAssembly library can also export functions with [writable byte slices](#writing-into-a-slice). It still excludes exported functions with any other writable argument.

## Source proof certificates and local search

### Source proof certificates

[Save a proof](../docs/verification.md#save-and-replay-a-proof) with `./slop certify`. The [driver](../tools/certify.py) runs the same whole-program checks as a verified build, including preconditions, termination, bounds and the checks for empty domains and vacuous contracts. It uses no proof cache. The checker supports linear integer arithmetic, Booleans, [reads from typed slices](#slice-certificates), [bounded quantifiers](#range-certificates), [immutable byte strings](#byte-certificates), [bits at any position](#bits-at-any-position), [sequential output](#output-certificates), [owned vectors](#vector-certificates), [byte counts](#byte-count-certificates), [products of variables](#product-certificates), [division by a variable](#division-certificates) and [parallel folds](#parallel-certificates). A program that verifies normally can still fail to produce a certificate within the search budget.

The [certificate](../lab/certificates.py) identifies the target, word width, entry point and ordered contents of all modules. It has one entry per question, including queries that do not count as source obligations. When writing a proof with Z3, the [expression reader](../lab/integer_terms.py) takes each question from the verifier. During replay, a [second expression builder](../lab/replay_terms.py) reconstructs the same questions using only Python’s standard library. Both use the same Slop rules for calls, control flow and contracts. The file cannot supply a replacement premise or goal.

- A **witness** supplies a value for each variable. The checker verifies the entire question with those values. For instance, `n=0` shows that the precondition of [the increment example](../examples/contracts/increment.slop) admits at least one input.
- A **refutation** shows that a proposed counterexample is impossible. In the same example, `n<255` implies `n<=254`. An overflow in `n+1` would require `n>=255`. Adding those bounds gives the contradiction `0<=-1`.

The [integer checker](../lab/integer_kernel.py) follows both sides of every case split. It checks Boolean clauses and combines inequalities with positive integer multipliers. It can divide through by a common factor and round an integer upper bound down. For floor division by a positive `d`, the quotient `q` is the unique integer satisfying `0<=n-d*q<d`. The [search procedure](../lab/integer_search.py) proposes steps. Before saving, the driver checks the steps and repeats the entire verification with the replay expression builder. Both runs must agree on the revision, modules, generated C, functions and target.

Before it looks at any evidence, the checker looks at the [shape of the question](../lab/integer_kernel.py). Every operator needs operands of the right type, and they must come before it in the list. Every range index must sit inside its range. An unknown integer or Boolean has only one entry in the list, however often it is used. If a builder made two entries for one unknown by mistake, a file could give it two values and prove `a < a`. The expression builders guarantee all of this today. If a mistake in one of them breaks it, the proof is refused. The [tests](../lab/test_integer_kernel.py) hand the checker badly built questions to make sure of that. The checker can't notice a question that is well built but asks the wrong thing.

Replay needs no solver installation. It trusts the compiler front end, the source rules, the expression builder, the translation to clauses and integer bounds, and the checker. It makes no guarantees about a compiled executable. The [tests](../lab/test_certificates.py) replay proofs after moving the files and reject changed inputs, missing questions and invalid steps. The [arithmetic tests](../lab/test_integer_kernel.py) compare the two expression builders and check the results against direct enumeration.

`make check-certificate` first builds and checks native proofs for the filter and the [TypeScript reader](../examples/contracts/README.md#prove-the-typescript-reader-from-source), along with a WebAssembly proof for binary search, all without Z3. It then [replays every saved proof](../tools/replay_proofs.py) in the repository using Python’s isolated mode with site packages disabled. Each proof identifies its sources by content, and the script uses that to locate them. A proof fails if a source has changed or is missing, or if the proof is named after a different file beside it. The script reads the target and any library function from the proof itself. WebAssembly proofs replay on both 32-bit and 64-bit hosts. The script skips native proofs for the other word size and lists them by name. After a deliberate change to the filter or its imports, regenerate its proof with `./slop certify examples/contracts/service.slop --target wasm32-wasi -o examples/contracts/service.proof` and run `make check-certificate` again.

### A proof of the kernel's rules

The checker for saved proofs is called the proof kernel. [One page](proof-kernel.md) describes all of its rules and says why each one is right. Those rules now have a [machine-checked proof](../proofs/kernel/README.md) in Lean 4. That proof covers a second checker that follows the Python kernel rule by rule. If that checker accepts a refutation, no assignment makes the question true. If it accepts a witness, some assignment does.

[Run `make check-kernel-proof`](../docs/verification.md#check-the-proof-kernel-itself) to check it all. The target builds the proof with a pinned Lean release and lists its axioms, which are statements a proof assumes. It also checks that the compiled checker runs the code the proof covers. Then it [replays every saved proof](../tools/check_kernel_proof.py) in the repository, writes down each question and has the proved checker decide it again. All answers must be yes. A [fixed set of questions](../proofs/kernel/cases.json) with mostly bad evidence makes sure it can also say no. The [tests](../tools/test_kernel_proof.py) break a rule, leave a gap in the proof, swap the checker's code and damage a certificate. Each time, the target fails.

Python builds the questions from your source, and the native Slop kernel checks the evidence for each question, including its witnesses and refutations. Lean proves the rules for a separate checker. It does not prove the native binary or the Python code that builds the questions.

What a reader of a saved proof still trusts:

| Part | What we know about it |
| --- | --- |
| `slopc`, the source rules, the models of the runtime and the expression builder | Tests and review. This code decides which questions to ask, and it is much larger than the kernel. |
| The Python and native Slop kernels | Lean proves the rules for a separate checker. Apart from limits on size and work, tests found no difference between these kernels and the proved checker. |
| Python, its standard library and the computer | Nothing. |

For the saved proofs in this repository, the proved checker can replace the Python kernel in that list. Then you trust Lean and [a few files](../proofs/kernel/README.md#what-you-still-have-to-trust) instead. They define a question, state the theorems, read the questions and run the check.

The theorem also covers the extra rules for linked code, but those checks keep no evidence. So only a few fixed questions and the proof connect the two checkers there.

### Local proof search

With [`--no-z3` on a build](../docs/verification.md#build-without-z3-or-a-saved-proof), the driver serializes the proof in memory. It asks the compiler for a fresh tree, regenerates the questions and checks every step. It compares the revision, modules, target, word size, function reports, obligation count and generated C digest across the two runs. Only the replayed tree supplies the C code for the build. There is no proof file to keep in sync.

In the JSON report, `certificate.replayed` is true, `certificate.generator` names the search procedure and `certificate.sha256` identifies the bytes replayed. When you use `--proof FILE`, the report identifies the saved file with `certificate.path`. Both routes keep source checks separate from any [proof of the linked code](#verified-builds).

With [`certify --no-z3`](../docs/verification.md#make-a-proof-without-z3), both proof construction and replay use the [same expression builder](../lab/replay_terms.py). The [search procedure](../lab/integer_search.py) tries small assignments and uses back-substitution to recover values from integer bounds. Rounding can lose a divisibility condition. In that case the search can split a short interval and try each side.

A proposed witness has to satisfy the entire question, including every constraint on reads from the same slice. Failing to find a witness proves nothing. To rule out every possible assignment, the search must produce a refutation that the [checker](../lab/integer_kernel.py) can derive from the original question. Search and replay have separate work limits. If either fails, the driver leaves the previous file in place.

For [bounded ranges and byte strings](#range-certificates), the [local search](../lab/local_ranges.py) uses the cells it has seen to propose values for the entire array. It then tries to prove that no index can violate the claim for those values. A single bad cell can invalidate the witness even if the first search missed it.

When several branches rely on the same arithmetic contradiction, Slop can derive it once and use it again. The proof records how to reach that contradiction from the original bounds and how the remaining cases close. The [range checker](../lab/range_kernel.py) checks each step.

The certificate format is unchanged. In the JSON report, `certificate.generator` is `integer_search` for scalar and slice proofs or `local_ranges` for proofs involving ranges, bytes, output, vectors, byte counts or [bits at any position](#bits-at-any-position). Product proofs use the same choice of generator. The tests [compare its questions with Z3's](../lab/test_certificates.py), reject bad suggestions and [check small formulas by enumeration](../lab/test_integer_kernel.py). The compiler, source rules, expression builder and checker remain trusted.

[Focus edits](../tools/focus.md#prove-edits-without-z3) use a separate proof scope. The native compiler supplies the proposed source and checked tree in one snapshot. Focus rebuilds each question from that snapshot for replay, then confirms the on-disk revision, including imports. The proof records `focus` in its unit descriptor. A build rejects that descriptor even if the source, word size and entry point match. [Tests](../lab/test_local_focus.py) cover stale imports, missing evidence and independent edits in a session.

### Counterexamples from local proofs

When the checker finds an input that violates an obligation, Slop can [show the failing values](../docs/verification.md#read-a-counterexample-without-z3). The [diagnostic code](../lab/local_witness.py) uses the assignment the checker already accepted. It follows the active variant, restores slice indices and evaluates byte predicates on the complete array. For large slices it shows a default and up to 256 exceptions. If the values do not fit, it marks the contents as symbolic.

Read `witness` in the JSON report to see what the example establishes.

| Value | What to check |
| --- | --- |
| `input` | The function’s inputs, the failing call’s arguments or the computed result. |
| `induction` | The state in `loop_heads` satisfies the invariant. An actual run may never reach it. |
| `contract` | A helper’s contract allows this result. Check `replay.status` to see what its proved body does. |

For a contract witness, Slop evaluates the helper equations with the same inputs. `reproduced` means the obligation still fails. With `not_reproduced`, check `replay.difference` to compare a result the contract allows with the value the helper computes. `unknown` means replay could not decide, for example because it reached a loop. The original proof still fails in all three cases.

This extra work runs only after a failure. If Slop cannot display an example, it keeps the original error. [Replaying a saved certificate](#source-proof-certificates) never starts a new search for diagnostic values.

### Slice certificates

The [window example](../examples/contracts/README.md#replay-a-proof-about-a-slice) uses `slop-slice-1`. It covers read-only slices of signed and unsigned integers in the [slice proof model](#read-only-slice-contracts). The spelling `[u8]` means `Bytes` and uses a separate model. Naming a subrange retains its loan checks and shares the original storage.

Each proof question has a finite number of reads, even when a slice length is symbolic. The [checker](../lab/slice_terms.py) gives each distinct read an integer value. Whenever two reads from the same input could point to the same cell, it requires equal indices to produce equal values. It can skip this check for different constant offsets from the same starting position. Every index includes the starting offsets of its enclosing subranges, and one read can supply the index for another.

Every real array follows these rules. If a witness gives consistent values for the observed cells, filling the rest with zero yields an array that satisfies the original question. Different inputs can always have separate arrays. The proof still checks every index and the element type's range. It assumes the caller provides valid storage.

Both the writer and the reader reconstruct the rules from the program. The certificate binds each question to its original indices and array identities. The expanded question must fit the integer checker's limit of 4,096 nodes. The [tests](../lab/test_slice_certificates.py) cover shared cells, independent slices, both target widths and forged witnesses.

### Range certificates

The [first maximum](../examples/contracts/README.md#find-the-first-maximum) example uses `slop-range-1`. It can check `all(lo,hi,|i| P(i))` even when the range length depends on an input. Slop rewrites the range as a condition `B(i)` for any integer `i`. It says that if `lo<=i<hi`, then `P(i)` holds.

The [range checker](../lab/range_kernel.py) gives each universal claim a Boolean `q`. For a nested claim it also tracks which values the surrounding indices have. The [search](../lab/range_search.py) can request two kinds of steps.

- If `q` holds, `B(t)` holds for any integer `t`. The file can suggest an existing integer expression or a literal.
- If `q` is false, there must be an index `k` where `B(k)` is false. The checker creates a fresh symbol for that possible counterexample. Two different claims may fail at different indices. The file cannot choose `k`.

The checker takes every predicate from the source. Any assignment that satisfies the original question can be extended to satisfy these rules. If the [slice](#slice-certificates) and integer checkers refute the resulting question, the original question has no solution. Checking a few individual indices cannot prove a universal claim on its own.

To establish that an input exists, the file supplies a complete assignment. Each array has a default value and a sorted list of positions where its value changes. These define a value at every integer index. The checker substitutes the assignment and refutes the **negation** of the question. This catches a single bad cell even in a range of length `2^63`.

The checker allows up to 16 nested indices, 512 steps for instantiating ranges and 256 changes per array witness. The integer and total work limits still apply. An exhausted search leaves the last good proof in place. [Tests](../lab/test_range_certificates.py) compare against direct enumeration, check distinct counterexamples for nested claims and reject a change to the tie rule.

### Byte certificates

[Binary search](../examples/contracts/README.md#build-a-byte-search-without-z3) uses `slop-bytes-1`. A byte string has a length, a starting offset and an array of integers between 0 and 255. The checker uses the [same rules](#byte-strings-and-bounded-quantifiers) as ordinary verification for byte predicates, searches and stdin. The implementations of the runtime primitives and the input driver remain trusted. A caller still needs to supply valid storage, and a program reading stdin still assumes a successful read.

Both expression builders preserve reads through choices and updates. Reading a literal at position `i` selects the byte stored at `i`. When a program chooses between two slices, the original branch condition determines which array and offset to use. The [range checker](../lab/range_kernel.py) reconstructs the read before checking the integer steps. A certificate cannot replace the literal or choose a branch.

A case split can involve many comparisons between indices. The [proof writer](../lab/range_search.py) can suggest a subset of the original clauses that already leads to a contradiction. Removing clauses makes the question easier to satisfy. If the subset is impossible, the full question is impossible too.

The writer can also flag a group of integer bounds that cannot hold together, such as `x<=2` and `x>=5`. The [integer checker](../lab/integer_kernel.py) verifies the arithmetic before using that fact in other branches. Each bound must come from the question, with the indicated sign. The checker must still refute every remaining case. [Tests](../lab/test_byte_certificates.py) change the signs, remove evidence, exercise all eight search primitives and compare the compiled binary search to a linear scan.

### Output certificates

The [first-line proof](../examples/contracts/first_line-wasm.proof) uses `slop-output-1`. It covers [sequential writes](#output-contracts) and the checks on ordinary byte strings. A program can make separate promises about stdout and stderr. Each helper’s output contributes to its caller’s stream in call order.

To read a byte from two joined strings, the [range checker](../lab/range_kernel.py) plugs the requested index into the joined array’s definition. An index below the first string’s length reads from the first string. At the boundary, the read starts at position zero of the second string. Each read also includes its source slice’s starting offset. Nested joins and quantified indices keep their own bindings.

The [source rules](../lab/byte_logic.py) can cancel identical prefixes and suffixes on both sides of a byte-string equality. If both sides print the same number and newline at the end, the proof can focus on the bytes before that number. The checker still has the full arrays for indexed reads. Decimal literals use their ASCII spelling.

[Tests](../lab/test_output_certificates.py) check both sources of proof steps, reject a missing newline and compare the compiled program’s output with the expected bytes. The source proof assumes successful reads, writes and flushing. It trusts the runtime implementations and leaves the linked I/O instructions unchecked.

### Vector certificates

A `slop-vector-1` proof checks [vector contents and bounds](#owned-vectors) and includes the [storage model](../lab/prove_vector.py). It has 25 claims, or 27 if a function takes a [writable slice](#writable-slices). For each claim the checker needs two answers. A witness shows that the premises can hold. A refutation rules out every violation. Both certificate writers use [local search](../lab/integer_search.py) for these questions. Replay checks the evidence without rerunning the search. The report includes these 50 or 54 questions in `certificate.questions` and lists their count separately in `certificate.model_questions`.

Two claims apply only to a writable slice. A range of one stays inside its allocation, and so does each element written through it. Four claims cover byte offsets for an arbitrary element width. For example, if `0<=i<cap` and `width>0`, the entire element at `i` fits because `i*width+width<=cap*width`. The [checker](../lab/product_kernel.py) expands products and treats `x*y` and `y*x` as the same integer. When both expressions are at most zero, their product is at least zero. These bounds can allow extra assignments, so a contradiction still rules out every real counterexample. For a witness, the checker evaluates the original multiplications.

The other 21 claims check growth, access, slicing, reset, byte extension and snapshots for the target width. The [tests](../lab/test_vector_certificates.py) reject corrupted evidence and changes to the helpers or their model. Allocation success, the translation of the C helpers into arithmetic and the compiled instructions remain assumptions. The native compiler and the [second ownership check](../lab/loan_check.py) still enforce the loan rules.

### Byte count certificates

For a byte `c`, let `P(i)` count the copies of `c` before position `i`. Then `count_byte(s[lo..hi],c)` is `P(hi)-P(lo)`. The [tree reader](../examples/contracts/README.md#prove-recursion-across-files) adds the counts for two children and the separator between them. Each shared endpoint cancels. Crossing a single byte adds one exactly when that byte matches `c`.

A `slop-count-1` certificate uses two rules for different questions.

- **Can we rule out a violation?** The [checker](../lab/count_kernel.py) can leave counts unknown, cap a count’s growth by the distance between two positions, or inspect up to eight consecutive bytes per interval. A contradiction under these weaker constraints rules out every real violation.
- **Does a particular example work?** A witness fixes the whole array. The checker counts each run of equal bytes, including any changes from vector updates. It can also read a computed prefix of up to 128 bytes when its endpoint is known. These limits apply to proof steps. A single run can span more than a million input bytes.

This distinction matters even with Z3. Suppose a contract allows any result unless the input is `"aa"` and the number of `a` bytes differs from two. Loose bounds might allow a count of one. The actual input rules that out, so the contract allows every result. Slop now requires a checked example before it accepts a byte count as evidence that a contract restricts the result or a writable output. If the check cannot finish, Slop cannot certify the claim.

[Tests](../lab/test_count_certificates.py) cover the two-byte example, changes to saved witnesses, bound indices, nonzero slice offsets, loop invariants and recursion across files. The [search procedure](../lab/local_ranges.py) can try short inputs to find a witness. It discards any proof of impossibility that relied on a search length limit.

### Product certificates

In the [area example](../examples/contracts/README.md#prove-a-product-and-a-division), each dimension lies between zero and `2^32-1`. The largest product is `(2^32-1)^2`, which fits in a `u64`. Slop checks the width of each operation, so moving the conversion after the multiplication can fail even though the function returns a `u64`.

For a `slop-product-1` certificate the [checker](../lab/product_kernel.py) expands products of sums and keeps one integer for each pair of factors. It uses four corner products to bound multiplication over two intervals. It can also combine the signs of inequalities, substitute equal factors and narrow the bounds inside a branch. For example, `i<h` and `j<w` with unsigned indices imply `i*w+j<h*w`. A candidate input must satisfy the original question with every product evaluated exactly. If the bounds are too weak to prove a claim, the checker can still stop with `certificate_open`.

For [a range of elements](../examples/contracts/README.md#convert-element-positions-to-byte-offsets), the first index might be bounded only through the last index. An `ordered` step lets the checker follow a chain such as `first<=last<=count` and compare products that already appear in the question. A nonnegative factor preserves the order and a nonpositive factor reverses it. If the sign is unknown, the checker draws no conclusion.

The checker also adds up the gaps between indices. From `first<next<=last<=count`, it gets `first+1<=count`. When `width` is nonnegative, that gives `first*width+width<=count*width`. The whole first element fits, even when its width is zero.

The checker reconstructs these comparisons from the inequalities that must hold in the current case. The proof supplies no new bounds. Older proofs keep their row numbers because only an explicit `ordered` step adds these rows. Run `make check-certificate` to replay the [byte window certificate](../examples/contracts/byte_window-wasm.proof) without Zig or Z3.

A linear solution can make an overflow look possible by giving a product a value that does not match its factors. To look for a counterexample, the checker can divide that value by one factor and round up or down to pick a candidate for the other. It checks the original question with those inputs. For a linked function, it also checks the instruction expressions before simplification. This lets Slop show a concrete mismatch when an older build of `offset_or` returns a different fallback on overflow.

The [tests](../lab/test_product_certificates.py) check ordinary, wrapping, saturating and fallible products on 32-bit and 64-bit targets. They also cover a loop that computes a square, products of slice elements and altered WebAssembly instructions. The linked checker accounts for sign extension and the unused high bits of narrow arguments. A square is always zero or one modulo four, so clearing the second bit preserves its value. Clearing the lowest bit changes the answer when the input is 1.

A source certificate covers the chosen arithmetic policy. The [linked check](#linked-integer-checks) also needs to handle the actual instructions. A compiler can still emit instructions outside that profile. For example, the checker rejects a native export that calls a separate multiplication helper.

### Division certificates

The [split example](../examples/contracts/README.md#prove-a-product-and-a-division) returns either a pair of integers or a specific error. A `slop-division-1` proof checks that every path reaching `n/d` or `n%d` has a nonzero divisor and a representable quotient. The two error paths skip the arithmetic. Changing the guard can expose a real input that traps.

The [checker](../lab/division_kernel.py) relates the quotient `q` and remainder `r` by `n == q*d + r`. Signed division rounds toward zero. The magnitude of the remainder is smaller than that of the divisor, and a nonzero remainder has the dividend’s sign. The checker derives these bounds separately for each sign combination. In a contract, `/` and `%` use floor division and require a positive divisor. Use `trunc_div` and `trunc_rem` to specify signed machine results.

The proof of safety is separate from these arithmetic rules. For instance, `y==0 || x<=255/y` protects the division and proves that a product of two bytes fits in a byte. Reversing the two tests can divide by zero. When checking a witness, the [evaluator](../lab/integer_kernel.py) leaves undefined terms unknown. A guard can make an undefined term irrelevant. The witness cannot rely on its value.

One assumption about such terms remains. Equal operands can share one quotient, even where the divisor could be zero. So for `y=0`, the checker treats `x/y` as some fixed but unknown number for each `x`. The source rules ask for a separate proof that every divisor is valid.

Division can also show that a loop terminates. When a loop runs while `n>0` and updates `n=n/d` with `d>1`, each step cuts `n` to at most half its previous value. With `d==1`, the counter can stay at one forever. The [division tests](../lab/test_division_certificates.py) check both cases.

### Parallel certificates

For a native `slop-parallel-1` certificate, Slop checks the worker contract for every permitted chunk. The [caller](../lab/chunk_logic.py) needs a separate proof before it can use an exact total such as the number of newline bytes. The same rule applies before it can treat ordered output as a copy of the input. The certificate records those checks alongside the other source obligations.

The [count](../examples/contracts/parallel_count-native.proof) and [echo](../examples/contracts/parallel_echo-native.proof) examples each include the 19 claims about [partitioning and publication](#parallel-chunk-proofs). The [supervised count](../examples/contracts/supervised_count-native.proof) adds 17 claims about messages and 11 about [accepting a worker’s reply](#supervised-chunk-results). Each claim takes two questions. Can the premises hold? Can they hold while the claim is false? The checker requires a witness for the first and a refutation for the second.

The [tests](../lab/test_parallel_certificates.py) compare the questions at both word widths, interrupt workers before and after acknowledgement and reject damaged proofs before linking. They also check that a runtime change during proof generation leaves the old file intact. The proofs rely on the reviewed models matching the native runtime. They assume valid storage and synchronization, along with successful allocation and I/O where needed. Worker scheduling and eventual completion remain outside these proofs.

### Proofs with many branches

In a larger proof such as the [TypeScript UTF-8 reader](../apps/ts/README.md#what-the-reader-proves), these arithmetic contradictions can settle the remaining Boolean cases. In a tree of case splits, the checker requires both branches of every split.

The [local search](../lab/integer_search.py) expands a condition when a branch needs it. For instance, to show that `a && b` is false, it can try just `!a`. It also tracks bounds of the form `y <= x + c`. If following a chain of bounds gives `x <= x - 1`, the search records the integer steps that prove the contradiction. The checker rebuilds the original clauses and checks those steps without running the search.

The writer can also share steps across branches using **resolution**. Suppose we know `a or b` and `!a or c`. Whichever value `a` has, `b or c` must hold. A step names two earlier clauses and the signed term to remove. The [checker](../lab/integer_kernel.py) finds that term in the first clause and its opposite in the second. It keeps every other alternative. A proof succeeds only when the last step leaves no alternatives.

The local search initially gives each read a separate value. If two reads of the same array disagree at the same address, it adds a constraint for that pair and tries again. For a refutation, the writer can pick just the [pairs of reads](../lab/slice_terms.py) it needs to rule out a counterexample. The checker looks up both reads and rebuilds the rule that equal indices into the same array give equal values. Leaving out a pair allows more possible counterexamples, so ruling them all out still proves the claim. Witnesses need consistent values for every read, so the checker rejects a list of selected pairs in a witness.

[Tests on the scanner’s proof](../lab/test_ts_proofs.py) drop a branch, flip a sign in a resolution step and change a read index. Each edit must stop replay.

A function with several early returns can build a large conditional expression inside a quantified claim. When the solver cannot decide a postcondition directly, the [verifier](../lab/contracts.py) can check the same question under each of the first eight return conditions. It also checks the case where none of those conditions holds, covering the final expression and any remaining returns. Each query keeps the full set of facts and the same resource limit.

Every case must rule out a counterexample, and an unresolved case still blocks the proof. A [saved proof](../lab/test_range_certificates.py) has to justify the original postcondition in one piece. Replay never relies on the choice of return conditions.

### Builds with a saved proof

[Pass a source certificate](../docs/verification.md#build-with-a-saved-proof) to `check`, `build` or `run` with `--proof FILE`. Slop regenerates and checks every source question before releasing the corresponding C to the compiler. The driver checks the proof file again after linking, along with the source revision and the C and verification records. A stale proof or failed check stops installation. The [tests](../lab/test_proof_build.py) change a certificate during linking and substitute an executable with the wrong exit status.

For a command eligible for a native instruction check, the [exit checker](../lab/certified_exit.py) uses the entry contract to find an allowed result as a witness. It checks that witness and asks the integer checker to rule out every other low byte. This extra arithmetic search runs locally without Z3. Two checked witnesses with different low bytes show that the contract leaves the exit status open. Slop then [checks the body](#native-command-proofs). An inconclusive search still stops the build. Pass `--hosted` for a native build with only a source proof.

### Match generated code to a module

A standalone library proof covers the source files checked together. An application that imports the library may use different types, specializations or recursion guards. To compare the two translations, the [native compiler](../bootstrap/README.md#find-the-source-of-generated-c) records which module produced each range of C, including type layouts, declarations, wrappers and function bodies. It reads the offsets directly from the output buffer and leaves the C unchanged.

The compiler checks that the ranges cover all the code between the shared headers and the program driver. A map alone proves no contracts. The compiler and its assignment of ranges to modules remain trusted.

### Check selected libraries

With [`--no-verify --module-proofs LIST`](../docs/verification.md#check-selected-libraries-in-a-larger-program), the [driver](../lab/module_proofs.py) checks each listed library and its dependencies. It reports source verification for those files and lists every remaining file as unverified. This mode checks neither the application's behavior nor the linked instructions. It cannot satisfy `--require-code-proof` or use a cached translation.

The driver matches the source paths, exact source bytes, target width and shared headers. For each file, it compares every section of C code in order, allowing only the compiler's module numbers to change in qualified names. It then [drops overflow checks](#in-a-partly-verified-program) in the proved functions and leaves the application's own code untouched. A different specialization or a new wrapper can stop the build, even if the change would have been safe. The driver adds the library's C target checks and confirms the proof files, module list, compiler, import graph and generated C again after linking.

A caller outside the proof can import a dependency directly, so **every public function** in the checked files must work without a precondition. Calls to private functions still have to prove their preconditions. This mode excludes effects, callbacks that could introduce new call targets and recursion that would need a stack budget shared with the caller. It assumes well-typed inputs and the usual behavior of the runtime, compiler and linker.

The [tests](../lab/test_module_proofs.py) change a private helper's C, remove a proof step, give a dependency a public precondition and edit inputs during linking. They also check that an explicitly unverified caller can break its own contract without receiving a verified verdict.

## Linked-code and binary proofs

### Exact export results

A [native library](#native-library-proofs) or [WebAssembly export](#webassembly-code-proofs) passes only if it returns the same value as the checked Slop function for every argument allowed by the interface. This applies to new builds and to `--recheck`, including builds with a saved proof or `--no-z3`. The [retry example](../docs/libraries.md#catch-a-stale-binary-even-when-the-contract-still-holds) shows how a source edit can preserve the contract and still change a result.

The [checker](../lab/exact_result.py) first checks the linked result against the declared postconditions. The JSON field `executable_proof.functions[].result_check` records how it establishes agreement with the source.

| Value | What the checker establishes |
| --- | --- |
| `definition` | A clause such as `out==x+1` fixes the result directly. The other side of the equality cannot mention `out`. |
| `unique_contract` | Two different results cannot satisfy all the clauses for the same input. This handles the [midpoint](../examples/contracts/midpoint.slop), which specifies rounding with inequalities. |
| `body` | The checker substitutes the actual arguments into the source proof's symbolic result and compares it with the value returned on every reachable instruction path. |

The interface takes scalars and returns one. On WebAssembly it also takes [byte slices](#reading-a-slice), and it can [write into them](#writing-into-a-slice). For a function that writes, only `unique_contract` counts, and it has to determine every byte of each writable slice as well as the result. A clause such as `out==x+1` says nothing about those bytes. Inside the function, the checker follows loop-free calls through records, tagged unions, `Option` and `Result`, including local writes. It gives each call its own bindings and matches records and variants by declaration. The [retry delay](../examples/contracts/README.md#check-a-retry-delay-through-two-helpers) uses a private record, a parser that can fail and an optional delay.

In the proof, a `None` still has a slot for the missing value. Each call gets a fresh, arbitrary value for every unused slot. Before replacing those placeholders with constants, the checker proves that their values cannot change the final answer for the same inputs. [The tests](../lab/test_structured_results.py) cover a helper whose answer depends on an unresolved value and check that two calls with identical inputs keep those values separate.

Missing equations, unsupported values and exhausted proof budgets can stop the check. A postcondition that fixes the result can make a body comparison unnecessary. Plain source verification still permits a contract with several possible answers.

The [tests](../lab/test_exact_result.py) check stale code against a fresh source proof, identical results from different instructions, and a mismatch that only appears when a byte argument has nonzero high bits. This proof concerns the observable scalar result. It does not cover timing, allocation, binary provenance or the rest of the caller.

### Linked integer checks

[Use a saved source proof](../examples/contracts/README.md#check-every-input-without-z3) with `lib` or `wasm`. The driver first checks the source certificate. Then it reads the linked instructions and builds fresh questions about the return values and possible traps. The source certificate cannot answer those questions. In a JSON report, `executable_proof.checker` is `integer_kernel` when this check succeeds.

The [integer checker](../lab/linked_integer.py) uses the same input widths, instruction models and contracts as the ordinary linked-code checks. Its [search procedure](../lab/integer_search.py) can narrow the range of an intermediate value using known bounds on the operands. Each new bound needs a proof. If the search finds a possible failing input, the checker tests that input against the original question before reporting it. [Tests](../lab/test_linked_proof.py) reject a wrong witness, an invalid derivation and a one-value error in the status filter.

The linked instructions have to fit the supported integer rules. Some valid source programs compile to code that needs additional reasoning, such as a variable bit mask. An unsupported instruction or an inconclusive check stops installation. Omit `--proof` to use the regular Z3-backed source and code checks.

#### How the compiler checks a product

Suppose a function accepts two `u64` dimensions and multiplies them only if both fit in 32 bits. The compiler can replace the two comparisons with `(w | h) < 2^32`. Any high bit set in either dimension survives the OR. The [checker](../lab/machine_words.py) uses this fact only for the value produced by that instruction. A [test](../lab/test_machine_words.py) overwrites part of the register before a second comparison to make sure the old result cannot carry over.

GCC can also widen two unsigned bytes and use signed division to check for overflow. For a positive divisor `d`, checking `x <= 255/d` means the same thing as checking `x*d <= 255`. The [instruction checker](../lab/division_kernel.py) tracks how division rounds toward zero and how multiplying by a negative divisor flips the inequality. The check for division by zero is separate. These extra facts apply to the linked instructions, so existing source proofs keep their original step numbers.

The [tests](../lab/test_product_certificates.py) check saturation for `u8`, `u16`, `u32`, `u64` and `usize`. One test changes the machine instruction that selects the maximum from `>` to `>=`. For `1 * 255`, both paths return `255`. Checking a value just inside the limit catches the bug, since the altered function returns `255` for `1 * 254`.

#### Signed products in the linked code

For signed bytes, `16 * -128` is below the minimum. Saturation returns `-128`, wrapping gives `0`, and fallible multiplication reports overflow. A caller can choose its own fallback. The [tests](../lab/test_signed_products.py) check these policies in actual linked functions. They also change a saturation contract to a promise to return zero on overflow. Slop checks the new source, then catches the mismatch when it rechecks the old binary.

A compiler can choose the saturation limit by comparing the sign bits of the inputs. For example, after two 16-bit values have been sign-extended to 32 bits, an XOR followed by an arithmetic shift of 15 places leaves either all zeros or all ones. The [native checker](../lab/x86_proof.py) tracks which bits were extended. A later write can invalidate that information. The checker also handles the register form of [`btc` with an immediate bit index](https://www.felixcloutier.com/x86/btc), which flips one bit and copies its old value to the carry flag. Intel says the zero flag survives this instruction, but AMD leaves it undefined, so the checker rejects code that reads it.

A [test](../lab/test_native_words.py) compares the checker against real hardware. It builds about 1,200 short functions from random instructions and runs each one on the computer's own processor. The registers, flags and traps have to match what the checker predicts. Running the code can't show whether it depends on a flag left undefined by a manual, so the test lists those flags separately.

The [WebAssembly checker](../lab/wasm_proof.py) can keep paths with different signs separate at a block boundary. It starts with one pass through the function and can make up to 15 extra passes from block boundaries. After that, it combines remaining states under their branch conditions. It must still prove that every input is covered and that each return satisfies the contract.

During an ordinary build, the [linked checker](../lab/codeproof.py) can prove a product claim by building an integer refutation and checking it independently. The optional JSON field `executable_proof.integer_refutations` counts these checks and any [proofs of uniqueness or independence from unused slots](#exact-export-results) made by the integer checker. Z3 handles the remaining obligations. If Z3 can't decide one for a function without slices, the integer checker tries it too. With `--no-z3` or a saved proof, the integer checker handles every linked obligation. Either way, an unresolved obligation stops the build.

#### Checking division by five

The TypeScript parser stores each list in five words. Its [`list_id` function](../apps/ts/positions.slop) divides the number of words by five to find the next list number. A C compiler can turn this division into a multiplication by a large constant followed by a shift of the upper half of the product.

The [x86-64 checker](../lab/x86_proof.py) tracks both halves of a signed or unsigned product, including which bits of the destination registers survive a short write. It checks the carry and overflow flags and rejects branches that depend on undefined flags. To prove that the instructions compute the right quotient, [proof search](../lab/integer_search.py) can replace `x` using an equality like `x==5*q` before eliminating `q`. That keeps the fact that `x` is divisible by five. The checker verifies each substitution with the existing integer rules.

Run `make check-ts-positions` on 64-bit Linux. On ARM64, use GCC because the checker can't prove what Clang writes there. The command builds a separate shared library from the parser's position module, proves all eleven exports, and rechecks the file without loading it. When the compiler uses this sequence, the [test](../lab/test_linked_proof.py) also flips one bit of the multiplier and requires the check to reject the altered code with a concrete failing input. The instruction proof covers this separate library. The [`sts` build](../apps/ts/README.md#what-the-reader-proves) checks the source proofs and generated C, and it still trusts the C compiler.

For a [signed day count](../examples/contracts/README.md#split-a-signed-day-count), the compiler can multiply by a negative constant and adjust the result using the sign bit. Shifting a word right until only the sign bit remains gives zero or one for a logical shift and zero or minus one for an arithmetic shift. The [instruction tests](../lab/test_machine_words.py) check both operations and the flags they set at all four widths. The [word simplifier](../lab/machine_words.py) keeps small negative multipliers intact. Rewriting them as large positive numbers can make the proof harder even when the low bits match.

#### Ranges in linked code

[Counting complete pairs](../examples/contracts/README.md#count-complete-pairs) checks a range up to the value the instructions return. Slop accepts `all` in the contracts of scalar exports and in the contract for a command's exit status. The restrictions on the executable body and the calling convention still apply. For example, the [slice scan](../examples/contracts/max_index.slop) has a source proof. The linked checkers cannot accept it because it reads 32-bit integers.

Without Z3, the [search](../lab/linked_ranges.py) uses integer bounds and Boolean assignments to suggest [range instances](../lab/range_instances.py). The [range checker](../lab/range_kernel.py) has to prove that no failing input exists or verify a complete counterexample. The instructions determine the question. A source proof, an unchecked suggestion or an exhausted search cannot establish the answer.

The [tests](../lab/test_linked_ranges.py) change the instructions to count too many or too few pairs. They also check that a quantified index keeps its own scope when Slop simplifies the low bits of a machine word.

#### Checking every input word

The [average example](../examples/contracts/README.md#check-every-pair-of-indices) accepts two unsigned 32-bit words. Slop checks the output against the contract for every combination, including both input orders and the case where the indices are equal. It also proves that neither subtraction nor addition can reach an overflow trap.

A narrower argument, such as a byte, still travels in a 32-bit word. The upper 24 bits can have any value. For linear arithmetic, the [checker](../lab/codeproof.py) can represent the word as `lo + 256*hi`, with independent bounds on both parts. The [simplifier](../lab/machine_words.py) uses this identity to remove redundant conversions. A byte read can discard the upper bits. A division or comparison may need the entire word. Counterexamples include both the raw input words and the Slop values they represent.

The [tests](../lab/test_machine_words.py) include a function that returns the right value for all 256 zero-extended bytes and a wrong value when bit 8 is set. The simplifier is part of the trusted instruction model.

### Native command proofs

[`build` and `run`](../docs/libraries.md#check-a-native-executable) automatically check eligible commands on Linux with an x86-64 or 64-bit RISC-V processor. The [shared rule](../lab/codeproof.py) requires an argument-free entry point. The only effect it permits is [local state](#local-state-in-linked-code). Reachable functions cannot use array operations, loops or recursion. The JSON field `executable_proof.exit_check` describes how Slop determines the expected status.

| Value | What the checker establishes |
| --- | --- |
| `unit` | A `Unit` entry exits with zero. |
| `unique_contract` | Every result allowed by the postconditions has the same low byte. For example, 1 and 257 both give status 1. |
| `body` | The contract permits several low bytes. The [source equations](../lab/exact_result.py) determine which one the body returns. |

For [a command with a choice of statuses](../docs/libraries.md#check-the-exit-status-when-a-contract-allows-a-choice), Slop substitutes the arguments at each call, including any updates to local state. The integer checker verifies the proposed `usize` result against the closed expression. Slop compares only its low byte with the executable’s exit status. The checker rejects missing equations, unresolved values and exhausted budgets. A plain `check` still verifies only the source.

A [cached source verdict](../lab/proof_cache.py) contains no equation. When the exit check needs a cached function, Slop checks that function again on the current tree to reconstruct the equation. With `--cache-stats`, the optional `exit_rechecked` count shows how many cached functions needed this extra check. The [tests](../lab/test_command_result.py) change a helper and leave its contract and caller unchanged.

The launcher compiles the program body with a small entry point that takes the low byte of its result and exits. A [linker script](../tools/command.ld) produces a static ELF image without the C runtime. The launcher retains a digest of the verification record across linking. Changes to that record, the candidate C or the source revision stop the build. A cached source proof still requires a fresh check of the linked code.

The [native checker](../lab/native_proof.py) reads the ELF header and both program headers. It requires a fixed entry point, one read-only executable mapping and a non-executable stack. The allowed code sets the Linux `exit_group` number and status with two register writes and issues the system call. For status 231, the second write can copy the already known system call number. A leading `endbr64` is also permitted. On RISC-V, the code loads constants into `a7` and `a0` and issues the same call. No path can depend on the initial register values. The [tests](../lab/test_native_proof.py) change the mapping, instructions and exit values, and substitute a different program during linking.

The proof covers the observable exit of this closed command. It assumes a normal Linux loader, a processor that follows its manual, a working exit system call and no outside interference. It trusts the source checker, the binary reader and their models. It makes no guarantees about other ELF files, system libraries or code the compiler optimized away. Like the WebAssembly checker, it needs a trusted build environment.

Outside the supported source profile the standard build verifies the source and uses the C runtime. `--require-code-proof` rejects that case. If a compiler emits instructions the checker cannot validate, the build stops. You can explicitly select `--hosted` for a source-verified build with the normal C runtime. `check --recheck FILE` always requires a code proof and leaves the file alone.

### Local state in linked code

The [source verifier](../lab/contracts.py) allows a function to update a local variable or pass it to a helper with a writable parameter. It checks the loans and the helper's contract. For a linked-code check, a command takes no arguments. An exported function accepts integers and Booleans by value, and a WebAssembly library can also [read](#reading-a-slice) and [write](#writing-into-a-slice) byte slices. The function can update local copies without changing the caller’s memory.

The [shared eligibility check](../lab/codeproof.py) follows executable calls. It permits `state` and excludes all other effects, including allocation and I/O. The instruction checkers reject every read outside a slice argument and every write outside a writable one. In a freestanding build, a failed runtime check produces a trap. An executable proof must rule out every reachable trap, with two exceptions. A call stops if a [slice](#reading-a-slice) reaches outside memory or a [writable slice](#writing-into-a-slice) overlaps another one, and it may stop if the caller breaks a [promise](#promises-from-a-caller).

The [two-transfer command](../examples/contracts/balance.slop) has one observable result, its exit status. Its source proof covers the intermediate balances. To check both balances in linked code, the [exported example](../examples/contracts/README.md#check-a-transfer-in-linked-code) lets the caller choose either result. The linked proof covers all four argument words. It makes no claim about a function that receives pointers to the caller's balances.

[The tests](../lab/test_local_state.py) tighten the transfer rule from `amount<=src` to `amount<src` in both the contract and implementation. The new source passes. Checking the old library or WebAssembly module against that updated source fails when a positive transfer would leave the debit balance at zero.

### Native library proofs

[Build a shared library](../docs/libraries.md#build-a-verified-native-library) on Linux or an Apple Silicon Mac with `./slop lib`. The [driver](../tools/library.py) asks the compiler for the checked Slop tree and the corresponding C definitions without a program entry point. All loaded functions have to pass the usual source checks, including unused helpers. Public functions with outputs need meaningful postconditions. Library builds and rechecks also require proofs of every requested export in the linked file.

#### Calling from C

Export one to 64 public, non-generic functions from the entry file. The names must start with an ASCII letter. `main` and `memory` are reserved. Each function must take at most six integers or Booleans by value and return one integer or Boolean. It must handle every input. The same [limits on effects and control flow](#native-command-proofs) apply to each exported function and its callees.

For the example filter, an export named `selected` becomes `uint32_t slop_export_selected(uint32_t)`. Use `uint64_t` for 64-bit integers, including native word types. Use `uint32_t` for everything else. Narrow arguments use their low bits. Signed integers use two's complement, and signed results are sign-extended to the interface width. Any nonzero Boolean input is true. A Boolean result must be zero or one. The JSON report records the symbol name, Slop types and register widths.

#### Following a library call

The [ELF reader](../lab/elf_library.py) checks the actual mappings and the dynamic symbol lookup table. It follows each bucket and collision chain, checks the names against the request and locates each complete function in the read-only executable mapping. It rejects overlapping functions, unexpected imports, relocations, initializers and finalizers. The [linker script](../tools/library.ld) sets the supported layout. The proof covers code but not data, so Slop asks the C compiler to keep constants in the code instead of a table. Slop also turns off vector instructions, which the checker can't read.

The loader does not read the section headers, but a C linker does. The reader checks that they describe the same tables and that the file has no other sections. Without this check a linker could connect the caller to a different library.

The [instruction checker](../lab/x86_proof.py) starts with the integer arguments in the System V registers. It tracks register widths, partial writes, arithmetic flags, comparisons, conditional moves and both paths of each direct branch. A 32-bit move can copy a partially defined result. A wider add can use two known low bytes when the code only needs the low byte of their sum. The other bits and the flags for the full sum stay unknown. An AND can produce a fully known word when one operand clears every unspecified bit of the other. [The tests](../lab/test_structured_results.py) cover these cases and reject an attempt to use a 16-bit mask to justify a 32-bit return.

Branches can share an earlier return. The checker rejects a cycle on any path, overlapping instructions, a result that depends on unspecified bits or flags, ordinary memory access, calls and adjustments to the stack.

GCC sometimes places an overflow trap outside the function. The reader allows a branch there only when it lands on the two bytes of a `ud2` instruction in the executable mapping, outside the lookup tables and every exported function. The checker must prove the branch can never reach the trap. Every reachable path must return. The limits are 128 distinct instructions and 1,024 instruction visits per function. An unsupported encoding or undecided proof blocks the build.

#### Following RISC-V instructions

The [RISC-V checker](../lab/riscv64_proof.py) accepts the [integer instructions](../lab/riscv64_flow.py) of RV64GC, including multiplication, division and all of their 16-bit forms. It refuses everything else, such as floating point, vectors, atomics, fences, AUIPC and encodings reserved by the manual. A jump has to land on the first byte of an instruction that the checker has read, so no byte can belong to two instructions.

A register holds 64 bits. The calling convention sign-extends every 32-bit value to fill it, even an unsigned value, and compilers rely on that when they compare two words. The checker assumes this for each argument and proves it for each result. In a loop, it starts with the narrowest width that fits each register and widens it if some iteration needs more.

RISC-V has no flags, and its base instructions have no conditional move. Compilers compare a sum with one of its terms to detect overflow, or turn a comparison into a mask of ones or zeros. The checker recognizes these sequences and replaces each one with an equivalent condition that is easier to prove. Not every processor can load a word from an address that isn't a multiple of its size, so each wide access also needs a proof that its address is aligned.

`ebreak` and `unimp` stop a program. However, a certain shift of the zero register right before a 32-bit `ebreak` asks an attached debugger for a service instead. QEMU provides those services too. The checker refuses a library that contains this pair, even outside its code.

[The tests](../lab/test_riscv64_words.py) follow over 3,000 short programs, both with the checker and with an interpreter written from the manual. Every register and branch has to agree. A RISC-V machine or QEMU then runs the same bytes.

#### What a library proof covers

[The tests](../lab/test_library.py) exercise C callers, reuse the same bytes with changed contracts, change the machine instructions and challenge lookup and branch rules. The proof trusts the front end, the two readers, the instruction model, the platform and either Z3 or the [integer checker](#linked-integer-checks). It assumes the host resolves the named symbol from the checked file, supplies the declared argument widths and provides a valid return address and stack. It covers the interface contract and [exact result](#exact-export-results). It makes no claim about the rest of the calling program.

### WebAssembly code proofs

The [launcher](../tools/wasm.py) proves the source first. It also checks the finished WebAssembly module for a command with no arguments, no external effects, no array operations, no loops or recursion and a single proved exit status. The exit status is `main`'s result modulo 256, or zero for `Unit`. WebAssembly uses the same [exit checks](#native-command-proofs) as the native target. Outside this profile, `--require-code-proof` stops the build. Without that flag the usual source proof applies. Once a code proof starts, an unsupported instruction, inconclusive query or failed check blocks installation.

[Try the server error filter](../docs/libraries.md#prove-the-linked-webassembly). With `--export selected`, the [checker](../lab/codeproof.py) uses the original postcondition for every possible input. A compiler can implement the test by subtracting 500 in a 32-bit word and comparing the unsigned result with 100. If the comparison uses 99 instead, the checker reports `code=599` and `out=false`.

A [WebAssembly library](../docs/libraries.md#build-a-verified-webassembly-library) uses `--library NAME` to select its first export. This requires a proof of both the source and the linked code. The source proof covers the entire unit, including any `main` function. The library never runs `main`. A saved certificate must match the `wasm32-wasi` target, the library mode and the first export. Slop checks each requested function in the entry file against the linked module on every build and recheck.

#### Calling an exported function

Request a public, non-generic function by its unambiguous name. Each argument is an integer, a Boolean or a [byte slice](#reading-a-slice), which can be [writable](#writing-into-a-slice). Together they can use at most 32 machine words, and a slice uses two. The function must return one integer or Boolean, or `Unit` if it has a writable slice. A WebAssembly export can have [preconditions](#promises-from-a-caller), but a native one can't. The same [limits on effects](#local-state-in-linked-code) and recursion apply to the export and its callees. They can use loops, and they can read arrays if the export takes a byte slice. You can request up to 64 exports.

Each argument or result is a WebAssembly `i32`, except that Slop's 64-bit integers use `i64`. Narrow inputs use their low bits. Signed integers use two's complement and any nonzero Boolean input means true. A narrow result must be zero-extended or sign-extended according to its type. Boolean results must be zero or one. The checker considers every bit pattern at the interface, including high bits that make no difference to a narrow input.

#### Promises from a caller

A `requires` clause is a promise that every Slop caller proves. An outside caller can break it, and the checker assumes that some will. Only two things depend on the promise. First, the result and the final bytes of each writable slice meet the contract and match what the source produces. Second, a call with valid slices doesn't trap. The checker proves the rest for every argument:

- The call finishes.
- Every load stays inside a slice argument and every store inside a writable one.
- A slice that reaches past the end of memory still stops the call, and so does a writable slice that overlaps another one.
- The result still fits its type and fills its whole machine word.

After a broken promise, the result can even depend on the high bits that a narrow argument normally ignores.

If the finished code needs the promise to keep a load or store inside a slice or to end a loop, Slop rejects the library. The checks Slop leaves in the compiled code usually handle both. When Slop finds a failing input, the report shows it. If Slop can tell that the input breaks a `requires` clause, the report notes that too. When Slop can't show that a loop stops, the report names the function but doesn't include an input. In a JSON report, `precondition` marks each function that relies on a promise.

At least one call must keep the promise with its slices inside memory. A module can declare a memory that is too small for that. Two slices that can't overlap may even need more than the 4 GiB a 32-bit address can reach. Every careful call would then stop, and the proof would say nothing about results. Slop refuses such a library. It also refuses one if it can't find an allowed call. If a library reads slices and its memory can't grow to 4 GiB, the printed result states the limit.

#### Reading a slice

A `[u8]` or `Bytes` argument arrives as two `i32` words: the address of its first byte and its length. The launcher wraps the function in a short range check. It adds both words in 64-bit arithmetic and traps if the slice reaches past the end of memory. The checker does not trust this wrapper. It checks the wrapper's instructions along with the rest.

The [checker](../lab/codeproof.py) models memory as one array of unknown bytes. Its size is also unknown because a caller can grow it between calls, up to 4 GiB or a smaller maximum that the module declares. Slices can sit anywhere, and read-only ones can overlap. In the contract, `src[i]` means the byte at the slice's address plus `i`.

An `all` range uses indexes, and the instructions use addresses. To connect them, the checker [rewrites the range](../lab/address_ranges.py) using each byte’s address as the index. The offset must stay fixed across the range. Inside a nested range, Slop tracks which index each expression refers to. This rewrite is part of the trusted instruction model.

- Every byte of every load must lie inside a single slice argument. This includes wide loads and loads whose result the code throws away.
- If a slice goes outside memory, the function must trap before it reads anything. Its instructions cannot trap for any other reason, unless the caller breaks a [promise](#promises-from-a-caller). An engine can still stop a call on its own, for example when it runs out of stack.
- `memory.grow`, shared memories and data segments are rejected. So are stores, unless the function takes a [writable slice](#writing-into-a-slice). Nothing else can change the bytes during a call.

The [tests](../lab/test_wasm_memory.py) shift an address, widen a load, drop a range check and let a 32-bit sum wrap. They also make hundreds of small edits to a working function. Every edited module that the checker accepts has to agree with a real engine at the edges of memory.

#### Writing into a slice

A `mut dst:[u8]` argument uses the same two words. The [checker](../lab/codeproof.py) adds these rules to the ones above.

- If a writable slice shares a byte with another slice, the function must trap before it reads or writes anything. An empty slice overlaps nothing, and slices that only touch do not overlap. The launcher adds this test after the range checks. The checker trusts only the instructions, and it accepts any test it can prove equivalent to this rule.
- Every byte of every store must lie inside a single writable slice, no matter what the store writes. Writing the old byte back to a read-only slice also fails. All other memory stays the same because no instruction can change it.
- When the function returns, each writable slice must hold exactly the bytes that the contract allows. In a contract, `dst[i]` reads memory at the end and `old(dst[i])` reads it at the start.

A call with valid slices that keeps its promises can't trap, so it never stops halfway. If the caller breaks a `requires` clause, the call can trap after some writes or leave wrong bytes. It still can't touch a byte outside its writable slices.

The solver never sees a write. The [checker](../lab/linked_memory.py) keeps a history of the writes along each path. To answer a load, it checks which earlier write hits that address and what was there before any of them. The answer only mentions bytes that the caller left or that a loop started with. A valid call keeps each writable slice separate from every other slice, so each has its own history. Compilers often combine four byte stores into one wide store. The checker breaks such a word apart again if none of its parts touch the same byte. `memory.fill` and `memory.copy` count as one write.

If a [loop](#loops-in-linked-code) writes, each writable slice holds unknown bytes at the start of an iteration. The search then also guesses facts about their contents, taken from the source invariants. Like all facts, they have to hold at the start and survive every iteration.

The [tests](../lab/test_linked_memory.py) contain correct modules in many shapes and wrong ones that write next to a slice, skip a byte, swap two buffers or compare addresses with sums that wrap. They compare random programs against a real engine across all of memory. [More tests](../lab/test_wasm_writes.py) make 200 small edits to a compiled function, and every edited module that the checker accepts has to agree with the engine. The [example libraries](../lab/test_buffers.py) run through thousands of calls, some of them at the end of a 4 GiB memory. In a JSON report, `writes` counts the instructions that write.

#### Loops in linked code

A compiler can rename a loop's variables, combine them and move the test to the end. It can also copy a helper's loop into the function that calls it. The source invariant still says what matters, but it no longer matches the instructions. The [checker](../lab/wasm_loops.py) looks for facts that do.

1. Forget the value of every local that the loop can change. If each iteration replaces a local before reading it, no fact about it can help, so the next steps skip it.
2. [Run the loop](../lab/loop_samples.py) on a few small inputs and record those locals before each iteration. For a sequence of searches, run earlier loops first so the next search can start with the values they left behind.
3. Guess facts about them. Some guesses take a source invariant, a loop's range, or its test, and replace the variables with machine expressions. The others are simple, such as a counter staying below a slice's length or a number the loop leaves alone, a flag being 0 or 1, or an address moving four bytes for each step of a counter. Drop any guess that a run contradicts.
4. Drop any guess that the checker can't prove on entry or after one more iteration. Repeat until the rest support each other.
5. Find a number that gets smaller each time the loop repeats and never goes below zero. That shows the loop has to stop.
6. Prove the surviving facts again, this time as ordinary obligations. Use only those facts to check the reads, traps and results inside the loop and after it.

Several paths can lead into the same loop. The checker first tries the facts that were enough on an earlier path. They can be true and still say too little about another path, so a proof that fails gets a second attempt with a full search on each path.

Some facts need a [promise from the caller](#promises-from-a-caller). In `lower_bound`, every byte before `lo` is smaller than the key, but only if the bytes are sorted. The checker looks for those facts in a second pass and records each one with its condition.

In a read-only search over rows, the inner loop needs to know which row the outer loop reached. The outer loop needs to know what the inner loop found. The [nested-loop search](../lab/loop_nests.py) runs the source and the linked code on the same small inputs to match source variables with machine locals. It considers the loops together, discarding guesses until the remaining facts support one another.

The checker then proves each fact on entry and on every path back to the loop head. A fact can refer to a surrounding loop’s current counter. It can’t depend on the value an inner counter happened to have on one visit. If the compiler wrote out a short inner loop, Slop can [expand its range](../lab/address_ranges.py) into separate claims for up to 32 positions. The [tests](../lab/test_loop_nests.py) cover inlined helpers, unrolled loops and incorrect guesses.

Step 5 says nothing about how long a call takes. A few nested counters can run longer than anyone would wait, perhaps for a single input that no test tries. `./slop verify` says so whenever a library has a loop. Run untrusted code somewhere you can stop it.

A wrong guess can stop a proof but never complete one. When a proof fails, the state that broke it might never occur. The report then says so, and the JSON has `witness: induction`. Slop also follows the first four iterations exactly as written. If that turns up an input that really fails, the report shows its arguments and the size of memory instead. The same run catches a loop that repeats without changing anything.

Slop builds these modules without jump tables, which need data in memory. It also avoids unrolling loops of unknown length because that makes them harder to follow. The search fills in each source invariant in at most 1,024 ways. From the guesses that pass the small runs, it tries to prove the first 128. For a nest of read-only loops, the joint search keeps up to 96 guesses per loop and asks up to 2,000 questions. A search can hit its work limit even on correct code. The library build also refuses contracts that use `count_byte` or a [recursive definition](#recursive-functions-in-contracts), even through a helper. A function that takes a slice or runs a loop needs a contract that [allows only one result](#what-a-contract-leaves-open) for each input.

The [tests](../lab/test_wasm_loops.py) prove one search written with an index, with a moving address, with a countdown and two bytes at a time. They also prove functions that leave the search to a helper, keep a flag, step through records or compare a slice with part of another. They reject versions that return the last match, skip a byte, stop early, read past the end or never finish. Node then confirms that the reported inputs really fail. In a JSON report, `reads` counts the load instructions in each function that takes a slice, and `loops` counts the loops in each function that has any.

#### Claims about many neighbours

In [`life_step`](../examples/contracts/life_step.slop), each cell on the grid depends on eight others. Each neighbour's position depends on a remainder and several tests. A search that checks the whole claim at once tries far too many combinations, so Slop breaks it into smaller claims first.

- After a write, Slop splits a claim about a range into [two claims](../lab/range_split.py). One covers the position the write changed. The other covers every other position, which still holds its old byte.
- With Z3, Slop names the [one position](../lab/instances.py) where the claim could fail and asks only about that position.
- Without Z3, Slop compares parts of the linked code with parts of the contract in a few sample states. It starts with the innermost parts. If two parts look equal, it [proves that they are](../lab/merging.py) and uses one for both.
- For any width above zero, Slop proves how remainders like `(i+len-w)%w` and `i%w` [relate](../lab/remainders.py). It then gives each remainder a name, so the rest of the search doesn't have to divide.

Samples and guesses can't complete a proof because the kernel or Z3 still settles each smaller claim. You do have to trust the code that splits a claim. If a name could mean something else after a split, that code keeps the claim whole. The [tests](../lab/test_smaller_claims.py) build thousands of small random claims, many using one name for two things, and check that a split never loses a failing input. For the grid itself, [Node compares](../lab/test_buffers.py) 2,000 random grids against a plain JavaScript version.

#### Built-in searches in linked code

Ordinary builds can call `memchr` and `memcmp`. A checked library needs to show what each call does, so Slop compiles comparisons and searches into [plain loops](../bootstrap/wasm_search.h) in the module.

For example, the loop for `find_byte` starts at a given offset. Until it finds a match, every byte between that offset and the current position must differ from the key. The checker gets this candidate invariant from [a table of search rules](../lab/search_loops.py). It proves the invariant against the linked instructions just as it would for a loop you wrote. A function that [writes into a slice](#writing-into-a-slice) can also use these searches.

The compiler can compare a literal of up to 128 bytes a few bytes at a time using constants in the instructions. The proof can reach its limits sooner. The exact length depends on the operation, the bytes and the proof method. A module that still needs a data section is refused.

For `find_bytes`, the outer loop tries one starting position after another. The inner loop checks the word at that position. When both inputs contain long runs of the same byte, the work can grow with the product of their lengths.

The [tests](../lab/test_search_loops.py) compare the Wasm functions running in Node with simple reference implementations. They also check that the verifier rejects incorrect results and requires a proof for every proposed invariant.

#### Libraries with their own evidence

[`--certified`](../docs/libraries.md#ship-a-library-with-its-proof) adds a custom section named `slop.evidence` after the code. It holds one [JSON document](../lab/bundle.py) with the exports, the target, the [source certificate](#source-proof-certificates) and the text of every module the library uses. [`slop verify`](../tools/verify.py) treats all of it as untrusted.

1. Separate the evidence from the module. The document must use the exact spelling Slop writes, and no other section may follow the code.
2. Write the carried sources to an empty private directory. The local compiler checks them there. A carried project file can't stand in for `std`.
3. Rebuild every proof question from those sources and replay the certificate. It can supply answers, never questions.
4. Check the instructions of each export against the source, using the rules in this section.
5. With `--expect FILE`, [compare](#comparing-two-versions) the library's contracts with the ones in that file. The library must accept every input they allow and promise at least as much. They describe what a caller sees, so `Bytes` and `in [u8]` count as the same type, and a missing `state` effect doesn't matter. A slice has to be `mut` in both or in neither, because the two traps differ. The contract also has to say something about each writable slice and about the result. A contract that allows every result is refused. So is a function without `pub` that shares its name with an export, because nothing would compare it. The comparison uses only a helper's equation. If one of its other clauses doesn't follow from that equation, or the value doesn't always fit the helper's result type, the file is refused.

The build runs the same check on the finished file before it replaces the output.

| You still trust | You don't have to trust |
| --- | --- |
| Your copy of `slopc`, which reads the sources | Whoever built the file |
| The Python verifier, which turns them into questions | The compiler and linker that produced the instructions |
| The proof kernel and the WebAssembly model | Z3, or the search that found the proof |
| Your WebAssembly engine, Python and computer | The names and comments in the file |

The rules of the proof kernel have [a proof of their own](#a-proof-of-the-kernels-rules). The kernel stays in this table because `verify` runs the Python code, which that proof doesn't cover.

Slop can't tell whether a contract asks for the right thing. That takes a person reading it, or `--expect` with a contract of their own. The report quotes each contract, along with the functions and types it refers to from the file. Built-in names such as `contains`, `Option` and `Overflow` keep their usual meaning, so the report leaves them out. In JSON, `slices` lists the slice arguments of each function and `writable` lists the ones it can change. `refers_to` gives the full names of the functions and types that a contract mentions, since two modules can use the same name for different things. `notes` explains the operators in the contracts. Quoted text is plain ASCII without comments. Any other character appears as its UTF-8 bytes, such as `\xc3\xa9` for `é`. A long string shows each space as `\x20`, because a terminal could wrap it and make some of its words look like a line of the report. With `--expect`, `expected` gives the hash of that file and of each file it imports. It also lists the functions it describes and, under `not_mentioned`, the exports it leaves out.

A standard module that differs from the reader's copy produces a warning, because its names may not mean what the reader expects. The exit status is still 0, so scripts should check `warnings`. The file records no Slop version. A verifier that asks different questions rejects the certificate. Files can be up to 13 MiB with up to 256 modules. A small file can ask for a lot of work, so `verify` has [limits](#limits-on-a-check). If the file changes during the check, `verify` stops with `stale_context`. It can still change afterwards, so a script should compare `executable_sha256` with the bytes it loads.

The [tests](../lab/test_bundle.py) change each byte of the code and a sample of the bytes in the evidence, one at a time. They also edit the sources, proof, names and code. Slop must either refuse the file or make the same claims about it.

##### Limits on a check

`slop verify` does all its work in a [child process](../tools/limits.py). The parent only starts it, waits and prints its answer. Three limits apply.

| Limit | Default | Who enforces it |
| --- | --- | --- |
| Processor time of each process | 300 seconds, or `--max-seconds` | The system |
| Memory of each process | 1,024 MiB, or `--max-memory` | The system |
| Time on the clock for the whole check | 12 times the limit on processor time, which makes an hour | The parent |

A count of steps would give the same answer on every computer. The proof kernel already has one, but no single count covers the rest. A file can keep `slopc`, the JSON reader, the verifier, the instruction checker or the loop search busy. The system's limits cover all of them. The time limit counts processor time because a busy computer hardly changes it. While we measured this, the clock ran 3 to 8 times as long as the processor. The limit on the clock is much higher so a busy computer alone does not end an honest check. It covers several runs of `slopc`, which each get their own allowance, and a process that only waits.

We measured 105 libraries that only read, from our examples and tests. The slowest took 8 seconds and none used more than 33 MiB. Larger and hostile files gave these results on a busy computer with 24 cores:

| File | Size | Processor time | Memory in use |
| --- | --- | --- | --- |
| Five functions that search or copy bytes | 38 KB | 9 seconds | 38 MiB |
| Six functions that write into a buffer | 56 KB | 17 seconds | 36 MiB |
| 64 copies of one search | 189 KB | 39 seconds | 29 MiB |
| 6,427 proof questions | 744 KB | 40 seconds | 223 MiB |
| 60,000 small functions | 2.7 MB | 33 seconds | 489 MiB |
| One loop with 60 locals that nothing uses | 1.3 KB | 216 seconds | 25 MiB |
| 30 loops in each of 64 functions | 86 KB | Stopped at 300 seconds | 29 MiB |
| 2,000 long functions | 7.6 MB | Stopped after 1 second | Stopped at the limit |

The defaults leave a wide margin for honest files, even on a slow computer. They stop the last two. Without limits, the first of these was still running after 25 minutes and the second used more than 3.3 GiB. An accepted file can still take several minutes, so choose lower limits if you check many files from strangers. A second loop that writes can make a big difference. A function that pads text on the right in one loop took 2 seconds. Padding on the left with two loops took 62 seconds.

The memory limit counts addresses, which is more than a process really uses. The smallest check needs about 130 MiB of them. Python and `slopc` can each use the full amount at the same time, and the parent holds the report until it is complete. macOS does not enforce a limit on addresses, so we expect only the time limits to work there. We have not tested it.

A stricter limit from your shell stays in force, and the message names it. With `ulimit -t`, the check stops one second early. At that limit, the system kills the process without giving a reason, so `verify` could not explain why it stopped. For the same reason, `ulimit -t 1` gives status 2.

Reaching a limit has its own exit status, 3, and its own code, `verify_limit`. It is not a verdict on the file, and the message says so. This includes a limit that `slopc` reaches. The parent trusts an answer only if the child reports that it finished. If the child ends in any other way, the exit status is 2 and the code is `verify_stopped`. The message names the signal or the error.

All processes in a check share a process group. The parent stops the group and deletes the private directory when the check ends, when it gives up and when someone interrupts it. If the parent itself is killed, the child notices and does the same. Ctrl-Z pauses the whole group, and that time does not count.

A build checks its own finished file without limits. If that takes more than half of a default, the build adds a warning for the author to pass on. Its memory figure includes what the build still holds from earlier steps and leaves out `slopc`, so it is an estimate.

The [tests](../lab/test_verify_limits.py) reach a limit while reading the evidence, compiling the sources, following a loop and comparing contracts. They also kill the checker and its parent, interrupt a check and pause it.

#### What the checker reads

The [binary reader](../lab/wasm_binary.py) checks the module structure, signatures, exports and the complete list of bodies. Every body must correspond to an export. A command exports `_start` and may call the WASI `proc_exit` service as its final action. A library has no `_start` and no imports. Neither form allows an automatic start section. The optional table and stack pointer are inaccessible to the supported instructions. Memory is too, unless the function takes a slice. Only a function with a [writable slice](#writing-into-a-slice) can contain a store.

The [instruction checker](../lab/wasm_proof.py) models each operand at its machine width. It handles integer arithmetic, comparisons, shifts, bit operations, conversions, locals, `select`, [integer loads](#reading-a-slice) and [stores](#writing-into-a-slice). It follows branches to enclosing blocks and [loops](#loops-in-linked-code), handles `if` with or without `else` and checks early returns. Blocks must have empty input and result stacks. The checker accounts for traps on every reachable path and rejects internal calls. So it can't follow `mark_byte` and `mark_any` yet, because the code for the end of a text is a function of its own. It has no rule for `trailing_zeros` either. Limits include 1 MiB per module, 256 locals including arguments, 64 nested blocks, 128 `br` or `br_if` instructions and 2,048 instructions per body. [Tests](../lab/test_wasm_proof.py) change the linked code and check malformed modules. They also read random code with unknown inputs and compare the result with a separate WebAssembly engine.

Compilers often test a byte against a few characters with one shift and a mask. For example, `c==32 || c==9 || c==10 || c==13` can become `1 << (c-9)` combined with a constant that has one bit for each of those characters. When the checker doesn't know the shift amount, it checks every shift that can change the result. WebAssembly uses only the low five or six bits, so there are only 32 or 64 possible shifts. If the shifted word is a constant, each amount produces a constant, and a mask only changes those constants. Shifting an unknown word by an unknown amount leaves a much larger question, so many of those functions are still refused, especially without Z3. For a byte read from memory, the checker can also list the results of expressions such as `c | 32` for all 256 values. It uses that table only on paths where the conditions used to build it still hold. The [tests](../lab/test_byte_sets.py) flip each bit of a mask and make sure the report names the character it gets wrong.

`--recheck` reads the saved bytes without executing them. It checks the current contracts, requested interface and [exact return values](#exact-export-results). This check says nothing about how the file was built or who built it. It trusts the source front end, the decoder, the translation to logic, the proof checker and any solver used. The execution environment must have enough resources to instantiate the module. Checking a command covers its exit status and relies on WASI exit behavior. Each requested export also has a proof of its return value.

### Unsigned 64-bit multiplication

The [scale example](../examples/contracts/README.md#check-multiplication-at-the-64-bit-limit) uses the same overflow test in a handwritten check and in the runtime helpers. LLVM can turn the comparison `x <= UINT64_MAX / d` into a double-width multiply. That can require `__multi3`, which the standalone WebAssembly link does not provide.

Let `M = 2^64 - 1`. For `0 < d <= M`, the [runtime](../bootstrap/integers.h) can compute `M/d` as `(M-d)/d + 1`. The subtraction fits. Removing one divisor lowers the quotient by one and leaves the remainder unchanged. Adding one restores the original quotient without overflow. The [arithmetic model](../lab/prove_integers.py) checks these claims. The alternate expression applies only to a known maximum in a standalone WebAssembly build.

The [division checker](../lab/division_kernel.py) uses that identity only for positive divisors. On x86-64, signed and unsigned multiplication produce the same low 64 bits. The [word simplifier](../lab/machine_words.py) can discard a multiple of the modulus when only those bits matter. It must keep the full product when checking overflow. The [tests](../lab/test_product_certificates.py) alter the restored quotient and the comparison in a finished module and verify that each broken variant produces a concrete counterexample.

### Guarded division in linked code

[Try the fallback example](../examples/contracts/README.md#check-a-division-in-the-linked-code). The [checker](../lab/codeproof.py) starts with every possible input word. It follows the branch conditions leading to each division, proves that the operation is safe there and checks the result on every return path. Together those paths must cover all inputs. A trap instruction is only allowed if the checker proves it is unreachable. If the export has a `requires` clause, a call that [breaks it](#promises-from-a-caller) may still reach a trap. A `select` cannot protect a division because both of its operands have already run.

On x86-64, `div` and `idiv` divide a double-width dividend by a single-width divisor. The quotient must fit even if the program only uses the remainder. The checker tracks both halves of the dividend, including the high byte for an 8-bit divide. In WebAssembly, dividing the minimum signed integer by `-1` traps, and taking the signed remainder for that pair gives zero. Both targets trap on a zero divisor. The [source rule](#variable-operands) still requires the quotient to fit for both operations.

The [tests](../lab/test_code_division.py) remove guards, change return values and exercise all byte pairs plus boundaries at 16, 32 and 64 bits. Both the solver and the [independent checker](../lab/test_division_certificates.py) cover all inputs to the supported exports. For example, a native compiler may use a 32-bit divide when both 64-bit inputs are small. The checker replaces an instruction’s operands with the original inputs only after proving they match for every input reaching that instruction.

## Language features in the verifier

### What Focus proves today

Run `./slop focus example --file examples/contracts/payment.slop --prove`. The proof covers the two updates inside `transfer`, the conditions under which `pay` calls it and the final balances in `example`. Use [the walkthrough](../tools/focus.md#check-a-payment) to try a failing edit.

1. The [native editor](../compiler/host_focus_edit.slop) pins the source and import graph, isolates the replacement and checks that the function's interface stays fixed. An explicit `--import` stages one extra dependency before the edit.
2. The [proof exporter](../compiler/host_focus_proof.slop) leaves each contract in the original syntax tree. The native compiler resolves names, checks types and loans, and computes effects for the executable bodies. The exporter sends those checked trees and the clauses to the verifier together. This path accepts a library without `main` and emits no C.
3. The [verifier](../lab/contracts.py) visits every function in dependency order, including imported functions the edited body never calls. A fresh proof requires at least one valid input, proves each arithmetic step under the conditions that reach it and proves every postcondition. At a call, it first proves the callee's requirements, then introduces fresh values for the result and each writable argument, assuming only their types and proved postconditions. All other caller values stay unchanged.
4. The [launcher for proofs](../lab/focus_proof.py) checks the source revision again before returning a result or saving anything in the optional [proof cache](#when-a-proof-can-be-reused).

| Area | Supported in this experiment |
| --- | --- |
| Values | `Bool`, signed and unsigned 8-, 16-, 32-, 64-bit and native word integers, plain records, [user-defined tagged unions](#user-defined-tagged-unions), the [singleton `Overflow` marker](../std/arithmetic.slop), `Result[T,E]` and [`Option[T]`](#optional-results) with supported value payloads, and `Unit` returns |
| Functions | [Stored functions](#stored-functions) with no captures. Calls check each possible target's preconditions and result. |
| Slices | Read-only `in xs:[T]` for concrete integer elements. The spelling `[u8]` means [`Bytes`](#byte-strings-and-bounded-quantifiers). Lengths, indexing, subranges and calls that borrow them. |
| Output | [Per-call `stdout` and `stderr`](#output-contracts), including writes by helpers, integer formatting and byte views. |
| Parallel work | [Native `sum_chunks`](#parallel-chunk-proofs) with ordered output and [`try_sum_chunks`](#supervised-chunk-results) with pure workers and explicit failure. Both require immutable shared context. |
| Storage | [Owned vectors](#owned-vectors) of integers or [stored functions](#vectors-of-functions), `ByteVec`, records holding them, moves, typed views and byte snapshots. |
| Code | Local bindings, assignment, blocks, conditionals, short-circuit tests, [loops, early returns and recursion](#induction-and-termination), named calls, disjoint `mut` arguments, integer conversions, record constructors, `Ok`, `Err`, propagation with `?` and exhaustive matches, including grouped cases without payloads |
| Generics | [Concrete specializations](#generic-function-proofs) of contracted functions and [user-defined records and unions](#generic-records-and-variants). Each generic function needs a call site. |
| Arithmetic | Ordinary arithmetic must fit its inferred type. [Bitwise operations](#bitwise-operations) use the width and sign of the word. Both signed and unsigned addition, subtraction and multiplication support explicit overflow policies. Both factors and the divisor [can vary](#variable-operands). Machine divisors can have either sign and must be nonzero. |
| Contracts | Mathematical integers, comparisons and chains, Boolean operators, implication, conditions, integer type limits, `trunc_div` and `trunc_rem`, `old(place)`, `out`, `match` on a tagged union, `Result` or `Option` and `where` on a record with a private constructor. Only parameters are in scope at function entry. Loop invariants can also use locals, and `all` checks a bounded range. Function contracts can [reuse pure helpers](#proof-calls). |
| Limits | Local computation, `state`, modeled allocation and the stdin driver for `main` are supported. No `Unit` payloads, recursive layouts, vectors of owners, general callbacks or external code. Unsupported constructs fail even in dead branches. |

The selected function needs a postcondition. A function without one proves only safety within this profile. The exception is a [recursive definition](#recursive-functions-in-contracts), whose body is its promise. For functions with outputs, the verifier also checks whether any well-typed results and writes already satisfy all the postconditions under the entry conditions. If so, the report marks the function `safety_only` with a `vacuous_postcondition` warning. This check can't tell whether a stronger specification matches what you meant. A pure [lemma](#lemmas) describes its inputs and has no outputs to constrain.

When a private helper has no contract, a caller can use its checked body if that body is a single expression that compares or chooses between integers or Booleans. For example, `fn same(a b:u32)->Bool = a==b` lets the caller reason about equality. The helper cannot have effects, calls, arithmetic, loops or local bindings. The [proof cache](../lab/proof_cache.py) includes the helper's body in the caller's key. Editing the helper's body invalidates the caller's proof. A helper used inside a contract still needs a defining equation.

Z3 uses quantifier-free linear integer arithmetic (`QF_LIA`). Typed slices add arrays (`QF_AUFLIA`). Byte strings, output, owned vectors and `all` use arrays with quantifiers (`AUFLIA`), and so do functions that use [bits at any position](#bits-at-any-position). For a variable divisor or a product with two nonliteral factors, the verifier uses the corresponding nonlinear logic (`QF_NIA`, `QF_AUFNIA` or `AUFNIA`). The [solver limits](#when-the-solver-gives-up) apply to all these logics. The last attempt with the bit rules gets 2 million steps per question. A function can introduce at most 4,096 fresh scalar values. Feasibility and vacuity checks are separate from the obligation count. A solver limit or unknown result leaves the proof open and the command fails. For a loop with arrays the verifier can try a smaller state to explain the failure. Finding no counterexample in that smaller search can never establish the original claim.

Z3 multiplies nested products out. After 25 squares in a row, it works on a polynomial that is too large to finish, and it ignores its own limits while doing so. To avoid this, the verifier gives each product of more than eight unknowns a name before Z3 sees it. This applies to source and to linked code. The name can stand for any integer, so a proof with it also holds for the product. A counterexample counts only if the claim fails with the real product too. If not, the question stays open. A proof that depends on the value of such a product is therefore refused. Products under `all` that use its index get no name, so they can still take a very long time.

If a failure depends on a symbolic call result, Focus [replays that input](../tools/focus.md#when-a-helper-promises-too-little) using the previously proved equations. Each call gets a fresh model for its arguments, return value and writable slots. Replay stops at a depth of 64 nested calls or a budget of 4,096 call sites and scalar bindings. Incomplete replay reports `unknown`. The proof failure stays final either way, and neither replay nor the solver ever runs native code from the edited program.

The proof trusts the native parser, name resolver, type, effect and loan checks, tree export, the Python translation and Z3. It leaves C lowering, runtime storage, resource exhaustion and general memory safety outside the guarantee. A revision detects stale edits. It does not authenticate a compiler or a proof.

Run `make check-proofs` with the [development dependencies](../docs/development.md#development-setup). One [test](../lab/test_focus_proof.py) checks a transfer over two bytes and compares the same bodies compiled without the clauses against an independent calculation for all 65,536 input pairs. A [second check](../lab/check_focus_proofs.py) compares 10,000 variations of a byte rotation with exhaustive input tables. It checks every reported input and outcome with Z3 and again with local proof search. The Z3 run starts from proved implementations of the same contracts and checks that only the 500 unchanged bodies get cache hits. These exercises cover specific programs and leave the verifier itself unproved.

### Proof calls

The [page counter](../examples/contracts/README.md#reuse-a-verified-helper) uses a checked function in a postcondition. You can also use a helper in `requires`, a function's `decreases` measure, a loop invariant, `ghost` or `prove`. Record invariants still use the built-in contract language. A loop's executable measure follows its own [termination rules](#induction-and-termination).

A helper used as an expression must be a pure, non-generic function that returns an integer or Boolean. It can take integers, Booleans, `Bytes` and read-only integer slices such as `in xs:[i16]`. Write an unconditional equation such as `ensures out==length-1`. Either side can be `out`, and the other side cannot mention `out`. A [function that calls itself](#recursive-functions-in-contracts) needs no equation, because its body is one. Any other helper needs an explicit equation even when inequalities would determine a unique answer. Contract operators such as `all` and `trunc_div` keep their built-in meanings. If a module defines or imports a function, type or case with the same name as a contract operator, its contracts can't use that operator. Otherwise a reader could mistake one for the other.

The [compiler](../compiler/host_focus_proof.slop) resolves the helper in the module that wrote the contract. The [verifier](../lab/proof_calls.py) proves its body before using the equation. At each use, the verifier checks the argument types, integer ranges and preconditions on the paths that reach it. Then it substitutes the arguments into the equation. A proof call emits no runtime instructions. The function's JSON report lists `proof_calls` separately from executable calls.

The [slice example](../examples/contracts/README.md#read-a-slice-in-a-proof) passes a suffix of a byte string. Slop keeps the offset, length and contents at that point in the program. It checks the element type and proves the length fits the target before using the helper's contract. For example, `concat(s,".")` describes one byte more than `s`. Passing it to a helper that takes `Bytes` requires proof that `s.len<usize.max`. The [tests](../lab/test_slice_calls.py) also cover nested ranges, old contents and calls through stored functions.

A cycle involving a proof call is an error, even if part of the cycle runs at runtime. A recursive implementation with a separate, noncircular contract can still use the ordinary termination rules. Slop allows up to 4,096 proof calls in a single function check, including nested equation expansions and applications of lemmas. [The tests](../lab/test_proof_calls.py) cover short-circuit guards, quantified indices, module names, cache reuse and changed contracts in native and WebAssembly code.

### Recursive functions in contracts

[Try it on a queue of parcels](../examples/contracts/README.md#say-what-a-loop-adds-up). A contract can use a function that calls itself. The body of that function says what the call means, so you can leave out the equation in `ensures`.

```slop
fn total(in weights:[u32])->u64
  requires weights.len<=1000000
  decreases weights.len
= if weights.len==0 then 0 else total(weights[0..weights.len-1])+u64(weights[weights.len-1])
```

A function counts as a definition when a contract or a proof step uses it, it calls itself and no `ensures out==...` already describes its result. Slop reports the first rule the function breaks.

- It has no effects, is not generic and isn't stored in a value. It takes integers, `Bool`, `Bytes` and read-only slices of integers. It returns an integer or a `Bool`.
- It has one `decreases` measure. Any measure that falls will do, as in `gcd(b,a%b)` with `decreases b`.
- Its body is one value made of `if`, `let`, `match`, `return`, arithmetic and reads. A loop, a write or a proof step belongs in a second function.
- It calls only itself, other definitions and [helpers with an equation](#proof-calls). Two functions can't define each other.
- It passes a slice on unchanged or trimmed from the end, as in `xs[0..xs.len-1]`. The start stays the same, so a loop from the front can prove it.
- It can't use itself in its own contract. Any other `ensures` clause is an extra promise that every use gets.

The position form works too, such as `total(xs,n-1)` with `requires n<=xs.len` and `decreases n`.

**The definition is proved first.** Slop checks the body like any other function before a contract can use it. The measure is never negative, and each inner call meets `requires` and has a smaller measure. No operation overflows, every read is in range and every promise holds. During this proof, an inner call only has its promises. So `f(n)=f(n)+1` fails because the measure doesn't fall, and nothing can ever use its equation.

**A call becomes a read of a table.** For each definition and each list, the proof has one unknown array. Its index holds every number that the value can depend on, with the one that counts down first. The facts Slop can add depend on the call.

| Fact | When |
| --- | --- |
| Each cell fits the result type. | For each table |
| The cell equals the body, where the inner calls are cells too. All promises hold. | For each call that the proof names and for the start at 0. Under an `all` that is a known fact, only the promises hold, for every index. |
| The value is at most the base value plus the largest step for each round, and at least the same with the smallest step. | When the body adds a limited step to one inner call |
| From `m` to `n` the value changes by at least `n-m` smallest steps and at most `n-m` largest ones. | For two calls with the same table, if the step never goes both ways |
| Lists with the same first `n` cells give the same value. | After a write or an append, and in a claim that compares calls on two lists |
| The same facts one step further. | At the start of a round of a loop, and for the index of an `all` that has to hold |

Slop reads the third to fifth rows off the body and proves each of them once, by induction. If the proof of the fourth or fifth one stays open, the program just goes without that fact.

**Every fact has a condition.** It only says something if each call in it is allowed. Its arguments have to fit their types, meet `requires` and stay in the slice. Each number that a contract or a write puts into a list has to fit the element type. Without that last rule, `byte(300)` or a write in a branch that isn't taken could prove a false claim.

**Why a proof stays right.** The first proof shows that the function ends for every allowed input, stays in its type and keeps its promises. So exactly one function matches the body. Take any real case and fill each table with what that function returns, and with any value of the type where a call isn't allowed. Then every added fact is true. A question that has no answer with these facts has no real answer either. A claim `all(lo,hi,|i| ...)` that has to hold can ask about one arbitrary index, because it fails exactly if some index breaks it. The [proof kernel](#source-proof-certificates) knows nothing about definitions. It sees ordinary arrays, and it rebuilds each fact from the source. A saved proof can leave out an optional fact, but it can't add one. This argument is on paper. The [Lean proof](#a-proof-of-the-kernels-rules) covers the kernel's rules and not how Slop builds a question.

**An example needs more care**, because an unknown table can hold values that the function never returns. To show that some input meets `requires`, or that a contract rules out some result, Slop works every call out in full. It tries up to 1 step and then up to 4. If that finds nothing, it asks the question with tables, where a refutation is final. Then it tries 8 and 16 steps. `found no short input that meets the precondition` means that none of this gave an answer. A counterexample is also run through the function. When the computed value differs from the one assumed in the proof, the diagnostic shows both. If Slop can't finish the calculation, it omits the example.

**Overflow follows the code.** A contract counts with exact integers, but the result of a definition has to fit its type. A count always fits in `usize`. A sum of `u32` values fits in `u64` for up to 4,294,967,297 values, so on a 64-bit target the definition needs a limit in `requires`. The error says which one. If you want the result to cap at the largest value, add with `+|` or multiply with `*|` in the definition and in the code.

**A definition that only contracts use costs nothing at runtime**, and it can go as deep as it likes. If the program calls it, the usual [limit on nested calls](#induction-and-termination) applies. The same goes for a `pub` definition in the file you check, because any code could call it. For long inputs, compute the value with a loop in a second function that promises `out==total(..)`.

[`--outcomes`](#what-a-contract-leaves-open) works out both results in full before showing them. [`--baseline`](#comparing-two-versions) compares contracts only if both versions define the function the same way, apart from names. A [build with `--partial`](#proving-one-function-at-a-time) keeps the checks for a function whose contract uses a definition, and [module proofs](#check-selected-libraries) don't accept a library with one. The [checker for linked libraries](#webassembly-code-proofs) refuses those functions for now, even if only an invariant uses the definition. `verify --expect` can't use one either, because no certified library has any.

There are a few more limits. The index of an `all` can't decide where a slice starts in a call to a definition. One function check can use at most 64 tables. Slop doesn't work out by itself how a single in-place write changes a sum or a count. State it once as a [lemma](#lemmas) such as `sum(after)+before[i]==sum(before)+after[i]`, which needs only a call to itself as its body. Then an in-place sort can promise that it keeps every value.

The [tests](../lab/test_definitions.py) prove 37 programs with Z3, 35 of them also without it, and refuse 52 others on both routes. A [second test](../lab/test_definition_facts.py) gives every unknown a random value, fills the tables by running the functions and evaluates every fact that these programs added. It also takes conditions away and checks that a fact turns false.

### Stored functions

[Try a stored call](../examples/contracts/README.md#prove-a-stored-call) with two functions that have different preconditions. A `static fn` type has no captured environment. The [compiler](../compiler/host_focus_proof.slop) records the resolved declaration at each function reference and the nominal type at each indirect call. The [verifier](../lab/static_calls.py) collects every function stored under each type in the checked program, including in unused code. Two modules can supply different functions with the same name.

The proof covers this set of possible targets. Adding another assignment anywhere in the program can enlarge the set, so the [cache](#when-a-proof-can-be-reused) includes it. A type used as a function value needs at least one target in the program. If the set is empty, Slop refuses the proof. The JSON report lists each type under `static_functions` with its effects and targets.

With `--library`, the proof covers only the functions stored in the files that Slop checks. A caller in another file can pass a different function, and the library function could then break its promise. `check --library` and `certify --library` name each public function that can receive a function. The JSON report lists them under `open_to_functions`. Check the library together with a caller like that to cover both.

The caller evaluates the function and arguments once, from left to right. For each target, the verifier checks its preconditions when that target is selected. The same condition selects its result and any bytes it writes. A call has the effects listed on the function type. Storing the function alone has none. Executable code cannot compare functions. In a contract, `step==up` checks whether `step` refers to the `up` declaration. Mentioning a name in a comparison adds no runtime target.

A contract such as `ensures out==step(n)` uses each possible target's [checked equation](#proof-calls). This requires a pure function type with integer, Boolean or `Bytes` arguments and an integer or Boolean result. The call has to go through a parameter, a local or `out`. Slop refuses a call through a function from a `match` or a `ghost`, even if a declared function or an operator has the same name. For a capture-free lambda made of scalar operators, branches and integer conversions, Slop can reuse the checked result expression directly. It checks the lambda on its entire input domain and rebuilds its expression even when other proofs are cached. The lambda itself has no written contract, so its function report still says `safety_only`.

The [tests](../lab/test_static_calls.py) cover stored values in parameters, results, locals, record fields and union payloads. [Vectors of functions](#vectors-of-functions) also have storage and bounds checks. Scoped callbacks and instruction proofs for indirect calls are outside these rules. Eligible source proofs can still [replay without Z3](#source-proof-certificates).

### Lemmas

A [lemma](../examples/contracts/README.md#prove-a-lemma-once) states a property of its inputs. Declare a pure, non-generic `Unit` function with at least one `ensures` clause. It accepts the same inputs as a [proof helper](#proof-calls), including read-only slices. It cannot read or write streams, take writable parameters or serve as `main`. Its body can be as short as `()` if the verifier can establish the property directly. Slop still checks every clause, including when no caller uses the lemma.

Write `prove name(arguments)` to apply it. Slop checks that at least one valid input satisfies the lemma’s preconditions and proves its body before checking any use. At each `prove` statement, the verifier checks argument types, integer bounds and all preconditions. Once those checks pass, it can use the lemma’s promises for those arguments along that path. The same [cycle rule](#proof-calls) applies. A lemma cannot appear inside an expression or supply a missing output contract.

The verifier reports `guarantee: lemma` for the declaration. Each entry in `proof_calls` has a `kind` of `lemma`, `equation` or `definition`. The statement adds no executable call. Calling the function outside a proof is an ordinary call. The [tests](../lab/test_lemmas.py) cover both cases, rejected claims, changing imports, proof replay and linked code.

### Local proof statements

Write `prove condition` as a statement in a block. The [midpoint example](../docs/verification.md#prove-a-fact-inside-a-function) checks two intermediate bounds before it adds two machine integers. For a direct claim, the condition must be a Boolean expression in the contract language. It can refer to locals, current values and `old(place)` at function entry. The result name `out` belongs to postconditions.

The [verifier](../lab/contracts.py) checks that the expression is defined and true on every path that reaches the statement. A return, a failed `?` or a loop jump can rule out a path. In a loop the claim must hold for any iteration allowed by the invariant and the guard. Once the check succeeds, later steps can use the fact under its original path condition and with the values it described. The fact stays private to the body. A caller still needs an `ensures` clause to rely on a result.

An unproved claim stops verification at the statement. When a counterexample is available, the report includes the claim, inputs and relevant local values. A loop witness can describe a state allowed by the invariant that an actual run never reaches. On success, `--json` lists the source byte ranges of `assertions` for each function that contains them. [Saved proofs](#source-proof-certificates) include these obligations within the supported arithmetic subset.

The compiler erases the statement. With `--no-verify`, it skips the proof too. A program that must reject bad input at runtime needs an executable guard.

### Runtime assertions

[`assert(condition,message)`](../docs/verification.md#keep-a-check-at-runtime) is a built-in function in [Slop’s core library](../std/core.slop). It takes a `Bool` and a `Bytes` value and returns `Unit`. Slop evaluates the condition first, then the message. Both expressions must be safe on the paths that reach them. If a `?` in the message returns early, that path never reaches the assertion.

A verified build proves the condition on every path that reaches the call. Only then can the rest of the function rely on it. A failed proof reports the condition and a counterexample when one is available. The JSON report lists each call’s source range in `runtime_assertions` and each `prove` statement’s range in `assertions`.

With `--no-verify`, a false assertion prints its message and stops the program. The [linked-code checker](#native-command-proofs) accepts a literal message when the rest of the function meets the scalar restrictions. The [same rules about traps](#local-state-in-linked-code) apply to the linked instructions.

### Proof snapshots

A [`ghost` binding](../examples/contracts/README.md#remember-a-value-for-a-proof) names the value of a contract expression at a particular statement. Slop checks that the expression is defined on every path that reaches it, even if nothing uses the name. A Boolean binding can be false, so write `prove name` when you need to prove that it is true.

Later proof statements and loop invariants in the same scope can read the snapshot. A name declared inside a loop body belongs to that iteration. To refer to the same snapshot in the loop invariant, declare it before the loop. A ghost name cannot reuse the name of an active local, and a later local cannot reuse an active ghost name. Ghost bindings stay out of runtime expressions, function contracts and other functions.

The [tests](../lab/test_ghosts.py) cover a record field changed through a loan, a vector that moves and then changes, and output written before a later print. The verifier keeps the earlier value. The executable allocates no copy, and the snapshot takes no runtime loan. With `--no-verify`, Slop erases the binding and skips the proof. The JSON report lists `ghosts` with their names and source byte ranges.

### Induction and termination

[Try both examples](../examples/contracts/README.md#prove-a-loop-and-a-recursive-call). The [verifier](../lab/contracts.py) proves a single arbitrary step under the loop invariant. This covers any number of iterations.

1. At entry, prove that each invariant is defined and true. It can mention parameters and locals that are in scope at the loop head. `old(n)` refers to a parameter on entry to the function.
2. Introduce fresh values of the right types for the places the test or body can change. This includes fields passed through `mut`, writes in nested loops and assignments inside match arms. Keep the other places unchanged. Assume the invariant at this arbitrary loop head.
3. Check the guard and the body. Every path that finishes an iteration or reaches `continue` must reestablish the invariant. In a `while` loop, prove that the executable `usize` measure fits after each true test and strictly decreases between consecutive true tests. The measure must be read-only and cannot call user functions.
4. After the loop, consider both a false guard and each `break` with the values at that jump. A `return` or a propagated error has its own exit state. Check the function's promises on all those exits.

A `while` test can call a helper that writes to an argument. The invariant holds **before** the test. The body sees the new values, and a false test leaves its writes in place. Checking progress between true tests lets the condition advance a cursor. It also catches a test that resets a counter to one every time, even if the body reduces it to zero. A strictly decreasing sequence of `usize` values must end.

Older certificates prove that the measure decreases on every path back to the test, even if the next test fails. Slop can replay these proofs. If the stronger check fails, Slop discards that attempt and starts a fresh proof for consecutive true tests.

A `for` loop evaluates its endpoints once, from left to right. Its index starts at the lower endpoint, advances by one and never exceeds the larger endpoint. An empty or reversed range leaves the initial state intact. If the type bounds and index facts are enough, you can leave out the invariant.

A failed induction proof can report a state allowed by the invariant that no execution actually reaches. Look for `witness` set to `induction` and the corresponding `loop_heads` in JSON. Replay of a helper that needs induction can report `unknown`.

When a source proof fails with an input, Slop tries that input in the [evaluator](../lab/evaluate.py). It checks the preconditions, runs the function and checks the result against the contract. Each step has a budget of 20,000 evaluator operations. In JSON, `execution.status` says whether the run kept the promise (`satisfied`), broke it (`violated`), stopped at a runtime check (`stopped`) or finished without a postcondition to check (`finished`). An unsupported or oversized example gets `unknown`. The proof still fails in every case. The function can fail on that input even if the loop never reaches the specific state the solver showed.

The [call graph](../lab/induction.py) groups mutually recursive functions. Each member needs one integer `decreases` expression, nonnegative on every permitted input. A call within the group must satisfy its preconditions and have a strictly smaller measure than the caller had at function entry. Only then can the proof use the callee's promises. All members must pass.

**Termination and stack space are separate questions.** Focus checks descent. On Linux and macOS, native calls check how much space is left on the current thread’s stack. The proof assumes enough stack space for recursive calls. WASI keeps a [limit of 128 active calls](../bootstrap/recursion.h). For direct calls on WASI, Slop divides that allowance by the greatest number of recursive groups on any call chain. The verifier also sets aside one frame for each function outside a recursive group that makes an indirect call. It keeps that reservation when the [compiler](../bootstrap/README.md#runtime-checks) rules out a callback cycle and skips the runtime check. Then it gives the recursive groups the largest equal allowance that fits every call chain. Every entry from outside a group, including public entry points, needs a measure below the group's allowance. For example, a measure of 127 allows at most 128 calls. This conservative rule can reject a terminating program. The build checks that the runtime limit is at least the value used in the proof. The proof still assumes enough physical stack memory is available.

The [tests](../lab/test_induction.py) compare 384 loop variants with an independent byte calculation on every permitted input. They check all 512 directed graphs on three functions, change a call to introduce a cycle under a warm cache, and compare compiled code with independent arithmetic for every byte and for item counts from 0 through 4,096.

### Proofs across module cycles

[Two modules can import each other](card.md#modules-and-errors) without any function calling itself. The verifier uses resolved function names to group recursive calls, so entering the same files in another order leaves the termination rules unchanged. The [tree reader](../examples/contracts/README.md#prove-recursion-across-files) checks a recursive group spanning two files.

An equation or lemma used in a proof must already be proved. Slop rejects any cycle that includes a proof call, even one that loops back through an executable call. In a circular proof diagnostic, `cycle` and `cycle_files` list the functions and their defining files in the same order. When a recursive call fails to decrease, `file` points to the caller and `contract_file` points to the callee.

If the solver can't decide a claim about byte counts, Slop can look for a counterexample on short inputs. Finding one refutes the claim under the count rules. If the search doesn't find one, the result stays undecided.

The [tests](../lab/test_module_contracts.py) enter a cycle from either file, change a dependency under a warm cache and reject a saved proof after an imported body changes. They also check that changing a transitive equation makes the caller prove its own promise again.

### Read-only slice contracts

[Try the first-element query](../tools/focus.md#prove-a-slice-read). A parameter such as `in xs:[u32]` represents an immutable sequence of unsigned values. Its length can be zero. The verifier assumes valid Slop storage and a signed pointer limit of the native word width, as in the [vector runtime](../bootstrap/collections.h). The length cannot exceed that limit divided by the element size.

Each input has an independent array. Subranges of the same input share its cells. The verifier checks `0 <= lo <= hi <= xs.len` before forming `xs[lo..hi]` and `0 <= i < xs.len` before reading `xs[i]`. It tracks offsets through nested ranges and calls. An observed cell must fit its element type. This models every possible sequence without enumerating it.

A contract must be defined on every allowed input and every well-typed result, even a result the implementation never returns. For example, the `Ok(n)` arm in [the contract](../examples/contracts/first.slop) checks `xs.len > 0` before reading `xs[0]`. Earlier requirements, branch conditions and short-circuit logic can guard a read. An unsafe contract reports `contract_bounds`. A possible runtime bounds failure reports `out_of_bounds`.

After a failure, the verifier tries shorter slices and smaller values. These optional queries cannot change the proof result. For quantifier-free proofs, the failing example keeps every cell the proof read and fills the remaining positions with zero. Whole-range properties need the full array model, so the failure report shows a default value with exceptions, or `symbolic` when a large array has no short concrete form. A replayed helper sees those same values. The [tests](../lab/test_slice_contracts.py) compare 72 edits with every binary slice of length zero through four and every index from zero through four. They also check 32-bit and 64-bit length limits and run two versions of the query as native programs.

The slice proof assumes valid input storage and excludes mutation of the backing storage and allocation.

### Writable slices

A function with a `mut dst:[T]` parameter [writes into its caller's storage](card.md#writable-slices). Verification covers all integer element types, and each `dst.set(i,x)` must stay in bounds. Inside a loop, `prove dst[i]==old(dst[i])` compares the current element with its value at function entry, using the current loop index `i` for both. Because the length is fixed for the whole call, the contract doesn't need to say it stays the same.

A call replaces everything it lends. After `fill(mut row[a..b],0)`, the caller only knows what `fill`'s contract promises about that range, while the rest of `row` stays unchanged. A loop that writes starts each iteration with unknown elements that meet its invariants. Most of these loops need an invariant for the elements they haven't reached yet, such as `all(n,dst.len,|i| dst[i]==old(dst[i]))`.

```slop
fn fill(mut dst:[u8],byte:u8)->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==byte)
```

When a call borrows two writable ranges of the same owner, the verifier proves they share no elements and combines both updates. Elements outside the two ranges keep their original values.

This only works if no other argument in a call reaches the same elements. The [compiler](../compiler/ownership.slop) rejects those calls, even with `--no-verify`. The [tests](../bootstrap/test_writable_slices.py) pair every way to pass a vector, a slice or a field with every other one. A [second check](../lab/loan_check.py) looks for overlaps again in the tree the proof reads. It also makes sure a function that reads the slice as `Bytes` can't keep those bytes. [Libraries with saved proofs](#check-selected-libraries) can't contain a function that writes, and [`--partial`](#in-a-partly-verified-program) builds one with all its checks.

A failure shows the slice before and after. The [tests](../lab/test_write_proofs.py) check correct and wrong programs with Z3 and without it. They also edit the checked tree by hand to create overlaps that the compiler would refuse.

### Owned vectors

The [countdown](../examples/contracts/countdown.slop) proves the length and every element of its result for all `u16` inputs. Its loop relies on a helper that appends one number and preserves the entire prefix. The [walkthrough](../examples/contracts/README.md#prove-what-an-append-preserves) shows how to state that guarantee using `old(xs[j])`.

The [storage model](../lab/storage.py) keeps a length and an array for each version of a vector. `push` writes at the old length, `set` replaces a live element, `pop` requires a nonempty vector and `clear` resets the length. A move transfers the contents. A read-only view exposes a range of the current array. A `ByteVec` can append a range with `vec_extend` and return an independent snapshot with `vec_bytes` or `view_bytes`.

Every indexed read and replacement must stay in bounds. An append must fit in `isize.max` bytes including the previous elements. A byte snapshot also reserves space for the arena header. [The native loan checker](../compiler/ownership.slop) rules out overlapping writes and escaping views. A [second pass](../lab/loan_check.py) checks moves and named views on the proof tree, including individual record fields. Both run on a proof cache hit.

The JSON `storage` section lists the operations, element limits and allocation assumption. It reports 25 checks, or 27 with a [writable slice](#writable-slices), on a [model of the runtime helpers](../lab/prove_vector.py) separately from the obligations in Slop functions. Verification runs that model for the target width and stops if the reviewed helpers change. The build driver confirms their digest again after compilation.

**What remains trusted.** The proof assumes valid incoming storage, successful allocation, correct copying and cleanup, and agreement between the model and the C implementation. It covers integer elements, including native word sizes, and static function values. A vector of owners or records still falls outside this profile. [Execution tests](../lab/test_storage.py) check growth boundaries and trace allocations and releases on success, early return and propagated errors. The [report proof](#report-storage-and-cleanup) checks generated cleanup code for one particular program.

#### Vectors of functions

The [replacement example](../examples/contracts/README.md#replace-one-stored-function) reads a function from a vector, updates one slot and returns the saved function. Old copies keep their meaning even if the vector grows or moves. The same bounds rules apply to borrowed ranges and popped entries.

The proof numbers the possible targets of a [stored call](#stored-functions) starting from zero, and the model reads each slot modulo the target count. That covers every valid choice and keeps the exact number written by `push` or `set`. The executable stores function pointers. The [build driver](../lab/verified.py) checks that each function pointer type in a vector matches the native word size and has no stricter alignment than a native word. Slop uses that size when it proves an append fits.

The [tests](../lab/test_function_vectors.py) exercise every replacement position for table lengths 1 through 257, check the allocation boundary at both word sizes and reject a write while a borrowed view is live. These checks use the solver. Saved source proofs do not yet cover mutable vectors.

### Byte strings and bounded quantifiers

Use the same `Bytes` or `in src:[u8]` spelling in verified and ordinary code. A byte string is an immutable array view with a starting offset and a length that fits in `usize`. The [input driver](../bootstrap/program_input.h) owns stdin storage through the return from `main`. The proof assumes a successful read, valid backing storage and enough memory. The normal 16 MiB input limit and I/O failures remain runtime concerns. A verified report for a program that accepts stdin includes `input.requires_successful_read`.

[The search example](../examples/contracts/README.md#prove-a-search-over-binary-input) uses `all(lo,hi,|i| condition)` in an invariant and a postcondition. It quantifies over mathematical integers with `lo <= i < hi`. An empty or reversed interval makes the expression true. Slop reports `empty_range` for some bounds that always produce an empty interval, such as `all(xs.len,0,|i| condition)` when `xs` is a slice. The binder must be a fresh name. Every access in the condition must be safe throughout the interval. These rules apply to typed integer slices too.

Byte strings compare by length and contents. Slices share their parent's array, including at nonzero offsets. [Literal decoding](../lab/byte_logic.py) follows the Slop tokenizer's five escapes and counts UTF-8 bytes. The native proof input includes the literal spelling, so changing even one byte can invalidate a cached proof.

The verifier models the following runtime operations from [byte_search.h](../bootstrap/byte_search.h) and [marks.h](../bootstrap/marks.h). A successful report lists the primitives used by executable bodies in `runtime_functions`. Their implementations remain trusted.

- `widen` preserves the byte's value. `narrow` requires a value in the byte range.
- `widen`, `contains`, `starts_with`, `is_ascii` and `ascii_eq` are also available in specifications. A prefix test past the end returns false.
- `find_byte`, `find_bytes`, `find_any`, `skip_any`, `skip_range`, `find_control` and `find_non_ascii` return the first qualifying offset at or after the supplied offset. `rfind_byte` looks strictly before it. Each requires an offset at most the length and returns the length on a miss.
- `mark_byte` and `mark_any` return a `u64`. For each `k` below 64, bit `k` is on exactly when `offset+k` is below the length and the byte there matches. The offset can be at most the length. `trailing_zeros` returns the position of the lowest bit that is on, or 64. It's also available in specifications. [Other rules](#bits-at-any-position) apply to a function that uses one of these.

The [tests](../lab/test_byte_contracts.py) compare the compiled Slop search with an independent calculation for every pair of input bytes and every possible search byte. They also test all eight runtime searches on every byte pair at offsets 0, 1 and 2, including examples with empty patterns and reversed limits.

### Output contracts

A function's `stdout` and `stderr` start empty. They record the bytes written during that call, including writes from the functions it calls, in order within each stream. A postcondition sees the final bytes. A loop invariant sees the prefix written so far. A return or a propagated error keeps every write that has already happened. These sequences exist only in the proof. Their mathematical lengths can exceed `usize.max` across many writes.

Every function that can write to a stream needs an `ensures` clause that restricts that stream. This includes private helpers, imported functions and recursive calls. A promise about the exit code does not cover written bytes. Likewise, an output promise does not cover a public return value. A weak promise such as `stdout.len==1` still leaves the caller unable to tell which byte was written. [Try removing a newline](../tools/focus.md#prove-an-output-contract) or [check a loop](../examples/contracts/echo.slop).

| In a contract | Meaning |
| --- | --- |
| `stdout==src` | Write exactly the input bytes to standard output. |
| `stdout==concat(text,"\n")` | Write a byte string followed by one LF. `concat` takes two or more byte strings. |
| `stdout==byte(c)` | Write one byte. The verifier checks that `c` is between 0 and 255. |
| `stderr==concat("bad at byte ",decimal(i),"\n")` | Write a decimal offset as in `report_error("bad",i)`. The argument to `decimal` must fit a signed or unsigned 64-bit integer. |

The [model](../lab/output_logic.py) covers `print_bytes`, `print_line`, `print_view`, `write_byte`, `write_num`, `print_num`, `err_bytes`, `err_line` and `report_error`. The build checks a digest of these helpers. It also lists the operations and assumptions under `output` and names the streams under each function's `writes`. A repeated loop condition or measure cannot perform output.

**What remains trusted.** The proof assumes sequential execution, successful writes and flushing, and agreement between the modeled operations and the runtime. It makes no claim about interleaving between the two streams, delivery after an I/O error or output from the operating system. A failed write can still stop execution. The [tests](../lab/test_output_contracts.py) include a rejected write on Linux, output on both sides of `?`, binary input and every pair of signed and unsigned byte values printed in decimal.

### Optional results

[The optional query](../examples/contracts/optional.slop) uses the same declaration as [the library](../std/option.slop), `type Option[T] = None | Some(T)`. The proof module declares the type locally because the library also defines callbacks and functions without proof contracts. The [native exporter](../compiler/host_focus_proof.slop) checks both constructors, their order and the reference to the type parameter. Each specialization keeps its resolved payload and the identity of its defining module.

A result is either `None` or `Some(value)`. The payload matters only in the `Some` case. That rule applies to comparison, pattern matching, counterexamples and replay. A match needs exactly one arm for each case. Bind the payload in the `Some` arm only.

In a contract, write `out == Some(n)` or `out == None`. Focus gets the concrete `Option` type from the typed side. Equality compares active payloads, including supported nested records and tagged unions. Use a match to inspect a record or `Result` payload. You can also spell out a checked type, as in `Some[u32](n)`. Contracts cannot call user functions.

[Tests](../lab/test_option_contracts.py) compare all nine pairs of possible `Option[Bool]` values against native execution. They also exercise nested options, private invariants, a helper from another module and two different declarations with the same spelling. The [cache](../lab/proof_cache.py) includes the concrete types and which declaration each module can see.

A local binding or reassignment can take its value from a match. Focus merges the result and any changes to outer variables under the selected case. [Adjust a reading](../GUIDE.md#bind-a-match-result) checks the default and both ends of the signed range. The [tests](../lab/test_option_contracts.py) exercise writes and early errors in a single arm. See [loop and return rules](#induction-and-termination) for early exits.

A [match inside another expression](../GUIDE.md#use-a-match-in-an-expression) can have an arm that updates a local. Focus preserves earlier argument values and applies writes only when the corresponding operand runs. [An execution test](../lab/test_option_contracts.py) compares both fields of the resulting record for a missing byte, every present byte and both choices of a Boolean guard.

### User-defined tagged unions

[Classify a reading](../tools/focus.md#prove-a-custom-variant) using two finite types. A `Reading` is `Missing`, `Offline` or `Sample(i16)`. A `Band` has four cases without payloads. The caller `alert` promises to return true exactly when a sample is at least 100.

The [native exporter](../compiler/host_focus_proof.slop) lists the unions visible in each module. Each declaration has its own identity, including when two modules use the same case names. Import the type to bring its constructors into scope. At a call, a contract uses the names from its defining module.

The [verifier](../lab/contracts.py) gives a symbolic input one tag in the declared range and a slot for each payload. A match must cover every tag exactly once. Labels without payloads may share an arm. Focus checks that shared arm once, assuming one of those labels matched. Equality compares tags and only the active payload. A witness and its replay also use only that payload. The name of a case cannot stand for a payload, because `Just(Red)` would then accept every `Just`. The compiler refuses this [in every pattern](language.md#native-guards-shared-arms-and-equality) and the verifier checks it again. In a contract, the verifier also refuses `usize_max` and the name of a declared function, because `Some(limit)` reads like a test for one value. A body can use such a name unless the payload holds a function.

Use comparisons such as `out == High` or `r == Sample(100)` in contracts. A constructor in a contract can take an integer, a Boolean, bytes, a plain record or a supported tagged or optional value. Match a `Result` payload to inspect it. The verifier requires a finite layout.

[Tests](../lab/test_union_contracts.py) compare the classifier and alert with native execution on every signed 16-bit reading plus both empty cases. Other checks cover nested results, writes, bounds guarded by the selected case, module identity, and the difference between an allowed witness and an actual result from the callee.

### Generic records and variants

A [reading](../examples/contracts/readings.slop) carries one sample of type `T` or one of two empty cases. The verifier gets a layout for each concrete use from the compiler. It checks `Reading[u8]` and `Reading[u16]` separately. Adding a caller at another width creates a new proof obligation.

The [type resolver](../lab/data_types.py) identifies a type by its defining declaration and its ordered type arguments. Two modules can both define `Reading`, and two instances can share the same fields while differing in a type argument. In both cases, the verifier treats them as distinct types.

In `out == Sample(n)`, the type of `out` selects the constructor. A containing field or payload can do the same for a nested value such as `Box(Sample(n))`. To select a type directly, write `Sample[u16](n)` or use a parameter in scope, such as `Sample[T](n)`. The program must already use that concrete type. A contract that leaves the concrete type ambiguous is rejected even when the program uses only one.

Plain records compare field by field. Private constructors stay unavailable in contracts. The [tests](../lab/test_data_contracts.py) cover nested records, imports, cache reuse and a [counter that wraps too early](../tools/focus.md#prove-a-generic-variant). The compiled counters match the expected result for all 256 byte values and all 65,536 unsigned 16-bit values.

### Generic function proofs

The [generic first-element query](../examples/contracts/generic_first.slop) has one definition and two callers. The verifier checks both `first[u16]` and `first[u32]`. These results cover every valid input for the listed specializations. A different type needs its own check.

The [native compiler](../compiler/host_focus_proof.slop) exports each concrete body once, with its resolved calls and type arguments. Focus checks all the functions in the program, including imported helpers and the instances they use. Each generic function needs an `ensures` clause and at least one concrete use. A template without a call stops the proof with `unused_generic`. Recursive calls must also satisfy the [termination rules](#induction-and-termination).

In a contract, `T.min` and `T.max` give the bounds of the concrete integer type bound to `T`. Even when `T` appears only in a contract, the [cache](../lab/proof_cache.py) keeps each concrete binding separate. At a call, the callee's type parameters and constructors keep their original meanings.

[The tests](../lab/test_generic_contracts.py) check inferred and explicit types, calls through another template, mutation, failed edits, effect changes and replay. [The walkthrough](../tools/focus.md#prove-a-generic-function) shows why one successful specialization can leave a bug undetected.

### Explicit arithmetic and propagation

Use [the native operators](card.md#choose-an-overflow-policy) in a function body. Keep mathematical arithmetic in contracts. For operands of the same integer type, let `v` be the exact mathematical answer and `L` and `H` the smallest and largest representable values.

- Fallible arithmetic produces `Ok(v)` exactly when `L <= v <= H`. Otherwise it produces `Err(Overflow)`. Focus checks the resolved marker type, including its defining module.
- Wrapping gives `L + ((v - L) % (H - L + 1))` with a nonnegative remainder.
- Saturation chooses `L` below the range, `H` above it and `v` within it.

A postfix `?` returns the original error payload, even when the enclosing function has a different success type. The verifier tracks when a path has already returned and keeps the first error along it. A skipped call contributes no preconditions, assumptions or replay steps on that path. Later arithmetic checks and record invariants also apply only on paths that reach them. The type checker still checks the whole expression.

[Try an edit](../tools/focus.md#prove-an-overflow-policy) that changes the result of an overflowing multiplication. [The tests](../lab/test_integer_contracts.py) also exercise two failing operands, skipped calls, record invariants and a combination of all three policies on every byte input. [Separate arithmetic checks](../bootstrap/README.md#runtime-checks) cover a model of the C helpers. The Focus proof itself stops at the checked Slop bodies.

### Variable operands

The [area example](../examples/contracts/area.slop) multiplies two independent dimensions. Widening both first lets the verifier establish the exact result for every pair of `u32` inputs. Ordinary `*` still needs a proof that the product fits in its type. The [explicit policies](#explicit-arithmetic-and-propagation) can describe a product that overflows, even by several multiples of the type's range.

Every evaluated division and remainder needs a nonzero divisor, including in specifications. In `y==0 || x<=255/y`, the division runs only when `y` is nonzero. Reversing those two conditions fails at zero. Earlier `requires` clauses can establish a bound for later ones. A function with a variable divisor has to prove that the divisor is safe or require that from every caller.

The [signed example](../examples/contracts/split.slop) returns a separate error for each kind of invalid input. Its successful result satisfies `q*d+r==n`, with the sign and size of the remainder fixed by the rounding rule. The [tests](../lab/test_variable_arithmetic.py) check that identity independently of the logical truncation functions, verify all four multiplication policies at both word sizes and compare the compiled operations on every pair of signed bytes.

Nonlinear queries can hit the solver budget and block the proof. A narrower precondition or a more explicit case split can help, as long as every caller can meet the new requirement.

### When the solver gives up

Slop measures solver work in Z3 steps, so a busy computer still does the same amount of work even if it takes longer. The first try on each question normally gets 100,000 steps with seed 0. Some checks can also [split a claim across return paths](#proofs-with-many-branches) or look for a small counterexample. If the question stays open, Slop [tries again](../lab/second_tries.py) in a fresh Z3 context.

| Try | Step limit | What changes |
| --- | ---: | --- |
| Fresh solvers | 100,000 each | Ask the same question with seeds 1, 2 and 3 in turn, stopping at the first answer. |
| Bits | 3 million | Represent bounded integers as signed words wide enough for the intermediate results. Reserve a tenth of the steps to check any example. |
| Indices | 3 million | Apply facts about a range at the indices in the question and where the claim could fail. |
| Longer search | 3 million | Ask the original question again. |
| More bits | 10 million | Retry the word calculation if it used up its steps. |

These retries share a budget of 40 million steps per function. Checking [linked code](#verified-builds) starts with a million steps per question and uses the same retry limits. Slop also sets a 2 GiB memory limit for Z3 in the process.

The word calculation leaves out facts it can’t represent, which gives the solver less to work with when trying to prove the claim. If it finds a possible counterexample, Slop checks it against the full question before using it. A search restricted to small values can find a counterexample. An empty search proves nothing.

When Slop only needs to know whether an example exists, it can ask Z3 to try slices with at most two elements first. For example, one short input is enough to show that a caller can satisfy the `requires` clauses. If that search comes up empty, Slop asks again without the extra limit. The function body still has to work for every permitted input.

For a source question that stays open, Slop can also try [local proof search](#local-proof-search). An ordinary function gets one retry like this, with a million units of work, while programs with recursive definitions or writable slices keep their existing allowance. The kernel checks every local proof, and this extra search never overrides a counterexample.

An unresolved source question has code `unknown`. When checking the body, `--json` reports the open `obligation` and suggests a next step in `help`. A `detail` value of `steps`, `memory`, or `function` shows which limit was hit. On a successful check, `retry_routes` lists any retry methods that supplied answers during that run (`z3` or `local_ranges`). The [proof cache](#when-a-proof-can-be-reused) keeps only successful proofs and checks the solver settings before reusing them.

For a worked example, see [how to help Slop prove a claim about multiples](../docs/verification.md#when-the-solver-gives-up). The [tests](../lab/test_second_tries.py) compare random integer expressions with their word forms, check each use of a range fact and exercise the step and memory limits.

### Bitwise operations

The [flag example](../examples/contracts/README.md#prove-a-change-to-flags) uses the same [bitwise operators](card.md#work-with-bits) in its body and contracts. The compiler supplies the machine type of each operation in the body. It leaves a contract without types, so the [verifier](../lab/bit_logic.py) works them out by the same rules. It does this once, where the clause is written. A recursive call or a proof call can't change the meaning of a clause later.

An operand keeps its own type. This includes a name from a `match`, a `ghost`, a cell of a subrange and the result of a helper. The index of `all` is a `usize`, like the index of a loop. A literal takes its type from its context, as in `out==~0` or `out==(if ready then ~0 else 0)`. If nothing around it has a type, it is a `usize`, or an `i64` if it is negative. The number inside a conversion has no context, so `u8(~0)` asks whether `usize.max` fits in a byte. Write `~u8(0)` to choose eight bits. Slop checks that an integer expression fits the type you name.

Unlike a body, a contract can add or compare numbers of different types. A literal between two types could mean either, as in `out==(3<<31)+n` with a 64-bit `out` and a 32-bit `n`. Slop then stops with `contract_type` and asks you to write the type, as in `u64(3)<<31`.

Both operands of `&`, `|` and `^` must agree on a word type. A shift takes its width from the left operand. The count can have any integer type. Slop proves `0<=count<width` on every path that reaches the shift, including in a contract. Out-of-range counts give `shift_count`. A left shift discards bits past the top. A right shift divides by the corresponding power of two and rounds down, so a negative value keeps its sign.

The model represents each bit with a Boolean. The top bit of a signed word has negative weight. For a constant mask, division and remainder can extract a whole run of adjacent bits. For expressions involving up to six source words, the verifier can check an identity one bit at a time with a truth table. Every position sees every combination of input bits. A shift starts a new word because it moves bits between positions.

When two tables use the same input words, word width and signedness, and match in every row, Slop reuses the first expression. For example, `a & ~b` and `~b & a` always give the same result, while `~a & b` can give a different one.

If the solver cannot decide a scalar question, the verifier can test small concrete values against every known fact and the question itself. A working example can show that a contract constrains its output or give a counterexample. These checks cannot prove that a violation is impossible, so an inconclusive proof still stops the build.

The [source tests](../lab/test_bit_contracts.py) check both expression builders, compare small words with direct calculations and try failing edits. The [runtime proof](../lab/prove_integers.py) checks the C helpers against fixed-width bit operations. The separate checks on [linked code](#linked-integer-checks) still depend on the instructions the compiler chooses.

#### Bits at any position

The rules above suit masks that are known in advance. They can't say much about bit `k` of `a|b` if `k` can be any position. So if a function calls `mark_byte`, `mark_any` or `trailing_zeros`, or shifts a `u64` by a computed amount, [other rules](../lab/bit_sets.py) apply to all its `u64` values. The same goes for a function that calls another with one of these operations in its contract, or uses a record with one in its [`where` rule](#private-record-invariants). The other functions in the program keep the ordinary rules.

These rules treat an unknown word as 64 unknown bits. Its value is the sum of `1<<k` for every bit `k` that is on. Each operation says where its bits come from. Bit `k` of `a|b` is on if it's on in `a` or `b`. In `x<<n`, bit `k` is off when `k<n`. Otherwise it comes from bit `k-n` of `x`. `x-%1` turns off the lowest bit that is on and turns on every bit below it. If `x` is 0, all 64 bits turn on. Two words are equal if all their bits match. A contract can describe every bit of a result with `all`. For example, `all(0,64,|k| (out>>k & 1 != 0) == (k<s.len && s[k]==34))` says that `out` marks the quotes in the first 64 bytes of a text.

Like the ordinary rules, these don't approximate, so they never cause a false alarm on their own. If the solver can't decide, the verifier starts over with the ordinary rules, which know more about the size of a word. If that doesn't settle the question either, it returns to these rules, writes out each claim about up to 64 numbers one number at a time and allows 20 times the work. That mostly helps it find counterexamples. [Saved proofs](#source-proof-certificates) skip this last attempt. The bit rules use [range proofs](#range-certificates) regardless of the rest of the program. Without Z3, a program that only needs these rules for shifts and has no quantifiers tries the ordinary rules first. A function can use these rules for up to 50,000 bits and up to 150 words that build on each other. Past that, it falls back to the ordinary rules.

A `u64` that is only known as a number keeps the ordinary rules. That includes a sum, an element of a vector and the result of `u64(n)`. A claim that depends on both the size and the bits of a word often stays open, such as `m&(m-1)<m`. To show that a loop over the marks in `m` ends, use `decreases 64-trailing_zeros(m)`.

The [tests](../lab/test_bit_sets.py) compare the value and each bit of every operation with Python's integers, for all pairs of 8-bit words and in random programs with 64-bit words. They also check that a false claim leads to an input that breaks it. The [CSV reader](../apps/csv/window.slop) has a larger example. It finds the ends of fields in 64 bytes at once, and its [proof](../lab/test_csv_window.py) rejects 17 planted mistakes. The proof trusts the C code behind the three operations. [Tests](../bootstrap/test_marks.py) compare it with a loop over single bytes.

### Signed arithmetic

[Distance](../examples/contracts/distance.slop) checks two ways a calculation can fail. The difference might overflow. It can also equal `i16.min`, which cannot be negated in `i16`. The contract states the exact mathematical distance on success and when to report an error.

In a body, `x/d` truncates toward zero and `x%d` has the sign of `x` or is zero. Both must have a representable quotient. For example, `i8.min % -1` traps even though the mathematical remainder is zero. Negation and narrowing conversions also need a result in range. A negative literal such as `-128` can itself be a valid `i8`.

In a contract, `/` rounds down and `%` gives a nonnegative remainder. Both require a positive divisor. Use the logical forms `trunc_div(x,d)` and `trunc_rem(x,d)` to describe machine rounding with any nonzero divisor. These forms work on mathematical integers, so a separate range check still applies in the body. For example, `-17/10` and `-17%10` in a contract give `-2` and `3`. The [body of `split`](../examples/contracts/division.slop) gives `-1` and `-7`.

The [signed tests](../lab/test_signed_contracts.py) prove the division identity and the remainder's sign and size without using `trunc_div` or `trunc_rem`. They compare native results for all 65,279 valid signed byte pairs and check both overflow traps.

### Private record invariants

In the [status proof](../examples/contracts/status.slop), `where 100 <= code < 600` describes the valid values of a `Status`. The field names are in scope in this clause. First, the verifier checks that the rule can evaluate safely for every possible set of fields. For instance, `where x.len>0 && x[0]==65` checks the length before reading a byte. Swapping those two checks fails on empty input. Focus also checks that at least one value can satisfy each rule, including those on nested fields. An impossible rule or unknown result stops the proof, even for an unused type.

A function can rely on these rules for its inputs and for the results of checked calls. In return, every constructor must establish its rule on every path that reaches it. The native checker limits construction to the defining module and prevents writable loans into the record. Replacing a whole record still requires a value of the same type.

For `Result[T,E]`, the verifier tracks which case is active and checks each arm under that condition. Only a match can expose the payload. A counterexample shows only the active case. Each arm must bind its payload to a fresh name. The arms of a match inside a contract must return compatible types.

Try [the two-module walkthrough](../tools/focus.md#prove-a-status-filter). The [tests](../lab/test_invariants.py) compare the executable definitions in the proof files with those in the native example, after removing logical clauses and adjusting the import path. Verified builds check these clauses. The runtime guard remains in the executable code.

### When a proof can be reused

Try the [payment walkthrough](../tools/focus.md#reuse-proofs-after-an-edit). On Linux and macOS, the [proof cache](../lab/proof_cache.py) automatically reuses successful checks across worktrees. Each request still loads the complete program, runs native checks, and rebuilds the call graph. The cache also tracks groups of recursive functions and their stack allowances, so a change that creates a cycle can require a new proof for an unchanged caller.

- A function's key covers its resolved signature, visibility, effects, contracts, typed body, output checks and the interfaces of its direct callees. A build checks each public writable argument even if Focus already proved a partial contract. Node offsets are only used to locate diagnostics. A comment can change the edit revision without changing a proof.
- A changed body requires a fresh proof of that function. Callers may reuse their results if the helper keeps its guarantees and the rest of their inputs match. Changing a precondition or postcondition also requires new proofs of the direct callers. When a contract uses a [proof call](#proof-calls), its cache key includes the helper's contract, the body of a [recursive definition](#recursive-functions-in-contracts) and everything that either depends on. Changing a helper used only in a local proof leaves the function's public promises unchanged.
- Changing the import graph, source roots, record layouts, constructor visibility, record invariants, union case order or payloads, `Result` payload types, marker identities, target width, compiler, verifier or solver settings invalidates the shared context. On Linux, Focus checks the Z3 version along with the identity of the loaded library. A change to the library's device, inode, size, or timestamps can trigger a fresh proof, even when its contents stay the same. If Focus cannot identify the environment or access a private cache, it runs the proofs from scratch.
- The shared context covers every Python file in `lab` except the tests, along with Z3's Python files. A running verifier keeps the modules it has already loaded, even after an update. So Slop records these files before loading any proof module and compares them again before using or saving a result. If any of them changed, the run bypasses the cache. An open session ends with `stale_context`. The cache also stays off if Python might be running old bytecode, which can happen after two edits to the same file in one second.

Even on a cache hit, Focus rechecks that each record invariant has a solution. It saves results for functions and modules only after the whole program passes and the revision still matches. Cache records store fingerprints, obligation counts, and warnings about vacuous promises—no source code or solver expressions. To replay a failed witness, Focus rebuilds any missing helper equations from the current checked bodies. The [tests](../lab/test_proof_cache.py) compare reports and diagnostics against fresh proofs.

When Slop trims the shared cache, it also tries to remove private temporary files that are at least a day old. Active writers hold a lock through the rename, so a paused writer can still finish.

Use `--cache-dir DIR` to pick a trusted private directory outside any checkout for this run. Checksums catch corruption, though anyone who can replace the cache could supply a false result. The cache does not store [proof certificates](#source-proof-certificates). Set `SLOP_CACHE_MAX_GB=0` to turn off the [shared cache](shared-cache.md#where-the-records-live) and run proofs from scratch.

## Translated Go runtime proofs

### Heap and stack limits

Suppose a heap has 256 words and the next free word is 192. A request for 64 words fits exactly. A request for 65 fails. Even a request for `usize_max()` must reach the same error without overflowing during the check.

[`fits_range(at,count,limit)`](../std/bounds.slop) promises `out==(at+count<=limit)` over mathematical integers. Its body checks `at<=limit` before comparing `count` with `limit-at`. That subtraction is safe, and the body never needs to add the two inputs. You can use the function in your own Slop programs with `use std.bounds.{fits_range}`.

Every build with [the Go translator](../tools/ts/translate.py) replays a [64-bit source proof](../tools/ts/translate/bounds-64.proof) without Z3. It [checks the contract](../tools/ts/capacity.py) and [matches the library's C](#check-selected-libraries) to the C in the translated program. A weaker contract stops the build even if it has a valid proof.

[The runtime checks](../docs/development.md#check-maps-in-a-translated-program) use that contract to prove that `alloc` checks where the available words end and `enter_frame` checks the stack limit. On success each returns the old position and advances it by the requested number of words. On failure, `enter_frame` stops the program with an [assertion](#runtime-assertions) before the position changes, while `alloc` calls `next_part`. `next_part` stops the program too, unless [copies of the program](../bootstrap/README.md#build-one-result-together) are sharing the heap. When they are, it takes a new part of the heap for this copy, and the checks prove that the part is large enough for the request. `leave_frame` restores the saved position.

The checks assume that the initial allocation succeeds, the heap and stack do not overlap and callers release frames in order. They trust the reviewed word and assertion helpers, and [the C code](../bootstrap/sharing.h) that gives each copy its own part of the heap. The functions that start and end sharing, `open_heap`, `own_part` and `close_heap`, are reviewed and tested but not proved. They leave open how much memory a program needs and whether every caller requests the right amount.

### Slice offsets in translated programs

The Go translator uses [`std.offsets`](../std/offsets.slop) to calculate addresses in bytes or words. Its three public functions accept every value of their input types.

- `element_at` checks the current length. If it returns a position, the entire element fits within the declared extent.
- `subspan` checks the capacity. A range can extend beyond the current length, and a third index can lower its new capacity. The proof covers the new start, length and capacity.
- `has_prefix` checks that the slice is long enough to convert to an array.

The first two functions return an error if the original extent overflows. A zero-width element still needs a valid index. In [the byte-read example](../examples/contracts/README.md#read-a-fixed-width-row), the caller also proves that the extent fits the actual data. The checker can apply scalar product rules inside a proof about a slice. When a proof makes a few reads at computed addresses, the checker keeps the facts showing when two addresses refer to the same cell. Small candidate values can suggest a witness, and any witness must still pass the full array check.

Every build replays the [64-bit proof](../tools/ts/translate/offsets-64.proof) and matches the module's generated C. The [translator](../tools/ts/capacity.py) separately checks the public interface and the syntax of the runtime calls. For example, passing capacity instead of length from `item` to `cell` stops the build. To change a body, regenerate the proof with `./slop certify std/offsets.slop --library element_at --no-z3 -o tools/ts/translate/offsets-64.proof` on a 64-bit host. Changes to the public types or contracts need a review of `OFFSETS_INTERFACE` as well.

These checks rely on the caller to supply the right base, size and width for a live allocation. The remaining generated code still uses `--no-verify`. The Go comparison checks appends of zero-size elements at the largest signed length. Growth has proofs of its own for [bytes](#packed-bytes-in-translated-programs) and for [elements that fill whole words](#whole-word-slices-in-translated-programs).

### Packed bytes in translated programs

A Go byte slice can start at any address, but the translator stores eight bytes in each 64-bit word. Copying a slice can mean building one word out of two, and writing a byte has to keep the other seven. [The runtime checks](../docs/development.md#check-maps-in-a-translated-program) cover the Slop functions that do this work.

The [checker](../lab/ts_bytes.py) first proves that four small functions agree on what the heap holds. `byte_at` reads the byte at an address and `put_byte` changes that byte alone. `eight_at` and `four_at` read bytes from low to high. They touch a second word only when the bytes reach into it, so a read at the very end of the heap stays inside.

From then on the checker treats the heap as a function from an address to a byte. Each claim covers every address, so a write outside the intended range fails too. These functions also have to stay out of the first 128 words, which hold the allocator's cursor and other values the runtime keeps for itself. The proof tracks the cursor separately.

| Operation | What the proof checks |
| --- | --- |
| Copy bytes | The target gets the original source bytes, even when the two ranges overlap. |
| Clear or write text | Exactly the requested range changes. |
| Copy a slice into a text buffer | The buffer gets each byte once, in order. |
| Make a slice | The length and capacity match the request and every byte is zero. An empty slice still differs from nil. |
| Append a byte, a slice or text | The old bytes come first and the new ones follow, even if both come from the same slice. With enough capacity the slice stays where it is. Otherwise it moves to a new block with at least twice the capacity. |
| Append zeros | Bytes left behind by a longer slice are cleared before they can show up again. |
| Swap two bytes | Each byte ends up in the other's place. |
| Convert to an array | The array gets its own copy of the first bytes. A slice that is too short stops the program. |

Each loop needs a proof for one step from any starting point. The finished part of the range has to grow by one byte or one word while everything else stays the same. A loop that could end early fails the check. The proof also covers when these functions stop a program. They do so only for an invalid length, an address inside a word where a whole word is needed or a new block that does not fit in the heap. For a slice that grows, the proof is a little weaker. It shows that the program never stops while the heap has room for twice the old capacity or twice the new length, whichever is more, plus two words.

The proof assumes that the capacity of each slice lies inside a live block, that unused heap words are still zero and that text lives outside the heap. It also assumes that both positions of a swap lie inside the slice and that a slice never grows by a negative count. It does not check whether the generated code that calls these functions meets those assumptions, or how the runtime stores a finished text. The [tests](../lab/test_ts_bytes.py) compile the same functions and run 6,000 random operations. They compare every result with a Python model and verify a checksum of the entire heap. They also confirm that the checker rejects broken versions, including one that reads an extra word for four bytes at the end of the heap. An earlier version did this and stopped the program.

### Whole-word slices in translated programs

Most Go slices hold numbers, pointers, text or structs. Each element fills one or more 64-bit words, or takes no space at all. The runtime handles all of them with the same functions and passes the width of an element in words. Addresses then depend on a length times a width, and solvers struggle with products of two unknowns.

The [checker](../lab/ts_slices.py) replaces each product with an unknown function of the length. It first proves three facts about multiplication, for example, that a smaller index always leaves room for one more element. It then applies those facts to the lengths in each function. One proof covers every width and every length.

| Operation | What the proof checks |
| --- | --- |
| Make a slice | The length and capacity match the request and every word is zero. An empty slice still differs from nil. |
| Grow a slice | The old elements keep their values. With enough capacity the slice stays where it is. Otherwise it moves to a new block with at least a quarter more room, so adding elements one at a time stays cheap. Elements that take no space need no block. |
| Append a slice or zeros | The old elements come first and the new ones follow, even if both come from the same slice. |
| Copy between slices | The target gets the original elements, even when the two slices overlap. |
| Clear a slice | Every element becomes zero and the spare capacity keeps its contents. |
| Swap two elements | Each element ends up in the other's place. |

As with bytes, each claim covers every word of the heap. The functions stop a program only for an invalid length, a size that overflows or a new block that does not fit in the heap. For a slice that grows, the proof is a little weaker. It shows that the program never stops while the heap has room for twice the old capacity or twice the new length, whichever is more, and for at least four elements.

The proof assumes that the capacity of each slice lies inside a live block and that unused heap words are still zero. It also assumes that both positions of a swap lie inside the slice and that a slice never grows by a negative count. Appending single elements calls the proved function to grow the slice, but the translator writes the code that stores those elements, and this proof does not cover that code. The [tests](../lab/test_ts_slices.py) compile the same functions and run 6,000 random operations on elements of zero, one, two and five words. They compare every result with a Python model and verify a checksum of the entire heap. They also confirm that the checker rejects broken versions, including one whose capacity grows too slowly.

### Map writes in the translated runtime

[Run the map checks](../docs/development.md#check-maps-in-a-translated-program) to verify selected Slop helpers in the [Go translator](../tools/ts/translate/README.md). The [checker](../lab/prove_ts_maps.py) reads the selected definitions from [runtime.slop](../tools/ts/translate/runtime.slop) with Slop’s native parser. It type-checks them together and asks Z3 to find a counterexample to each claim. Each case needs a reachable starting state. An unknown answer or an operation outside the [supported expressions](../lab/ts_heap.py) stops the check.

A map has an eight-word header, an array of entries and, when it can hold more than eight entries, a lookup table. Every table word holds two 32-bit entry numbers. Zero means an empty slot. Deleted entries also have a separate set of bits.

| Operation | What the proof checks |
| --- | --- |
| Create a map | The header has room for the key and value widths. They decode to the requested sizes, with one word reserved for an entry when both sizes are zero. |
| Clear a map | A nil map returns without a read. A small map skips the absent table. A dense clear writes exactly the table. A sparse clear hashes only existing entries and updates only the selected half of a table word. |
| Probe or insert | The first slot and each subsequent slot stay in bounds for any hash. Writing an entry number into an empty slot preserves the other half of the word. |
| Release deletion bits | The bit count rounds up to whole words. Releasing a block skips nil and single-word blocks. In a copy that shares the heap, it also skips blocks from before the copies started. Other releases update the block head and the free list for its size. |

The proof uses 64-bit unsigned arithmetic and adds separate checks for operations that would trap. For a table access, it first proves that the offset fits inside the block. It then uses mathematical integers to prove that adding the base address cannot overflow. It also checks the multiplication in the entry address. For the probing loops the checker proves the initial slot is in bounds. It then checks a step from any valid slot. The size-class loop has a fixed limit of 63 iterations, so the checker follows each one.

The starting map must have a valid layout. Its blocks must fit in the heap, be disjoint from other live storage and lie past the 128 words reserved for the runtime. Capacity is zero or a power of two from 2 to 2³¹. The used count must fit the capacity, and the live count must agree with the deletion bits. The proof trusts the parser, the model of Slop operations, Z3 and the reviewed [C allocation and word access helpers](../bootstrap/collections.h). A change to those helpers requires a fresh review.

[Regression tests](../lab/test_prove_ts_maps.py) confirm that the checker catches a missing table guard, a shifted slot offset and the old zero-width calculation. The checks cover these helpers under their stated assumptions. They do not prove that every caller meets those assumptions, that the heap always has room or that the entire translated compiler is correct.

#### Map growth and memory reuse

When a map fills up, it can remove deleted entries to reuse its current capacity or double that capacity. The [growth checks](../lab/ts_growth.py) follow the Slop code that chooses the new capacity. The first allocation holds two entries. A request above 2³¹ entries stops before allocation. If growth succeeds, at least one entry fits after the live ones.

The runtime keeps a list of free blocks for each size class. A block of seven words goes into the list that promises at least four words. A request for five words uses the list that promises at least eight. This rounding ensures that any block in the selected list fits the request. The checker verifies the list index even when the heap has too little space for a new block. It also checks that the runtime removes the first block from the free list before zeroing the requested words.

The proof assumes each free block appears once, in the correct list. Free blocks, live blocks and unused zeroed storage must be disjoint. A [fresh allocation](#heap-and-stack-limits) that runs out of room stops the program before the heap cursor moves. A copy that shares the heap starts with empty lists, so two copies never reuse the same block. On the supported 64-bit target, the C allocator limits a word array to 2⁶⁰−1 words. After the first allocation, a full map requests at most twice its existing storage for entries. This bound keeps the free list index in the reserved area.

If every entry is live, the runtime copies all entries at once. The checker verifies that the direction chosen for each copy preserves unread source words, even when the ranges overlap. When some entries have been deleted, the runtime copies each survivor in order and records how many entries it has kept so far. The checker verifies the recorded count after each step and the entry numbers passed to the new table. An [iterator](#map-iteration-after-cleanup) uses those counts to resume at the right position.

#### Map lookup and deletion

Suppose two keys start at the last slot of a table. The first takes that slot and the second wraps around to slot zero. Deleting the first key marks its entry as deleted and leaves its number in place. A search for the second key can still reach slot zero. Writing zero in the last slot instead would stop the search too early.

The [lookup checks](../lab/ts_lookup.py) follow both the linear scan in small maps and the search through a table. A successful lookup returns the address of the live entry’s value. A miss returns zero. When a value has zero width, the returned address can sit just past the key, and the lookup reads nothing at that address.

Two-word keys have their own lookup, because most of the TypeScript checker's maps use them. It reads the key once and compares both words of each entry. The checks prove that it steps through entries just like the general lookup and uses the same hash as the insertion.

The [table checks](../lab/ts_probes.py) prove that one full turn visits every slot exactly once. A map with capacity for 16 entries has 32 slots. This two-to-one ratio always leaves an empty slot for insertion. The checker represents slots as an array after proving how each write affects the two halves of a word. It checks a lookup after insertion, including earlier collisions, and checks that marking a deletion leaves the other entries reachable.

To clear a large table with few entries, the runtime starts at each used key’s hash and clears occupied slots up to the next empty slot. After each pass, every remaining entry still has an unbroken path from its hash, so its own pass clears it if it is still there. Deleted entries follow the same rule.

The proof assumes a single writer, unique live keys and a valid starting table. Each used entry has one slot, including deleted entries. There are no empty slots between an entry’s starting slot and its location. Unused deletion bits are zero. Deletion takes the result of a current lookup. The runtime compares one-word and two-word keys directly and compares the stored words of all other keys, including empty keys. The caller must keep those words separate from map writes. Whether the translator represents Go keys and their equality correctly is a separate question.

The [native test](../lab/test_ts_lookup.py) compares insertions, lookups, deletions and clears with a Python dictionary. It chooses keys that collide at the last slot and checks both the previous value and the number of live entries after each operation.

#### Map iteration after cleanup

A loop over a map can delete entries and add new ones. When the runtime removes deleted entries to make room, the surviving entries move. If a loop has visited five entries and only three of those survive, its next search should start after the third survivor.

For each old position, a cleanup records how many entries up to and including that position survived. The newest record points to the oldest, and the others point forward in allocation order. A loop remembers the last record it saw. To resume, `map_moved` walks the newer records in order and updates the saved position with each count. A loop that started before any cleanup begins with the oldest record.

The [iteration checks](../lab/ts_iteration.py) verify that each step moves to a newer record and the walk stops at the latest one. Record addresses increase, so their difference bounds the number of steps. The walk uses constant stack space. It keeps each surviving entry on the same side of the cursor, and `map_next` skips deleted entries. A cursor beyond the current end scans nothing.

The proof assumes the saved position and cleanup record belong to the same map and that the records stay allocated and linked in order. These checks cover the runtime helpers. They leave out the translated loop body, whether the loop finishes, and which newly inserted entries it visits.

The [cursor tests](../lab/test_ts_iteration.py) interleave cleanups of two maps. The [Go comparison](../tools/ts/translate/testdata/basics/main.go) inserts and deletes a temporary key 3,010,000 times inside one iteration. The old recursive walk hit the recursion limit on that example.

## Standalone proof jobs and runtime models

### Report storage and cleanup

Run `make prove-report` after [setting up the lab](../docs/development.md#development-setup). It checks one program, [the report](../examples/report.slop), with the current compiler. This is a separate experiment from `focus --prove`. The standalone example can still run with `--no-verify`.

The [reader](../lab/report_flow.py) asks for the generated C and the function index for native and `wasm32-wasi` builds. It recognizes the complete bodies of three specialized consumers and their example caller. Each consumer creates a view in the block around its loop. The only reads through that view are its length and an indexed copy of a request. The callbacks get plain values. The view goes out of scope before a successful return, and the error path returns just a row index.

The reader checks the rest of the translation against a reviewed digest, including the two callbacks, the record destructor and the functions that pass these callbacks to the consumers. A change to that code, an unknown statement or an unsupported use of the view stops the check. Changes to the surrounding code need a fresh review of the model.

The [Z3 model](../lab/prove_report.py) starts with an empty output. At input index `i`, the selected count `k` is between zero and `i`. A collector owns exactly one live vector allocation when `k>0` and none when `k==0`. The sum-only consumer owns none. Growing the backing store preserves a single logical owner. Each proof considers an arbitrary index and prefix, so the check covers every input length that fits the storage assumptions.

| Path | Obligation |
| --- | --- |
| Read | The row fits the borrowed input, the index can advance and no operation invalidates the input. |
| Skip | Advance without changing the selected prefix or the total. |
| Accept | Check addition before appending. Keep every earlier slot unchanged. |
| Overflow | Return the original row index. Free any partial output exactly once. A nonzero starting total can cause an error before the first append. |
| Return | Transfer the collection to the caller. Dropping the cleared source releases nothing. |
| Caller | Release the successful result after reading it. Release the original input on either path. |

The job checks 36 loop obligations for each native word width (32 and 64 bits) and for 32-bit WebAssembly. It checks two more caller paths per translation. Each condition must be reachable and its negated claim unsatisfiable. The caller check allows either outcome, even though the four literal rows in the example succeed.

**Limits.** The proof assumes valid input storage, a request width of two machine words, one word per duration and a matching signed pointer width. It reuses the [vector arithmetic model](../lab/prove_vector.py). It trusts the reader, the translation into solver terms, Z3 and the runtime behavior of moves, drops and successful allocations. The allocator must keep live buffers disjoint and preserve the existing elements on growth. Printing must complete normally without changing vector ownership. This leaves allocation failure, process termination, arbitrary C semantics, machine code and general compiler correctness open.

[Mutation tests](../lab/test_prove_report.py) rebuild the compiler with the cleanup for `?` removed. The resulting proof fails on an overflow after a successful append. They also test shallow copies, wrong bounds, view escapes and missing caller cleanup. [Native tests](../bootstrap/test_iter.py) trace allocations and exercise both early exits. The [WebAssembly tests](../tools/test_wasm.py) compare execution with native output.

### Checked folds over borrowed slices

Run `make prove-stream` to check [the original sum](../examples/pipeline.slop) and [the version that reports the row](../examples/row_error.slop). Each adds the even elements of a read-only `[u32]` slice. If the exact sum fits, the result is `Ok(sum)`. Otherwise the fold returns `Err` at the first addition that would overflow. The indexed version keeps `Overflow` and the zero-based index in the supplied slice. Odd elements still count toward that index.

The [reader](../lab/stream_flow.py) follows the generated C from `sum_even` through the specialized loop, the predicate, the step and, where present, `at_row`. It checks that each iteration reads once and that failure returns immediately. There is no intermediate collection. The [shared reader](../lab/emitted.py) checks the indexed spans and a digest of the remaining C, including callback signatures, layouts and function aliases. An unrecognized statement or a change to that surrounding code stops the proof.

The [induction](../lab/prove_stream.py) starts at zero. At the top of iteration `i`, the accumulator equals the mathematical sum of all even values strictly before `i`. That sum is even and fits in `u32`. The next element can be any `u32`. Skipping an odd value leaves the sum unchanged. Adding an even value either preserves the invariant or crosses the limit. Every earlier step stayed in range. Since no element can reduce the sum, later elements can never undo an overflow. The index counts all inputs and the remaining length decreases on each continuing step.

Z3 checks 12 obligations on the plain fold and 13 on the indexed fold. It repeats those checks for 32-bit native, 64-bit native and 32-bit WebAssembly. Every obligation needs a reachable path. A solver limit or an unknown result fails the run. [Tests](../lab/test_prove_stream.py) compile three incorrect Slop edits and check that each produces a counterexample. They also compare each function with a separate calculation on 163,296 slices, including empty slices and nonzero offsets. WebAssembly execution requires Zig and Node.

This experiment uses the [integer](../lab/prove_integers.py) and [vector](../lab/prove_vector.py) helper models. It assumes a valid immutable slice, four-byte elements, matching pointer and word widths, and correct tag and payload layouts. It trusts the readers, hand translation, C arithmetic and Z3. It leaves arbitrary callbacks, compilers and machine code unproved. `focus --prove` still excludes loops.

### UTF-8 and text slices

Run `make prove-text` to check the [UTF-8 reader](../bootstrap/runtime.h) and [text operations](../std/text.slop) in the native and WebAssembly translations of [the example](../examples/text.slop). The [model](../lab/prove_text.py) reads selected comparisons and constants from the C code and checks the rest against a reviewed digest.

The reader starts at a scalar boundary. When a word contains only ASCII, the reader advances by eight bytes. Otherwise the reader examines one leading byte and up to three continuation bytes. The independent specification reconstructs the scalar from its payload bits. It requires the shortest encoding, excludes surrogates and limits the value to U+10FFFF. A failed step leaves the offending sequence's start as the error offset.

Eleven checks cover the word mask, continuation reads, accepted prefixes and progress. Another 13 at each word width cover construction, guarded reads, slicing and the scalar count. In a valid sequence, every byte whose high bits are `10` belongs to a scalar that began earlier. A slice can use any two ordered boundaries, including the end of the text.

[Mutation tests](../lab/test_prove_text.py) require counterexamples for 20 changes. [Execution tests](../bootstrap/test_text.py) check every Unicode scalar value and compare all 65,792 one- and two-byte inputs with Python's strict UTF-8 decoder. Running the WebAssembly version requires Zig and Node.

The proof assumes valid immutable storage, the module's construction rules, the reviewed translation of its loops and helpers, C semantics and Z3. It leaves compiler correctness and storage lifetimes open. These operations preserve the original bytes. They leave out normalization and grapheme segmentation.

The same job checks [streaming validation](../std/utf8.slop). The [incremental model](../lab/utf8_flow.py) compares the leading byte and first continuation rules with the whole-input reader. At each word width, nine checks cover these rules, absolute offsets, progress, counter limits and what happens when the input ends. They assume chunks arrive once in order and `find_non_ascii` returns the exact end of an ASCII run. [Ten more mutations](../lab/test_prove_text.py) test those assumptions about the generated code.

[Execution tests](../bootstrap/test_utf8_stream.py) try all split positions in every scalar, including empty chunks. They feed each two-byte input one byte at a time and compare the result with whole-input validation. They also check errors across a 64 KiB read boundary and counters near `usize_max()`.

### Publishing a new file

A short write succeeds for only part of the data. If a write accepts 3 bytes out of 10, the next request must start at byte 3. `make prove-copy` checks that step and the decision to publish the finished file. It uses the native translation of [the copy example](../examples/copy_file.slop) and the [Linux output helpers](../bootstrap/file_sink.h).

The [reader](../lab/copy_flow.py) extracts the loop guards, scratch exits, publication flags and error handling. It checks the rest of the generated program and the relevant runtime sources against reviewed digests. A change outside those extracted parts requires a new review. The [model](../lab/prove_copy.py) runs 36 checks at 32 bits and again at 64 bits.

| Step | What the checks establish after a successful open |
| --- | --- |
| Write | Each successful write extends the prefix by the number of bytes accepted. An error stops later writes. |
| Read | A completed chunk extends the input and output prefixes equally. Each iteration releases its scratch scope, even on an error or EOF. |
| Finish | A copy can publish only after EOF, successful writes and successful closes of the input and staged file. Running out of reads discards the staged copy. |
| Rename | An existing name blocks publication. A lost reply or a failed directory close after publication produces `CreationUnknown`. |
| Cleanup | Cleanup tries to cancel any unfinished file. Repeating a final action through an alias cannot publish twice. The first error survives cleanup. |

The [tests](../lab/test_prove_copy.py) require counterexamples for 29 changes, including four edits recompiled from Slop. On Linux, a separate reference calculation checks 1,792 combinations of input, write, close, rename and removal outcomes against the compiled copy. It also counts the temporary files left by failed removals.

The proof assumes valid bytes, serialized handle use, normal scope cleanup and a trusted local directory. Reads supply the stream and writes accept the prefix they report. A close consumes its descriptor. The filesystem must honor no-replace renames. Only `EIO` and `EINTR` can hide a successful rename in this model. The checks rely on the translation into solver logic, C and runtime semantics and Z3. Allocation, path lookup, compiler and kernel correctness, termination and power loss stay outside the proof.

### History search and reference counts

Run `make prove-history` to check the arithmetic behind [`std.history`](../std/history.slop). The [model](../lab/prove_history.py) reads selected comparisons and count changes from Slop and the stamp guard from C. It checks the rest of those definitions against a reviewed digest. Any change outside the recognized expressions needs a fresh review.

The 19 checks at each of 32 and 64 bits distinguish a page's inclusive highest key from its exclusive ending rank. They cover binary search progress, bounds inside a partial page, the last reference to a shared page and the use of a fresh stamp when a slot is reused. [Changing a comparison](../lab/test_prove_history.py) can produce a counterexample.

The model assumes sorted nonempty pages, correct directory boundaries, one link per page per directory, one release per link, serialized publication and valid vector operations. It trusts the hand translation and Z3. The [execution tests](../bootstrap/test_history.py) check how the code builds and retires pages. Directory construction, allocation, destructors and general memory safety remain open proof obligations. The separate `focus --prove` profile rejects opaque records.

### Parallel chunk proofs

The native [`sum_chunks` runtime](../bootstrap/chunks.h) gives each worker a nonempty part of the input, an absolute byte offset and the same immutable context. A chunk ends immediately after a delimiter at or past 256 KiB, or at the end of the input. Empty input calls no worker and contributes zero. The calling thread participates even if a thread launch fails.

The [verifier](../lab/chunk_logic.py) checks the named worker as a dependency. Each worker needs a contract. The caller must establish its preconditions for every possible chunk, including a short final one. Context records can hold immutable values. A worker can own local storage. Writable shared data, nested parallel traversal and stderr writes stay outside this profile.

The proof requires a worker's contribution to lie between zero and its chunk length. This bounds every partial sum. A stronger contract can establish an exact total when each contribution is zero, the length or the count of a fixed byte. Weaker worker contracts give the caller only a bound. A `reduction` witness can describe a total the current implementation never produces.

[The byte counter](../examples/contracts/parallel_count.slop) uses `count_byte(s,c)` in a postcondition and loop invariant. The [count rules](../lab/tally.py) express the count of a range as the difference of two prefix counts. Moving forward one byte adds one to the count exactly when that byte matches, so adjacent chunk counts add up to the total for the whole input. The verifier uses only the prefix positions mentioned in the proof. A failed solver proof can show an abstract `count` witness. For [saved witnesses](#byte-count-certificates), the checker verifies the count against all the bytes. `count_byte` is unavailable in preconditions and record invariants.

A worker can stay silent or [copy its entire chunk](../examples/contracts/parallel_echo.slop). The caller proves that the output buffer fits after rounding its capacity up. Workers claim chunks in order and may finish in any order. Only the worker holding the next unpublished range can publish. The output proof uses that rule to reconstruct the input byte for byte.

Run `make prove-chunks` to check the [runtime model](../lab/prove_chunks.py) at 32 and 64 bits. A verified build runs 19 checks for its own target. The JSON report names each worker, its call site and the digest of the reviewed sources. [The tests](../lab/test_parallel_contracts.py) change publication and partition rules, force partial launches and compare actual output across chunk boundaries.

The same command runs five more checks at each width for failed visits. They check how workers pick the earliest failure, which worker can append its unfinished output and why a timeout can't skip a gap in the output. A visitor that fails on its turn holds the lock until the process exits. The runtime publishes a completed group before adding its contribution, so even an overflow leaves that group in the output. The bound on verified contributions rules out that overflow. These five failure checks run separately and leave the 19 certificate checks in saved proofs unchanged.

**What remains trusted.** The model assumes valid storage, correct synchronization, successful allocation where needed and agreement between the model and the C runtime. It proves safety of claims and publication under those assumptions. It leaves OS scheduling, eventual completion, delivery of bytes and signals, and the implementation of the thread primitives open. WebAssembly builds reject `sum_chunks`.

### Supervised chunk results

[`try_sum_chunks`](../bootstrap/supervised_chunks.h) uses the same chunk boundaries and sum rules as [`sum_chunks`](#parallel-chunk-proofs). Each pure worker runs in a separate process with a read-only view of the input. The dispatcher sends the two byte offsets of a chunk and accepts its result in input order. It needs both a matching publication and an acknowledgement. It never sends the same job twice.

The [counter](../examples/contracts/supervised_count.slop) proves that `Ok(n)` carries the exact number of LF bytes. `Err(at)` gives the start of the first unconfirmed chunk. The caller can rely on `at<src.len` and on `at` being zero or immediately after a delimiter. Even a worker that computes the right answer can disappear before confirming it. Because of that, the proof allows failure on every nonempty input. A `supervision` witness shows a possible loss, including the offset. Empty input needs no workers and gives `Ok(0)`.

Run `make prove-receipts` for 32-bit and 64-bit targets. The [model](../lab/prove_receipts.py) uses 17 checks from the [worker protocol](#ordered-worker-receipts) and 11 checks on the code that accepts contributions. It checks sequence numbers, confirmation, bounds and the rule that only a complete sum can be returned. The build runs these checks for its target and records the runtime digest in `parallel.supervision`. [The tests](../lab/test_supervised_contracts.py) reverse each guard, interrupt real workers before and after confirmation, and check that a new team can start after a failed run.

The proof assumes the runtime follows the model, including how each slot maps to its submitted range. It also assumes valid storage, successful synchronization and enough memory. It cannot promise that a worker replies, that a blocked process will finish or that the dispatcher survives a crash. WebAssembly builds reject this operation.

### Ordered worker receipts

`make prove-workers` checks the [worker protocol model](../lab/prove_workers.py) on 32-bit and 64-bit targets. It reads selected ticket, sequence, publication and overflow checks from [the C runtime](../bootstrap/workers.h) and [the list consumer](../examples/worker_filter.slop). It checks the rest of those sources and [the Slop library](../std/workers.slop) against a reviewed digest.

At each width, 19 checks cover queue capacity, ticket freshness, retirement in order, publication, acknowledgement, selection bounds and the arithmetic of a checked sum. A batch that loses its reply consumes one sequence number. Its result cannot appear as a confirmed selection. [Mutation tests](../lab/test_prove_workers.py) challenge those guards and require a counterexample or a fresh review.

The model assumes one serial dispatcher, exclusive ownership of each active ticket, valid mappings, ordered packets per socket, one publication at most per job and a worker that waits for a new job after replying. It trusts the hand translation, slot transitions, vector cleanup and Z3. It leaves scheduling, eventual delivery, process termination, external writes and crash recovery open.

[The execution tests](../bootstrap/test_workers.py) interrupt real processes before and after publication. A test hook appends and syncs a journal entry after sending a publication, then kills the child before acknowledgement. The dispatcher returns an uncertain receipt. The journal shows one write. This test leaves durable delivery across dispatcher crashes as a separate problem.

## Semantics and background

### What a contract means

The scalar lab can prove the body of [`transfer.slop`](../examples/transfer.slop). Focus also checks the [version with callers](../examples/contracts/payment.slop). The rest of this section describes the broader design, including features outside today's proof profile.

For a terminating function, every well-typed input satisfying the precondition must reach a result that satisfies the postcondition. This includes early `Err` returns. The proposed verifier would also check access rights, cleanup, type invariants, bounds and each machine operation. A result can be safe and still fail its contract.

```slop
fn transfer(mut src dst:u32,n:u32)->Unit
  requires n <= src && dst+n <= u32.max
  ensures src == old(src)-n && dst == old(dst)+n
= {
  src = src-n
  dst = dst+n
}
```

Reason about a call as a pure state transformation. At entry call the values `s0,d0,n`. Prove the two destinations denote disjoint initialized storage, then prove `n <= s0` and `d0+n <= 4294967295`. In the body, `s1 = s0-n` and `d1 = d0+n` are mathematical equations with separate range obligations. At exit substitute `s1,d1` for `src,dst` and the entry values for `old`. No other caller-owned storage can change in this fragment. The implementation can still write two registers or memory locations in place. Calling with the same cell twice would invalidate that proof.

- Omitted `requires` means true. Multiple clauses conjoin. Omitted `ensures` establishes only type, invariant and frame guarantees. Record this as **safety only**. A satisfiable precondition does not prove a useful specification. Warn on tautologies, try simple mutations and report surviving alternatives. Strengthening a precondition requires checking all callers.
- Specifications are total, side-effect-free and erased after verification. Integers lift to mathematical integers. In this profile logical `/` and `%` require a positive divisor. Logical division rounds down and `x%d` equals `x-d*(x/d)`, so the logical remainder is nonnegative. Use [the truncation forms](#signed-arithmetic) to describe signed machine division when inputs may be negative. `old(place)` reads a value as it was at function entry. In `old(xs[i])`, a parameter used in the index also takes its entry value. A loop variable, a match variable or `out` didn't exist at entry, so those names take their current values in the index and aren't allowed anywhere else in `old`. `out` is the returned value. Implication and Boolean connectives guard partial accesses, so well-definedness is proved only on the paths evaluating them.
- A record's `where` clause is a construction and visibility invariant. Open it only under exclusive access. Re-establish it before exposing the record, borrowing the whole record, invoking an observer or leaving via any exit. An error result does not roll back earlier writes. The [meter example](../examples/meter.slop) computes its fallible value before the first write and explicitly promises unchanged state on error.
- The total proof profile accepts deterministic code with a finite value model, exclusive state, local computation and verified callees. In that profile there is no ambient I/O, allocation, synchronization, suspension, unproved foreign dependency or divergence. The wider language still requires static type, ownership and machine-safety checks. Resource exhaustion and hardware faults are outside the functional theorem.

### Small proof core

The following rules describe the proposed verifier. The native [disk cache](../bootstrap/README.md#persistent-native-cache) stores generated C and information for rechecking functions. It stores no proofs.

Elaborate pipes, operator resolution, `?`, pattern matches, closures and trait calls **before** generating obligations. Use a typed control-flow graph with explicit values, branch conditions, call contracts, initialization state, loans, assignments, drops and returns. Keep a mapping to source spans. No solver search for missing program types.

For path facts `P`, entry and type facts `D`, and goal `G`, first require satisfiability of the entry domain. A proof query asks whether `D && P && !G` is satisfiable. Unsatisfiable discharges that goal. A model supplies a witness. Unknown, unsupported logic or resource exhaustion leaves an open obligation. An open range, bounds, divisor, conversion or disjointness obligation rejects the program in every profile. No implicit trap or runtime fallback exists. Choose explicit fallible arithmetic, `get` or a checked conversion and handle its result. For overlapping places, restructure the call or prove separation first. A call may assume a postcondition only after proving the precondition. Check both branches for static errors even when a branch is unreachable.

| Construct | Verification condition or transfer |
| --- | --- |
| `if b then t else f` | Prove the test is defined. Check arms under `P && b` and `P && !b`. Join initialized places by intersection and keep only compatible loan states. |
| `a+b:T` | Prove `T.min <= a+b <= T.max` before using the exact sum. A later subtraction cannot excuse overflow. |
| `xs[i]` | Establish access rights and `0 <= i < xs.len` on the evaluating path. |
| `x = e` | Require an exclusive writable place and a well-typed value. Use a fresh version of `x`. Preserve disjoint places. |
| `r = f(args)` | Resolve the exact instance and row. Prove modes, separation, invariants and preconditions. Introduce fresh versions of result and write set only. Assume its admitted postcondition with entry snapshots. |
| Loop or recursive call | Establish and preserve the invariant. For total code, prove a nonnegative measure strictly decreases between successive loop entries or on each recursive edge in the component. At exit assume the invariant and negated guard. |
| Return, including `?` | Check result, restored mutable inputs, invariants, cleanup and all postconditions on that path. |

For example, this proposed loop exposes both the inductive fact and the decreasing measure.

```slop
fn count(n:u32)->u32
  ensures out == n
= {
  let mut i = 0
  while i < n
    invariant i <= n
    decreases n-i
  {
    i = i+1
  }
  i
}
```

The guard and invariant make `i+1` safe. At exit, `i <= n` and the negated guard give `i == n`.

Start automatic proofs with quantifier-free linear integer arithmetic. Allow multiplication by constants and division by positive constants. Split finite constructors by tag. Add fixed-width bitvectors for wrapping operations, and array select/store for slices, as separate supported theories with explicit conversions and budgets. Do not pretend unrestricted nonlinear arithmetic, induction or higher-order equality is automatic. Explicit erased lemmas need their own total proofs. An opaque call has only the guarantees on its interface. Check recursive groups together with descent obligations, never by a cycle of unproved summaries.

The checker's deterministic policy should pin solver build, target, seed, assertion order and a resource budget per query. Cache keys include all of them. An operational wall-clock interruption returns unknown. Never cache an interrupted or unknown result. Replay results on clean builds to detect solver drift. Record dependencies transitively.

| Status | Permitted use |
| --- | --- |
| Proved | All relevant obligations discharged under the stated input domain and proved dependencies. May support callers and check elimination. |
| Checked | A decidable predicate is really tested at a boundary. Only its success path gets the fact. A typed failure path is required. |
| Assumed | An explicit trusted external contract. Any dependent conclusion is conditional and excluded from a proved-only build. |
| Open | Missing proof, timeout or unsupported obligation. Cannot be consumed as a theorem. |

The trusted base includes the front end, ownership and effect rules, obligation generator and solver. Correct execution also requires correct lowering, backend, target and boundary implementations. For linear integer questions, [certificate replay](#source-proof-certificates) can check the answers independently of the solver. The lab still trusts its encoding. It proves neither the compiler nor general memory safety.

### A model edits one body

An editor can hide most of the program. The checker must still know all of it.

The [native Focus tool](../tools/focus.md) displays a function and its direct signatures and checks optional revision keys against the sources, resolved imports, target, function and compiler binary. Ordinary edits go through C generation. The optional proof step above checks a fixed contract instead. Neither path writes the file. The steps below describe the full target.

1. **Request.** Identify a declaration and a typed hole. Freeze the source revision, hole span, expected type, in-scope names, live loans and moves, path facts, permitted effects, write set, postconditions and termination budget. Include callable signatures and proof status. The whole-body hole in the lab is the expression after `=`.
2. **Render.** Return a budgeted projection with a revision key. The editor retains the full digest as transport metadata, binds it to the pending edit and sends only the goal and relevant facts to the model. A short edit handle suffices when multiple edits are pending. Prefer locals and direct dependencies. Use stable qualified IDs for omitted details and a one-hop `expand(id)` request. Bound the number and total bytes of expansions per edit. If the goal itself cannot fit, return `context_too_small` with the required size. Never truncate a predicate into a different predicate.
3. **Replace.** Parse exactly one expression or block. A separate interface-edit operation is required for imports, types, effects, contracts, assumptions or proof settings. Reject a stale base. Re-resolve names and dependencies introduced by the candidate. Recompute the enclosing function's types, loan states, effects and verification conditions from compiler-owned data.
4. **Validate.** Hash the complete transitive interface closure, including layouts, imported facts, trait instances, proof provenance, compiler and target settings. Recheck invalidated callers and recursive groups. Reuse unrelated proofs only when their keys match. Require the same answer as a clean rebuild. Validate the current revision again when committing an edit atomically.
5. **Respond.** Return the first actionable diagnostic with a source span, reason and a small witness. Page additional diagnostics on request. Mark symbolic callee outputs as contract witnesses until replay confirms reachability. If an abstract output permits an impossible result, show the responsible callee and missing fact. After repeated identical failures, request a local annotation or flag the upstream contract for separate review.

For [mid](../examples/mid.slop), the editor can send only `(lo+hi)/2`. One possible response, in candidate-relative coordinates, is

```json
{"error":"out_of_range","line":1,"column":4,"inputs":{"lo":1,"hi":4294967295}}
```

Sending `lo` fails the postcondition for `lo=0, hi=2`. It would pass the weaker `lo <= out <= hi`, demonstrating why the model cannot change the goal during repair. Sending `lo+(hi-lo)/2` proves the subtraction, division, addition and exact result. The [lab](lab.md) demonstrates this interaction for a single function with no dependencies.
