# Verification guide

Slop checks contracts by default for `check`, `build`, `run`, `wasm`, and `test`. This guide covers how proofs work, how to write and replay them (with or without Z3), how to speed up partial programs, and how to check whether a contract says enough.

[Language guide](../GUIDE.md) · [Worked examples](../examples/contracts/README.md) · [Libraries & Wasm](libraries.md) · [Design & internals](../design/verification.md)

[Setup](#verify-a-program-before-you-run-it) · [Local proofs & assertions](#prove-a-fact-inside-a-function) · [Dropping checks & `--partial`](#drop-overflow-checks-a-proof-makes-redundant) · [Saved proofs & `--no-z3`](#save-and-replay-a-proof) · [Contract strength & versions](#see-what-a-contract-leaves-open) · [Selected libraries](#check-selected-libraries-in-a-larger-program)

## Verify a program before you run it

`check`, `build`, `run`, `wasm`, and test builds all require a proof by default (you can also pass `--verify` explicitly). If a proof fails, the command stops and never retries without verification. To skip verification for a single command, pass `--no-verify`. Native compiler checks still run in that mode, but contract clauses such as `requires` and `ensures` are ignored, so code that breaks its promises can still run.

Slop uses Z3 to search for answers. Before `slop check`, `slop build`, `slop lib`, or `slop wasm` accepts a fresh source proof, `build/slop-verify` checks the evidence against the questions Slop built from your source. The same native checker runs for `--no-z3`, `--proof`, `slop certify --recheck`, and the proofs inside any library checked with `slop verify`. If the checker is missing or rejects a proof, the command stops. Run `make ready` in a source checkout to build it. Prebuilt releases already include it.

[This program](../examples/contracts/increment.slop) adds one to a byte. At 255 the result would overflow, so every caller must establish `n < 255`. The proof checks the body for every permitted input, even though `main` only calls it with 41.

```slop
fn add_one(n:u8)->u8 !{}
  requires n < 255
  ensures out == n+1
= n+1

fn main()->usize !{}
  ensures out == 0
= if add_one(41)==42 then 0 else 1
```

For this example you can [build without Z3](#build-without-z3-or-a-saved-proof) or [prove a proposed edit](../tools/focus.md#prove-edits-without-z3) before saving it. For the default verifier, run `make check` and install Z3 with Python 3.12 or later. (For the full contributor test and benchmark environment, see [docs/development.md](development.md#development-setup).)

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/verification-requirements.txt
./slop check examples/contracts/increment.slop
./slop run examples/contracts/increment.slop
./slop build --json examples/contracts/service.slop -o build/service
./build/service
```

Slop uses the Python in its own `.venv` when one exists and falls back to `python3` otherwise. To use a different interpreter, set `PYTHON`. Z3 can come from a virtual environment, your system, or `pip install --user`. Slop [ignores Python's own search settings](../design/verification.md#checking-a-project-you-dont-trust), including `PYTHONPATH`.

The first check proves four obligations, and both programs exit cleanly without printing anything. The [service](../examples/contracts/service.slop) checks server-error boundaries across three files, and its JSON report lists the files, functions, solver, native word size, and hashes of the generated C and executable. When you use `run`, Slop preserves the program's output and exit status.

Try changing `add_one(41)` to `add_one(255)` in a copy, and the caller will fail the precondition. In a fresh copy, change the body of `add_one` to `n`, and the function fails its own postcondition. By default, neither broken build can overwrite a working executable.

A verified program needs a contract on `main` and on any public function that returns a value or writes to a parameter, and that contract must [cover each output](../design/verification.md#cover-each-output). A private helper that doesn't write to a stream can skip its postcondition, in which case its callers can rely only on the output types (look for `safety_only` in the report). For details, see [the supported language and trusted components](../design/verification.md#verified-builds), or use [Focus](../tools/focus.md#prove-an-edit) to check a library without a `main` or try an edit in memory.

## Prove a fact inside a function

How do you find the midpoint of two `u32` indices when their sum might overflow? The [midpoint example](../examples/contracts/midpoint.slop) halves the distance between them first.

```slop
pub fn midpoint(lo hi:u32)->u32 !{}
  requires lo <= hi
  ensures lo <= out <= hi
  ensures 2*out <= lo+hi < 2*out+2
= {
  let half = (hi-lo)/2
  prove half <= hi-lo
  prove lo+half <= hi
  lo+half
}
```

The first `prove` checks that half the distance fits in the gap, and the second checks that adding it to `lo` stays within the upper bound. The contract can safely write `lo+hi` because contracts use mathematical integers, while the compiled executable never adds the two indices directly.

```sh
./slop check examples/contracts/midpoint.slop
./slop focus midpoint --file examples/contracts/midpoint.slop --prove \
  --replace 'prove lo+half <= hi' 'prove lo+half < hi'
```

The second command should fail: when both indices are 1, the distance is zero and the midpoint equals the upper bound. Focus points straight to the failed claim and leaves the file untouched.

Use [`prove`](../design/verification.md#local-proof-statements) for an intermediate fact inside a function, and `ensures` for a promise callers can rely on. A `prove` statement never generates a runtime check, even with `--no-verify`.

## Keep a check at runtime

Use `assert(condition,message)` for a check that should still run with `--no-verify`. In a verified build, Slop proves that the condition is true whenever the call runs.

The [reservation example](../examples/contracts/reserve.slop) has four slots left, and its caller asks for exactly four.

```slop
pub fn reserve(at count limit:usize)->usize !{}
  requires at<=limit && count<=limit-at
  ensures out==at+count && out<=limit
= {
  assert(at<=limit && count<=limit-at,"request exceeds capacity")
  at+count
}

fn main()->usize !{}
  ensures out==0
= if reserve(60,4,64)==64 then 0 else 1
```

Check the example without Z3 or run it with the [saved proof for a 64-bit native build](../examples/contracts/reserve-native.proof).

```sh
./slop check examples/contracts/reserve.slop --no-z3
./slop run examples/contracts/reserve.slop --proof examples/contracts/reserve-native.proof
```

To see both checks fail, make a copy that asks for five slots.

```sh
sed 's/reserve(60,4,64)/reserve(60,5,64)/' examples/contracts/reserve.slop >build/over-capacity.slop
./slop check build/over-capacity.slop --no-z3
./slop run build/over-capacity.slop --no-verify
```

The first Slop command reports the call that violates the precondition. The second runs the program, which prints `Slop runtime error: request exceeds capacity` and exits with status 2.

If you have Zig installed, you can check the linked WebAssembly instructions with the [32-bit proof](../examples/contracts/reserve-wasm.proof).

```sh
./slop wasm examples/contracts/reserve.slop --proof examples/contracts/reserve-wasm.proof --require-code-proof -o build/reserve.wasm
```

An [assertion](../design/verification.md#runtime-assertions) takes a `Bool` and a `Bytes` message. Slop evaluates both arguments even when the condition is true. Use a [`prove` statement](#prove-a-fact-inside-a-function) when the check belongs only in the proof.

## Drop overflow checks a proof makes redundant

[This program](../examples/contracts/byte_total.slop) adds up to 16 MiB of bytes. The loop invariant shows the sum always fits, so checking each addition at runtime only slows it down.

```sh
./slop build examples/contracts/byte_total.slop -o build/byte_total
printf 'abc' | ./build/byte_total
```

The build reports `1 overflow check removed`, and the program exits with status 43 (the total modulo 251). If you remove the `requires` line from `total` in a copy, the proof fails and Slop builds nothing.

When every function in a native program is verified, Slop drops all overflow checks on `+`, `-`, and `*`. In a partially verified program, it drops them in [the part you prove](#speed-up-one-part-of-a-program). Slop also drops any [loop progress checks](../design/verification.md#progress-in-while-loops) it can prove, while keeping index, division, conversion, and allocation checks. To keep the overflow and progress checks as well, pass `--keep-checks` to `check`, `build`, or `run`. For the trade-offs, see [what happens if a proof is wrong](../design/verification.md#dropping-overflow-checks).

## Speed up one part of a program

You don't have to prove an entire program to speed up part of it. [This program](../examples/compare_files.slop) prints how many bytes differ between two files. Slop can't prove the file-reading code yet, but it can prove [the counting library](../examples/contracts/differences.slop) when you build with `--partial`. You'll need Python 3.12 or later and [Z3](#verify-a-program-before-you-run-it), or you can add `--no-z3`.

```sh
./slop build --partial examples/compare_files.slop --root . -o build/compare_files
./build/compare_files examples/line.txt examples/count.txt
```

Slop tries to prove each function on its own. The build reports `2 of 6 functions proved · 9 of 9 overflow checks removed` and names the two functions, both in the library. The other four have no contract and no arithmetic to check. The program prints `8` and exits with status 1 because the files differ.

The library compares blocks of 192 bytes and counts each block in a `u8`, which holds up to 255. The proof shows that a block's count never goes past 192. With no check after each addition, the C compiler can compare 16 or more bytes at a time. On two 16 MiB files, that takes [7.7 to 15.5 times fewer instructions](../benchmarks/README.md#dropping-checks-in-part-of-a-program), and once the files are in memory, the whole command runs about 1.5 to 2 times as fast. Not every loop benefits as much: with a single `usize` counter for the whole file, GCC gains less and Clang's build can actually get slower.

On an x86-64 processor with AVX2, both libraries need even fewer instructions, and the one with a `usize` counter improves with Clang too. Because AVX2 processes 32 bytes at a time but isn't available on every processor, Slop emits [two versions](../design/verification.md#versions-for-newer-processors) of simple loops without overflow checks and picks the right one at runtime. The binary still works on any x86-64 processor without any extra flags.

Some counters don't even need a proof. If a `usize` starts at 0 just before a `for` loop and that loop adds 1 to it in only one place, it can never be larger than the number of passes. The compiler knows this and leaves out the check in every build. Without its contract, [the library with one counter](../benchmarks/no_contract.slop) is just as fast in a `--partial` build. A counter that could go up twice in one pass keeps its check. Here is [the exact rule](../design/verification.md#counters-in-for-loops).

If an edit breaks a proof, the program still builds and the checks come back. Change each `192` to `300` in a copy and build that.

```sh
mkdir -p build/longer
cp -R examples build/longer
sed 's/192/300/g' examples/contracts/differences.slop > build/longer/examples/contracts/differences.slop
./slop build --partial build/longer/examples/compare_files.slop --root build/longer -o build/longer/compare_files
```

This time the build reports `0 of 9 overflow checks removed` and points to the first failed proof with `operation can leave the u8 range`, because a block could now hold more than 255 differences. The program still counts `8` for the two example files, but given two files with 300 different bytes in a row, it stops with `addition overflow`. Counting with `n+|1` (which caps at 255) doesn't help either: the contract says that when no bytes match, the library must count all of them, and also specifies when the count is zero or just the difference in length. Since it leaves the counts in between open, a [test](../lab/test_module_proofs.py) checks them against a sum in Python.

Some functions only work for certain inputs. [This version of the library](../benchmarks/equal_lengths.slop) needs two inputs of the same length, and its `requires` clause says so.

```slop
pub fn differences(in a b:[u8])->usize !{}
  requires a.len==b.len
```

The function that calls it has no proof, so nothing shows that the lengths match. The program tests this at the start of each call. If they match, the function runs without overflow checks and [about as fast as the first version](../benchmarks/README.md#dropping-checks-in-part-of-a-program). If they don't, it runs with every check and does what it would do without a proof. The report says `differences runs 4 overflow checks only if a call breaks a requires clause`. To see it, put this version into the copy from above and build again.

```sh
cp benchmarks/equal_lengths.slop build/longer/examples/contracts/differences.slop
./slop build --partial build/longer/examples/compare_files.slop --root build/longer -o build/longer/compare_files
```

Because the two example files have different lengths, this build stops with `slice out of range`, just as it would without a proof.

Runtime precondition guards have to stay quick. They can compare numbers, `Bool` values, lengths, and fields, and use `+`, `-`, and `*` (plus `/` and `%` if no number can be negative and the divisor can't be zero). Slop won't test a clause that calls a function or scans every item with `all`, nor will it guard a function without a loop. In those cases, only proved calls skip the checks; for any other call, the checks stay in place and the report names a caller (for example, `step keeps 1 overflow check because main calls it without a proof of its requires clause`). Note that with only a few items, the test itself can cost slightly more than it saves.

If a private record has a `where` rule, every function that builds one needs a proof, and if that function has a `requires` clause, all of its callers need a proof too. Otherwise, no proof can rely on the rule and the report names the function that could break it.

With `--partial`, Slop can prove individual functions and closed recursive groups that use `state`, `alloc`, or both—including functions with `mut` parameters, owned vectors, writable slices (`mut xs:[T]`), and arena handles (`Words`, `Buffer`, `WordMap`, while keeping every handle helper's runtime check in place). It still skips functions that use other effects (such as I/O) or that store or call functions as values, and it always keeps recursion stack guards. If an unproved function has a contract or a `prove` statement, the report shows what went wrong. `./slop check --partial` prints the same report without building anything. Add `--json` for a row with a reason for every function, or `--keep-checks` to leave every check in for comparison. If Slop can verify your whole program, leave out `--partial`—full verification also covers effects and stored functions.

To make a build stop when a proof breaks, [list the libraries with their saved proofs](#check-selected-libraries-in-a-larger-program) instead. For this example on a 64-bit computer, use `--no-verify --module-proofs examples/compare_files.modules.json` in place of `--partial`. That gives the same program without Z3, because the build only replays the saved proofs.

If a proof is wrong, a function can return a wrong number, but it still can't read outside a slice. A proof also assumes that the input doesn't change while the program uses it. This program uses `read`, which makes a copy. With [`mapped`](../std/io.slop), another program could still change the file after you open it, and the count could be wrong. See [how a partly verified build works](../design/verification.md#in-a-partly-verified-program).

## When the solver gives up

If Slop runs out of steps, the claim may still be true. For example, Slop can’t prove the postcondition here.

```slop
pub fn add_sizes(a b block:u32)->u64 !{}
  requires 0<block && a%block==0 && b%block==0
  ensures out==a+b && out%block==0
= u64(a)+u64(b)
```

Each size is a whole number of blocks, so their sum must be one too. Slop just needs help with the last step. Give it a lemma saying a multiple of the block size leaves no remainder, then apply it to the total number of blocks.

```slop
fn whole(k block:u64)->Unit !{}
  requires 0<block
  ensures (k*block)%block==0
= ()

pub fn add_sizes(a b block:u32)->u64 !{}
  requires 0<block && a%block==0 && b%block==0
  ensures out==a+b && out%block==0
= {
  let k=u64(a/block)+u64(b/block)
  prove a+b==k*block
  prove whole(k,u64(block))
  u64(a)+u64(b)
}
```

The message points to the open claim and suggests what to try. In a loop, check whether an invariant tells Slop enough about earlier iterations. If a vector might grow too large, use `requires` to limit the input length when callers can meet that limit. If you suspect a mistake, [test the contract on generated inputs](simulation.md#test-a-contract-on-generated-inputs). Slop [tries several ways to prove a claim](../design/verification.md#when-the-solver-gives-up) before it gives up.

## Save and replay a proof

The [status filter](../examples/contracts/service.slop) comes with a [saved proof](../examples/contracts/service.proof). Try it from a fresh checkout with the usual bootstrap tools and Python 3.12 or later.

```sh
make check-certificate
```

This builds the compiler if needed, then runs the checker with Python’s third-party packages disabled. It creates native proofs for the [TypeScript reader](../examples/contracts/README.md#prove-the-typescript-reader-from-source) and for the filter with both imports, along with a WebAssembly proof for binary search. It checks all three new proofs, then replays every saved proof in the repository, including [byte offsets](../examples/contracts/README.md#convert-element-positions-to-byte-offsets) and [a fixed-width row read](../examples/contracts/README.md#read-a-fixed-width-row). You do not need Zig or Z3 to run this command. For the filter, expect 11 witnesses, 7 refutations and `0 solver queries`.

To replay only the saved proofs, run `python3 tools/replay_proofs.py`. After you change a file, this shows which saved proofs no longer match it. A native proof needs a compiler with the same word size, so a 64-bit build skips the one saved proof for 32-bit computers and says so.

To make a new proof for your native target, [set up verification](#verify-a-program-before-you-run-it) and run both commands from the repository root.

```sh
./slop certify examples/contracts/service.slop -o build/service.proof
./slop certify examples/contracts/service.slop --recheck build/service.proof
```

The first command uses Z3 to check the source. Before it saves the evidence, Slop replays the whole proof with the independent checker. The second rebuilds the questions from the current source and checks the evidence using only the Slop compiler and Python’s standard library.

Source files and their proof can move together, but changing any file—even a comment in an import—invalidates the proof and requires a new one. Keep in mind that the proof covers the source; to verify the linked instructions too, [recheck the executable](libraries.md#check-a-native-executable) separately.

For a module without a `main` function, name a contracted function with `--library`. For a WebAssembly program, use `--target wasm32-wasi` on both commands. Neither example needs a linker.

```sh
./slop certify examples/contracts/validated.slop --library selected -o build/filter.proof
./slop certify examples/contracts/batches.slop --target wasm32-wasi -o build/boxes.proof
```

[The certificate checker](../design/verification.md#source-proof-certificates) handles linear integer arithmetic, [multiplication and division](../examples/contracts/README.md#prove-a-product-and-a-division), Booleans, reads from typed integer slices, [byte strings](../examples/contracts/README.md#build-a-byte-search-without-z3), [claims about every index in a range](../examples/contracts/README.md#find-the-first-maximum), [sequential output](../examples/contracts/README.md#prove-what-a-program-prints), [owned vectors](../examples/contracts/README.md#prove-what-an-append-preserves), [byte counts](../examples/contracts/README.md#prove-recursion-across-files) and [parallel folds](../examples/contracts/README.md#prove-a-parallel-byte-count). It can check loops, recursion, records and variants that use those operations. It stops if it cannot build or check the proof. Other verified programs can still use `./slop check`.

## Check the proof kernel itself

A small checker decides whether the evidence in a saved proof settles its questions. The [rules of that checker](../design/proof-kernel.md) have a [proof in Lean](../proofs/kernel/README.md). On Linux with an x86-64 processor, two commands check it. You need `curl`, `zstd` and a C compiler.

```sh
make fetch-lean
make check-kernel-proof
```

`make fetch-lean` downloads Lean 4.37.1, checks it against a pinned hash, and unpacks it into `build/lean` (using about 4 GB while running; `make clean` removes it along with the rest of `build`). `make check-kernel-proof` then builds the proof, lists its axioms (which must all be Lean's own), and replays every saved proof in the repository through the proved checker. That step takes about a minute, and the last line before the tests counts the total number of questions checked.

The Lean proof covers only the checker's rules—the native binary and the Slop or Python code that builds questions still need to be trusted. See [what the kernel leaves to others](../design/proof-kernel.md#what-it-leaves-to-others).

On a 64-bit computer, the one saved proof for 32-bit computers is skipped; to include it, install a 32-bit C library and run `make build/slopc32` first. On other systems, [install Lean](https://lean-lang.org/install/) yourself and run only `make check-kernel-proof` (it stops if the version doesn't match).

## Replay saved proofs with the native Slop kernel

To check a saved native proof or a certified WebAssembly library without Python or Z3, build the verifier with a C11 compiler and run the usual command.

```sh
make build/slop-verify
./slop check examples/contracts/increment.slop --proof examples/contracts/increment.proof
./slop verify build/bytes.wasm
```

For `slop check FILE --proof CERT`, this works for supported programs and libraries, including projects with locked packages. Once `build/slop-verify` runs, the launcher falls back to Python only if the verifier exits with status 2, prints nothing to stdout, and writes `unsupported_native_encode` followed by a newline to stderr. A changed source or an invalid proof stops the check immediately.

For `slop verify LIB.wasm` (with optional `--component DEP.wasm` pins), libraries built with `slop wasm --certified` carry optional untrusted `slop-wasm-code-1` code evidence inside their `slop.evidence` section. `build/slop-verify --verify-bundle` unpacks the carried sources and locked packages into a private temporary directory, replays the source proofs across the component graph, and checks every WebAssembly instruction with no search and without Python, Z3, or Zig. Once `build/slop-verify` runs, the launcher falls back to Python only if the verifier exits with status 2, prints nothing to stdout, and writes `unsupported_native_verify` followed by a newline to stderr. That happens, for example, on an older certified library built without code evidence, or when a changed Wasm body needs Python to print a counterexample. Any invalid source, package lock, component, bytecode, or proof fails closed immediately with no fallback.

Keep Python installed for these cases.
- `slop verify` options handled by the Python driver (`--expect`, `--json`, `--max-seconds`, and `--max-memory`)
- Legacy certified libraries built without `slop-wasm-code-1` code evidence
- Unsupported `slop check --proof` units (such as `std.fs` or `std.workers` effect contracts)
- Generating fresh proofs with Z3 or `--no-z3`, and separate checks of native executables, native libraries, and uncertified Wasm modules

Note on version compatibility. Older versions of Slop (`<= 0.5.1`) reject new certified libraries that carry the `code_certificate` field in `slop.evidence`.

To inspect the questions or check a certificate directly, export a fresh checked unit from the source.

```sh
build/slopc --project "$PWD" --focus main --json --file examples/contracts/increment.slop --proof-unit > build/unit.json
build/slop-verify --encode-unit build/unit.json
build/slop-verify --verify-unit build/unit.json examples/contracts/increment.proof
```

For a library, pass the function name to `--focus` and use `--proof-library`. For a Wasm proof, pass `--target wasm32-wasi` to both tools. This path trusts `slopc`, the C toolchain, and `build/slop-verify` (including its native WebAssembly executor and `cut`/`open`/`free` proof-composition rules for `--verify-bundle`). See [the trust boundary](../design/proof-kernel.md#what-it-leaves-to-others).

`make check-native-kernel` uses Python to find the saved proofs and run `tools/replay_proofs.py --strict-native-encode`, where every proof must pass native encoding and checking without fallback. On a 64-bit host, it checks 51 proofs. Build `build/slopc32` first to include `apps/ts/utf8-32.proof` and check all 52 proofs and 2,079 questions. For comparisons, `--native-encode` allows fallback, and `--native-kernel` uses Python to build every question.

To check only the certificate format or pass a trusted question list, use these commands.

```sh
build/slop-verify --parse-cert examples/contracts/increment.proof
build/slop-verify --cert PROOF.proof --questions QUESTIONS.json
```

## Check the contract suite without Z3

From the repository root, run the [contract suite](../examples/contracts/tests.tsv) with the native compiler and Python 3.12 or later.

```sh
make check-no-z3
```

Expect `51/51 passed`. The suite covers 43 programs, and some run on more than one input. For example, the [supervised counter](../examples/contracts/README.md#handle-a-missing-worker-reply) runs on both empty input and several lines of text.

Slop generates a fresh proof, checks it against the source, and builds the program from the checked tree. The test runner compares stdout, stderr, and the exit status against the expected results, with Python's third-party packages disabled. [Checking the linked instructions](../design/verification.md#linked-integer-checks) is a separate step available for some programs.

## Build without Z3 or a saved proof

You can prove and run the [increment example](../examples/contracts/increment.slop) with the native compiler, the usual C toolchain, and Python 3.12 or later. Run these commands from the repository root:

```sh
make ready
./slop check examples/contracts/increment.slop --no-z3
./slop run examples/contracts/increment.slop --no-z3
```

`check` should report two functions and four obligations; `run` repeats the proof, builds the program, and exits with status zero. Neither command needs a proof file.

With `--no-z3`, Slop [constructs a proof](../design/verification.md#local-proof-search) in memory, re-reads the source, and replays the proof before letting the build proceed. If the sources change, the proof is incomplete, or the program needs a rule the local checker lacks, the command stops. To keep a copy of the proof, use [`certify --no-z3`](#make-a-proof-without-z3).

On Linux with an x86-64 or 64-bit RISC-V processor, you can also require Slop to check the exit instructions and then recheck the executable without running it.

```sh
./slop build examples/contracts/increment.slop --no-z3 --require-code-proof -o build/direct
./slop check examples/contracts/increment.slop --no-z3 --recheck build/direct
```

The [test runner](../tools/testing.md), [native libraries](libraries.md#build-a-verified-native-library) and [WebAssembly builds](libraries.md#prove-the-linked-webassembly) also accept `--no-z3`. Each uses the same source proof rules. You cannot combine `--no-z3` with `--proof FILE`, `--cache-dir` or `--no-verify`.

## Read a counterexample without Z3

Try passing 255 to a function that adds one to a byte. Make the change in a copy so the example stays intact.

```sh
sed 's/add_one(41)/add_one(255)/' examples/contracts/increment.slop > build/bad-call.slop
./slop check build/bad-call.slop --no-z3
```

The check should fail. Slop points to the call in `main` and shows the precondition beside the argument that breaks it.

```text
requires n < 255
add_one(n=255)
```

For a machine-readable report, add `--json` and look for `"code": "precondition"` and `"arguments": {"n": 255}`. The report quotes the clause exactly as written, while the text above leaves out any comments inside it. Other counterexamples can describe a loop state the invariant allows but the program never reaches, or a result a helper’s contract allows but its body never returns. The [witness and replay fields](../design/verification.md#counterexamples-from-local-proofs) tell you which case you’re looking at.

## Make a proof without Z3

The [increment example](../examples/contracts/increment.slop) adds one to a byte. Its precondition rules out 255. Slop can find the proof, check it and save it with just the native compiler and Python 3.12 or later. Start in the repository root.

```sh
make ready
./slop certify examples/contracts/increment.slop --no-z3 -o build/fresh.proof
./slop certify examples/contracts/increment.slop --recheck build/fresh.proof
```

Expect four witnesses, four refutations, and `0 solver queries`. For example, zero is an allowed input, while an overflow would need an input of at least 255, contradicting the precondition. Slop checks each answer before using it and replays the entire proof before saving the file.

On Linux with an x86-64 or 64-bit RISC-V processor, you can use that new proof to check a real executable, still without Z3.

```sh
./slop build examples/contracts/increment.slop --proof build/fresh.proof --require-code-proof -o build/fresh
./slop check examples/contracts/increment.slop --proof build/fresh.proof --recheck build/fresh
./build/fresh
```

The executable exits with status zero. Slop checks the exit instructions separately from the source proof.

`--no-z3` only changes how Slop searches for a proof—verification stays on. You can use it with linear integer arithmetic, [multiplication and division](../examples/contracts/README.md#prove-a-product-and-a-division), Booleans, [read-only integer slices](../examples/contracts/README.md#replay-a-proof-about-a-slice), [bounded ranges](../examples/contracts/README.md#find-the-first-maximum), [byte strings](../examples/contracts/README.md#build-a-byte-search-without-z3), [owned vectors](../examples/contracts/README.md#prove-what-an-append-preserves), [byte counts](../examples/contracts/README.md#prove-recursion-across-files), and [parallel folds](../examples/contracts/README.md#prove-a-parallel-byte-count). Because [local search](../design/verification.md#local-proof-search) has a work limit, the command fails (leaving any previous proof in place) if it cannot finish. Ordinary `certify` uses Z3 and can find proofs that local search misses.

## See what a contract leaves open

A proof shows that code keeps its contract, not that the contract asks for enough. Suppose we forgot the second `all` in [the search above](../examples/contracts/README.md#find-the-first-maximum). These commands remove it and ask whether any input has more than one allowed result:

```sh
sed 's/&& all(0,out.*/)/' examples/contracts/max_index.slop >build/any-max.slop
./slop check build/any-max.slop --library max_index --outcomes
```

```text
verified source · 1 function · 16 obligations · 1 loop
max_index allows more than one result for the same input
  max_index(xs=[2, 2])
  → out=1
  → out=0 (what your code does)
```

The code still returns the first maximum, so its proof passes—but the contract no longer says which maximum to return, so a rewrite that picked the last one would pass too. Run the same check on the original file and Slop proves that every input has a single allowed result.

Some contracts leave a choice on purpose (for example, a retry policy might promise only the longest delay). `--outcomes` reports that leeway without failing the check, and tells you if the search ends without an answer. Keep in mind that one result per input means the contract is precise, not that it asks for the right thing.

You can even ask before writing the code: give the function a placeholder body such as `0` and add `--outcomes` to `focus --prove`. [Focus still answers](../tools/focus.md#see-what-a-contract-leaves-open) when the body fails its proof, and it also tells you if no result could meet the contract for the failing input.

## Check a program against your own promises

Suppose `app/main.slop` imports `app/bank.slop`. To check the program against your own expectations, keep your contracts outside the author's checkout in a folder only you can change, mirroring the module paths underneath it. To check what the bank pays, write `promises/bank.slop` like this:

```slop
pub fn payout(n:u32)->u32 !{}
  ensures out<=500
  ensures n<=500 ==> out==n
= 0
```

The `0` is a placeholder. Slop checks that the author's code meets its own contracts, then proves those contracts imply yours. If the author's contract allows a payout of 1,000, Slop can show a request for which that payout is legal, even if today's code never pays that much.

You can also keep laws about several calls in `promises/laws.slop`. Here, applying the limit again must leave the first payout unchanged.

```slop
use bank.{payout}

pub fn twice(n:u32)->Bool !{}
  ensures out
= {
  let paid=payout(n)
  payout(paid)==paid
}
```

```sh
./slop check --expect promises app/main.slop
```

Slop proves the body of each law from **your** contracts. Each law must be a pure Boolean function with `ensures out` that calls the public functions you specified directly. Keep every module your contracts and laws import inside your folder, including any standard library modules. Slop refuses symbolic links, hard links, empty lists, and contracts that allow every result. Use concrete functions and keep the default Z3 check; to check a library, add `--library NAME`.

Include only the public functions and `main` that you care about, giving each a contract and a body that type-checks. If the program stops importing a module you named, Slop checks that module separately and tells you—checking a module alone can't prove that the program uses it. If the final output matters to you, give `main` its own promise about it.

## Keep the promises of an older version

A proof checks code against its current contract, so an edit that also relaxes the contract can still pass. Comparing against an older version catches that. This command compares the weakened search from the previous section with the original:

```sh
./slop check build/any-max.slop --library max_index --baseline examples/contracts/max_index.slop
```

It should fail with this message, except that yours shows the full path of the file:

```text
examples/contracts/max_index.slop:4:3 max_index now allows a result the baseline ruled out
ensures (out<xs.len && all(0,xs.len,|i| xs[i]<=xs[out])
           && all(0,out,|i| xs[i]<xs[out]))
max_index(xs=[0, 0])
  → out=1
Your code gives out=0 here. The baseline allows that, but the new contract does not promise it.
```

Swap the two files and the check passes: a newer version may promise more or accept more inputs, but it can't ask callers for more, remove a function, change a signature, or gain an effect. If the old contract left a choice on purpose, the new one can keep that choice, but it can't widen it.

Slop reads the contracts and types from the older version; the old code still has to compile, though Slop never proves it. You can extract an old file with a command such as `git show v1.2:search.slop >build/old.slop`. If the old file imports others, check out the whole old version and pass its folder with `--baseline-root`. The [design notes](../design/verification.md#comparing-two-versions) list everything the comparison covers.

## Build with a saved proof

On Linux with an x86-64 or 64-bit RISC-V processor, you can build [the increment example](../examples/contracts/increment.slop) using [its native 64-bit certificate](../examples/contracts/increment.proof). You need the usual bootstrap tools and Python 3.12 or later. You can run these commands without installing Z3.

```sh
make ready
./slop build examples/contracts/increment.slop --proof examples/contracts/increment.proof --require-code-proof -o build/increment
./slop check examples/contracts/increment.slop --proof examples/contracts/increment.proof --recheck build/increment
./slop run examples/contracts/increment.slop --proof examples/contracts/increment.proof
```

The `build` command replays eight source questions before compiling and verifies that the executable exits with status zero. `check` verifies the saved executable without running it, and `run` builds and runs a fresh copy (printing nothing on success).

For your own program, [save a native proof](#save-and-replay-a-proof) and pass it to `check`, `build`, or `run` with `--proof FILE`. The target, word width, and source files must all match—for example, the [WebAssembly sample](../examples/contracts/service.proof) belongs to a different target. A missing or invalid proof stops the command, and you cannot combine `--proof` with `--no-verify` or `--cache-dir`.

The same [native code checks](libraries.md#check-a-native-executable) apply. Use `--require-code-proof` if the build needs to check the linked instructions. A program with a loop can replay its source proof and use the usual C runtime.

## Check selected libraries in a larger program

If a program uses features the verifier cannot handle yet, you can still check the libraries it imports. This is an explicit opt-out for the rest of the program. Ordinary builds still require proof for the whole program.

Try it on a 64-bit host with the [status filter](../examples/contracts/validated.slop). This small example also supports [full verification](#verify-a-program-before-you-run-it), so you can see what changes when you narrow the check.

```sh
./slop check examples/contracts/service.slop --no-verify --module-proofs examples/contracts/service.modules.json
./slop build examples/contracts/service.slop --no-verify --module-proofs examples/contracts/service.modules.json -o build/partial-service
./build/partial-service
```

The [list](../examples/contracts/service.modules.json) names the library, a public function and its saved proof. Paths are relative to the directory containing the list.

```json
[
  {"source": "validated.slop", "entry": "selected", "proof": "validated.proof"}
]
```

Slop replays six obligations across four functions in `validated.slop` and `status.slop` without Z3, then [compares their generated C](../design/verification.md#check-selected-libraries) with the code inside the service. The report lists `service.slop` under **Verification disabled for**, and the executable exits with status zero. This partial check says nothing about the caller's exit status. Unlike `--partial`, the build stops if a saved proof no longer matches (use [`--partial`](#speed-up-one-part-of-a-program) if you want Slop to search for proofs itself and build either way). If the proved files do arithmetic, the build also [drops their overflow checks](#speed-up-one-part-of-a-program).

Use `--json` with `check` or `build` for a report with `"verification":"partial"`. Each file in `modules` has its own verdict. You can pass the same options to `run`, which keeps the program's output separate from diagnostics.

To save a proof for your own library, run `./slop certify FILE --library NAME -o PROOF` with Z3 installed or [try `--no-z3`](#make-a-proof-without-z3). Choose a pure library with no callbacks, recursion or `main`. Every public function in the library and its dependencies must accept every well-typed input. Private helpers can still use `requires`.

For a larger example, [check the reader and position calculations in the TypeScript front end](../apps/ts/README.md#what-the-build-checks). Its build requires both proofs every time.

## Where to go next

- Browse the [worked contract examples](../examples/contracts/README.md) for arithmetic, bit flags, cursors, lemmas, loops, recursion, vectors, output, and parallel counts.
- Build [verified native shared libraries and WebAssembly modules](libraries.md).
- Read [design/verification.md](../design/verification.md) for the exact proof rules, trust boundaries, and runtime models.
- Read [design/proof-kernel.md](../design/proof-kernel.md) and [proofs/kernel/README.md](../proofs/kernel/README.md) for the certificate checker and its Lean proof.
