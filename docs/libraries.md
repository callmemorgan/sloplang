# Verified native and WebAssembly libraries

Build standalone executables, native shared libraries, and WebAssembly modules whose compiled instructions are checked against their contracts and source for every allowed input. Add `--certified` to embed the sources and proof inside a WebAssembly library so anyone can verify it offline.

[Language guide](../GUIDE.md) · [Verification guide](verification.md) · [Worked examples](../examples/contracts/README.md) · [Internals](../design/verification.md#native-library-proofs)

[Native executables](#check-a-native-executable) · [Native libraries](#build-a-verified-native-library) · [WebAssembly modules](#prove-the-linked-webassembly) · [Caller slices & buffers](#search-your-bytes-with-a-verified-library) · [Certified libraries](#ship-a-library-with-its-proof)

## Check a native executable

On Linux with an x86-64 or 64-bit RISC-V processor, or on an Apple Silicon Mac, try checking the final machine instructions of [service.slop](../examples/contracts/service.slop).

```sh
./slop build examples/contracts/service.slop --require-code-proof -o build/service
./slop check examples/contracts/service.slop --recheck build/service
```

Both commands should report a verified exit status of zero. The second command verifies the current source again and checks the saved executable without running it. Add `--json` and look for `executable_proof` to see what the checker established.

On Apple Silicon Macs, Slop checks the linked ARM64 instructions of closed commands and supported native libraries. The checker follows the Mach-O entry point or exported functions and rejects unsupported instructions or layouts. It assumes the system loader and `libSystem` behave normally, and it does not verify the macOS code signature.

Slop automatically checks the executable for [eligible commands](../design/verification.md#native-command-proofs)—programs that may update local variables, take no input, have no external effects, and finish with a single proved exit status, using only the small set of linked instructions the checker understands. Pass `--require-code-proof` to `build` or `run` to reject a program that would get only a source proof.

If you need the C runtime (for example, to run a sanitizer), pass `--hosted` to `build` or `run`. Slop still verifies the source; only `--no-verify` skips that proof.

## Check the exit status when a contract allows a choice

The contract `ensures out<3` allows 0, 1, or 2, yet for a [closed command](../design/verification.md#native-command-proofs) Slop can still prove the exact status your program returns by deriving that value from the Slop body before inspecting the executable.

Build a command that returns 1. Then change its answer to 2 and recheck the old executable.

```sh
mkdir -p build
printf '%s\n' 'fn main()->usize ensures out<3 = 1' > build/choice.slop
./slop build build/choice.slop --no-z3 -o build/choice
printf '%s\n' 'fn main()->usize ensures out<3 = 2' > build/choice-new.slop
./slop check build/choice-new.slop --no-z3
./slop check build/choice-new.slop --no-z3 --recheck build/choice
```

The new source passes, while the last command fails because the old executable still exits with 1. With Zig installed, try the same two files on WebAssembly:

```sh
./slop wasm build/choice.slop --no-z3 -o build/choice.wasm
./slop wasm build/choice-new.slop --no-z3 --recheck build/choice.wasm
```

Add `--json` to either build and look for `"exit_check": "body"` under `executable_proof`. Because exit status covers only the low byte of the return value, returning 257 and returning 1 produce the same status; use a [library export](#build-a-verified-native-library) to check the full integer.

## Build a verified native library

You can use a Slop function from C or Python without writing a `main`. Build the [status filter](../examples/contracts/validated.slop) and check the saved library. On Apple Silicon Macs, keep the library's original filename when rechecking it. The checker compares the filename against the dylib's install name.

```sh
./slop lib examples/contracts/validated.slop --export selected -o build/filter.dylib
./slop lib examples/contracts/validated.slop --export selected --recheck build/filter.dylib
```

On Linux with an x86-64, ARM64 or 64-bit RISC-V processor, use these commands.

```sh
./slop lib examples/contracts/validated.slop --export selected -o build/filter.so
./slop lib examples/contracts/validated.slop --export selected --recheck build/filter.so
```

On either platform, both commands prove the Slop source and verify that the linked function meets its contract and returns the same value as the source for every `u32` input. The second command reads the file without loading it or calling a C compiler. To use the library you just built, call `slop_export_selected` with the [documented C types](../design/verification.md#native-library-proofs).

```python
from ctypes import CDLL, c_uint32
import sys

path = "./build/filter.dylib" if sys.platform == "darwin" else "./build/filter.so"
selected = CDLL(path).slop_export_selected
selected.argtypes = [c_uint32]
selected.restype = c_uint32
print([selected(n) for n in (499, 500, 599, 600)])
```

This prints `[0, 1, 1, 0]`. Repeat `--export NAME` to include additional public functions from the same file, and pass the same names when rechecking the library. `slop lib` requires both the source and binary proofs, and stops if the checker encounters an instruction it cannot handle.

On all of these platforms, Slop also verifies borrowed byte slices and loops. You can build the [byte search library](../examples/contracts/byte_search.slop) with a C11 header like this (on macOS, replace `bytes.so` with `bytes.dylib` throughout).

```sh
./slop lib examples/contracts/byte_search.slop --export peek --export locate --export lower_bound --export row_start --export first_line --no-z3 --header build/bytes.h -o build/bytes.so
./slop lib examples/contracts/byte_search.slop --export peek --export locate --export lower_bound --export row_start --export first_line --no-z3 --recheck build/bytes.so
```

Use `--header FILE` together with `-o`. Slop writes the header only after both proofs pass, declaring each exported function and recording the library's SHA-256 digest. Rechecking needs only the source and the library. On Linux, you can set `CC=aarch64-linux-gnu-gcc` to build for ARM64 or `CC=riscv64-linux-gnu-gcc` to build for RISC-V, and recheck the result on x86-64.

For RISC-V, `slop lib` asks the compiler for RV64GC, which nearly every 64-bit RISC-V Linux system can run. The checker reads its integer instructions and refuses extensions such as vectors. If you need another processor, name it in `CC`. For example, `CC="gcc -march=rv64g"` leaves out the 16-bit instructions.

Next, try copying the first line from C. Run this example on the machine you built the library for.

```sh
cat >build/caller.c <<'EOF'
#include "bytes.h"
#include <stdio.h>
int main(void) {
    slop_bytes src = {(const uint8_t *)"hello\nworld", 11};
    uint8_t buffer[16] = {0};
    slop_mut_bytes dst = {buffer, sizeof buffer};
    uint64_t n = slop_export_first_line((uintptr_t)src.data, src.len,
                                        (uintptr_t)dst.data, dst.len);
    if (n > dst.len) return 1;
    return fwrite(buffer, 1, n, stdout) != n;
}
EOF
cc -std=c11 build/caller.c build/bytes.so -o build/caller
./build/caller
```

This prints `hello`. The header's `slop_bytes` and `slop_mut_bytes` structs help keep a pointer and length together. Pass each slice as two `uint64_t` arguments, its untagged address and its length in bytes. A slice export accepts up to eight argument words. The caller must supply live storage with the required permissions and no hidden aliases. Before touching any slice, the wrapper traps if an address plus length overflows or if a writable slice overlaps another slice. Read-only slices may overlap.

The checker follows supported direct helper calls and proves that every slice access stays within the borrowed slices, that writes only touch writable slices, and that loops make progress. For `lower_bound`, the caller must supply sorted bytes to rely on the result. Even on unsorted input, the code still terminates and respects the slice bounds.

## Catch a stale binary even when the contract still holds

The [retry policy](../examples/contracts/retries.slop) allows at most two retries and guarantees two for status 503. While the code chooses two retries for every status from 500 through 599, the contract leaves status 500 open.

On 64-bit Linux, build a library with the [saved proof](../examples/contracts/retries-native.proof). Then make a copy of the source that starts retrying at 501.

```sh
./slop lib examples/contracts/retries.slop --export retries --proof examples/contracts/retries-native.proof -o build/retries.so
sed 's/>=500/>=501/' examples/contracts/retries.slop > build/retries-501.slop
./slop check build/retries-501.slop --no-z3
./slop lib build/retries-501.slop --export retries --no-z3 --recheck build/retries.so
```

The edited source passes, but rechecking the old library fails:

```text
retries returns a different value from the checked Slop source
retries(code=500)
  → out=2, source=0
```

Here `out` is the value the linked instructions would return (the checker inspects the file without executing it). Two different instruction sequences can still pass as long as they return the [same result for every input](../design/verification.md#exact-export-results).

With Zig installed, try the same change on WebAssembly. Use the edited copy from above and the [WebAssembly proof](../examples/contracts/retries-wasm.proof) for the original file.

```sh
./slop wasm examples/contracts/retries.slop --export retries --proof examples/contracts/retries-wasm.proof -o build/retries.wasm
./slop wasm build/retries-501.slop --export retries --no-z3 --recheck build/retries.wasm
```

## Prove the linked WebAssembly

The [service](../examples/contracts/service.slop) calls [`selected`](../examples/contracts/validated.slop) at four boundaries. Its contract says that only codes from 500 through 599 count as server errors. You can ask Slop to check that promise on the linked instructions for every `u32` input.

```sh
./slop wasm examples/contracts/service.slop --export selected -o build/service.wasm
./slop wasm examples/contracts/service.slop --export selected --recheck build/service.wasm
```

Only the first command needs Zig. The second reads the module, re-proves the source, and checks the instructions against those contracts—no Zig or previous report required. Both commands should report a verified exit status of zero and a proof covering all inputs to `selected`.

Slop checks the linked code by default for [eligible commands](../design/verification.md#webassembly-code-proofs). Pass `--require-code-proof` to stop the build if only a source proof is available. Each `--export NAME` exposes a public function and requires a code proof (repeat the same names when rechecking). Use `--json` to see the exact scope in `executable_proof`; a failed check leaves your existing module untouched.

## Build a verified WebAssembly library

You can call a Slop function without writing a `main` or setting up a WASI host. This example exports [`fits_range`](../std/bounds.slop), which checks whether a range fits without overflowing. Building requires [Zig](development.md#development-setup), while rechecking the finished module needs only the Slop compiler and Python.

```sh
./slop wasm std/bounds.slop --library fits_range --no-z3 -o build/bounds.wasm
./slop wasm std/bounds.slop --library fits_range --no-z3 --recheck build/bounds.wasm
```

Both commands prove the source and check the [linked instructions](../design/verification.md#webassembly-code-proofs) for every input. Try it in Node with an exact fit and a range one word too large.

```sh
node - <<'JS'
const fs = require("node:fs")
const mod = new WebAssembly.Module(fs.readFileSync("build/bounds.wasm"))
const {fits_range} = new WebAssembly.Instance(mod, {}).exports
console.log(fits_range(192,64,256), fits_range(192,65,256))
JS
```

This prints `1 0`. Each `usize` is 32 bits on this target. The library imports nothing and exports only the requested functions and memory—and since these functions take only numbers, they cannot access that memory.

Use `--library NAME` for the first export and `--export NAME` for any additional public functions in the entry file, repeating the same first name and full list when rechecking. For example, here is how to export [both parts of a signed week calculation](../examples/contracts/weeks.slop):

```sh
./slop wasm examples/contracts/weeks.slop --library weeks --export extra_days --no-z3 -o build/weeks.wasm
```

### Try a library before its proof works

You can call a library from its host before you finish the contracts and loop invariants.

```sh
./slop wasm --no-verify std/bounds.slop --library fits_range -o build/draft.wasm
```

This prints `verification disabled (--no-verify)`. Slop still checks types, ownership, and effects. The module exposes the same exports as a verified one and keeps its runtime checks, so an index outside a slice or a sum that doesn't fit still traps—but nothing holds the functions to their contracts. `--no-verify` can't be combined with `--certified`, `--recheck`, or `--require-code-proof`, and `./slop verify` refuses the file.

There is one layout difference from a verified library: an unproved module may use the first 64 KiB of its memory as a stack, so grow the memory and place your bytes after that region. Slop rejects proved code that does this.

### Save the source proof

To save a source proof, pass the same target and `--library` name. The second command replays that proof and checks the module again without Z3 or Zig.

```sh
./slop certify std/bounds.slop --target wasm32-wasi --library fits_range --no-z3 -o build/bounds.proof
./slop wasm std/bounds.slop --library fits_range --proof build/bounds.proof --recheck build/bounds.wasm
```

## Search your bytes with a verified library

A library can also read bytes that belong to its caller. This [search](../examples/contracts/newline.slop) returns the position of the first matching byte, or the length if there is none.

```slop
pub fn locate(in src:[u8],needle:u8)->usize !{}
  ensures (out<=src.len && (out==src.len || src[out]==needle)
           && all(0,out,|j| src[j]!=needle))
```

Build it, then check the finished module again without Zig.

```sh
./slop wasm examples/contracts/newline.slop --library locate --no-z3 -o build/search.wasm
./slop wasm examples/contracts/newline.slop --library locate --no-z3 --recheck build/search.wasm
```

WebAssembly passes a slice as two numbers: the address of its first byte and its length. Copy your bytes into the exported memory and pass both.

```sh
node - <<'JS'
const fs = require("node:fs")
const mod = new WebAssembly.Module(fs.readFileSync("build/search.wasm"))
const {memory,locate} = new WebAssembly.Instance(mod, {}).exports
const text = new TextEncoder().encode("id,name\n42,Ada\n")
new Uint8Array(memory.buffer).set(text)
console.log(locate(0,text.length,10), locate(0,text.length,33))
JS
```

This prints `7 15`. The first line ends at position 7. The text has no exclamation mark, so the second call returns its length.

Slop proves these facts about the finished module for any memory contents, any address and any length:

- It returns the position that the contract describes.
- It reads only the bytes in your slice. A read counts even if the code ignores the result.
- It never writes to memory, so you can put your bytes anywhere.
- It finishes, however long the slice is. The proof doesn't say how soon.
- If the slice reaches past the end of memory, the call stops with a trap before reading anything.

Slices can be `[u8]` or `Bytes`. A function can take several slices, read-only slices may overlap, and a library can also [write into a slice](#write-into-your-callers-buffer). Each function's contract must pin down a single result for every input; [`--outcomes`](verification.md#see-what-a-contract-leaves-open) can help spot any choice you left open, though it assumes 64-bit sizes and searches differently, so the library build has the final say. Contracts can't use `count_byte` or recursive definitions, even through a helper.

You can compare slices with `==` and use [built-in searches and tests](../design/verification.md#built-in-searches-in-linked-code) such as `contains`, `starts_with`, `find_byte`, and `is_ascii` (for example, the body of `locate` can simply be `find_byte(src,0,needle)`). Behind the scenes, the library uses plain loops that Slop can verify in the finished module.

Slop can also [follow nested loops](../design/verification.md#loops-in-linked-code)—such as searching for a word—even when the inner loop lives in a helper, though those proofs can take longer, especially with `--no-z3`. Keep in mind that while the compiler can turn short literals into instructions, a long literal may require a data section, which a checked library can't have.

## Rely on a promise from the caller

A binary search needs sorted bytes. Checking the order first would take longer than the search, so [`lower_bound`](../examples/contracts/lower_bound.slop) asks for it in a `requires` clause. In Slop, every caller has to prove that it keeps that promise. Nothing can hold a program in another language to it.

```sh
./slop wasm examples/contracts/lower_bound.slop --library lower_bound --no-z3 -o build/lower.wasm
node - <<'JS'
const fs = require("node:fs")
const mod = new WebAssembly.Module(fs.readFileSync("build/lower.wasm"))
const {memory,lower_bound} = new WebAssembly.Instance(mod, {}).exports
const find = text => {
  const bytes = new TextEncoder().encode(text)
  new Uint8Array(memory.buffer).set(bytes)
  return lower_bound(0,bytes.length,98)
}
console.log(find("aabbc"), find("caa"))
JS
```

This prints `2 3`. Both calls look for the first byte that is at least `b`, and because `caa` is out of order, the second answer is wrong.

Slop proves the return value only for callers that keep the promise. A caller that breaks it can get a wrong result or a trap, but nothing worse: the call still finishes and only reads from its own slice. The checks Slop leaves in the compiled code usually guarantee both; if the finished code would still need the `requires` clause for either one, Slop refuses to build the library.

## Write into your caller's buffer

A library can fill a buffer that belongs to its caller. Mark the slice `mut` and say in the contract what every byte holds after the call. This [function](../examples/contracts/byte_search.slop) copies the first line of a text and returns the length of that line.

```slop
pub fn first_line(in src:[u8],mut dst:[u8])->usize !{state}
  ensures (out<=src.len && (out==src.len || src[out]==13 || src[out]==10)
           && all(0,out,|i| src[i]!=13 && src[i]!=10)
           && all(0,dst.len,|i| dst[i]==(if i<out then src[i] else old(dst[i]))))
```

In an `ensures` clause, `dst[i]` is the byte after the call and `old(dst[i])` is the byte before it. If the line is longer than the buffer, the buffer gets the start of the line. Compare the result with the size of your buffer to find out.

The body writes one byte at a time with `dst.set(i,c)`:

```slop
  for i in 0..src.len
    invariant all(0,i,|j| src[j]!=13 && src[j]!=10)
    invariant all(0,dst.len,|j| dst[j]==(if j<i then src[j] else old(dst[j]))) {
    let c=src[i]
    if c==13 || c==10 { return i }
    if i<dst.len { dst.set(i,c) }
  }
  src.len
```

The second invariant covers every byte of `dst`, including the ones the loop hasn't reached yet—most writing loops need an invariant like this. To update a byte in place, write `dst.set(i,dst[i]+1)` (the read finishes before the write). See the [language card](../design/card.md#writable-slices) for the rules on `set` and lending slices, and the [verification notes](../design/verification.md#writable-slices) for more on these proofs.

```sh
./slop wasm examples/contracts/byte_search.slop --library first_line --no-z3 -o build/line.wasm
node - <<'JS'
const fs = require("node:fs")
const mod = new WebAssembly.Module(fs.readFileSync("build/line.wasm"))
const {memory,first_line} = new WebAssembly.Instance(mod, {}).exports
const bytes = new Uint8Array(memory.buffer)
const text = new TextEncoder().encode("id,name\n42,Ada\n")
bytes.set(text)
const buffer = bytes.subarray(100,112).fill(46)
const length = first_line(0,text.length,100,buffer.length)
console.log(length, new TextDecoder().decode(buffer))
try { first_line(0,text.length,8,4) } catch (error) { console.log(error.message) }
JS
```

This prints `7 id,name.....`. The last call asks for a buffer in the middle of the text. It stops with a trap, and Node prints `unreachable`.

Slop proves these facts about the finished module for any memory contents, any addresses and any lengths:

- After the call, every byte of `dst` holds what the contract says.
- Every other byte of memory stays the same.
- If a slice reaches past the end of memory or `dst` shares a byte with another slice, the call stops with a trap before it reads or writes anything. Slices that only touch are fine.
- Nothing else in the module stops the call, and it finishes, so it never leaves a buffer half written. Your engine can still end a call early, for example at a time limit.

[More functions](../examples/contracts/buffers.slop) copy, fill, reverse or exchange buffers. `copy` has a `requires` clause. A caller that breaks it can get a trap or wrong bytes in `dst`, but nothing outside `dst` changes.

The library build needs a contract that leaves no byte open: specify what `dst[i]` holds for every `i`, as in the last line of the contract above. A clause about `dst[2*i]` can be proved in the source, but it doesn't settle every byte for the library build. If the build reports open bytes, [`--outcomes`](verification.md#see-what-a-contract-leaves-open) can show you two buffers that the contract allows. Only slices of bytes can be `mut` in a library (vectors and slices of larger numbers work inside a program).

Slop may reject some valid functions when their proofs grow too large, often because of bit operations on slice bytes. If `c>>4` and `c&15` fail, try `c/16` and `c%16`. A single loop that writes is also much easier to check than two, so combine them with an `if` inside one loop where you can (keep in mind that a built-in search such as `find_byte` can add a loop of its own).

Contracts can call helper functions, so they stay readable even when each byte depends on many others. [`life_step`](../examples/contracts/life_step.slop) computes one step of Conway's Game of Life on a grid of `w` by `h` cells whose edges wrap around. Its contract describes each cell in terms of its eight neighbours:

```sh
./slop wasm examples/contracts/life_step.slop --library life_step --certified -o build/life.wasm
./slop verify build/life.wasm
```

The build takes a minute or two because `--certified` checks the linked code without Z3. Leave the flag out while you are still working on a function.

## Ship a library with its proof

Rechecking a module normally needs its source files. Add `--certified` and the module carries its own sources, source proof, and optional untrusted `slop-wasm-code-1` code evidence inside its `slop.evidence` custom section, so anyone with Slop can check the file on its own. This [example library](../examples/contracts/byte_search.slop) reads a byte, finds a byte, reads the start of a row, searches sorted bytes, and copies a line. Only the first command needs [Zig](development.md#development-setup).

```sh
./slop wasm examples/contracts/byte_search.slop --library locate --export peek --export row_start --export lower_bound --export first_line --no-z3 --certified -o build/bytes.wasm
./slop verify build/bytes.wasm
```

`verify` works completely offline, with no Python, Z3, Zig, or original source files needed. For certified libraries that carry `slop-wasm-code-1` code evidence, `./slop verify` (including repeated `--component` pins) runs `slopc` and `build/slop-verify --verify-bundle` directly. It unpacks the carried sources and locked packages, replays every source proof across the component graph, and checks every linked WebAssembly instruction with no search and without ever running the module. The report quotes each contract along with the file's functions and types that it uses, skips built-in names such as `contains` and `Option` (which keep their usual meaning), and explains operators that work differently in contracts than in code, such as `/` rounding down. It also tells you how to call each function, how far memory can grow, and what you still have to trust (`slopc`, the native verifier, the proof kernel, and the WebAssembly model). WebAssembly engines simply ignore the embedded `slop.evidence` section and load the file like any other module.

If you pass `--expect`, `--json`, `--max-seconds`, or `--max-memory`, or if you verify an older certified library built without `slop-wasm-code-1` code evidence, `./slop verify` falls back to the Python verifier. Any tampered or invalid certified library with code evidence fails closed natively without falling back to Python.

This shows that the library keeps its own contracts. You may need different ones. Write down what you expect, with any body that compiles, such as `0`, and hold the library to it. This contract asks for the last match:

```sh
cat >build/wanted.slop <<'EOF'
pub fn locate(in text:[u8],byte:u8)->usize !{}
  ensures (out<=text.len && (out==text.len || text[out]==byte)
           && all(0,text.len,|i| i>out ==> text[i]!=byte))
= 0
EOF
./slop verify build/bytes.wasm --expect build/wanted.slop
```

The library returns the first match, so the check should fail and show an input where the two differ:

```text
build/wanted.slop:2:3 locate allows a result that your contract rules out
ensures (out<=text.len && (out==text.len || text[out]==byte) && all(0,text.len,|i| i>out ==> text[i]!=byte))
locate(text=[0, 0], byte=0)
  → out=0
This library gives out=0 here. Your contract rules that out too.
```

Change the last line of the contract to `&& all(0,out,|i| text[i]!=byte))` and the check passes. Only the contract counts—Slop never proves or runs the body. Your parameter names can differ, and you can write `text:Bytes` for `in text:[u8]`. Any slice the library writes to must be `mut` in your file too, and your contract must say something about its bytes. A contract that allows every result fails because it asks for nothing, and a helper also fails if its `ensures` clauses contradict each other or promise a value that doesn't fit its result type.

Checking takes work, and even a small file can demand a lot of it. Native `slop verify` replays proofs under bounded work limits without search. On the Python verifier path (including `--max-seconds`, `--max-memory`, `--expect`, `--json`, or older bundles without code evidence), `verify` enforces a supervisor limit and stops by default if Slop or its compiler uses more than 300 seconds of processor time, 1,024 MiB of memory, or one hour on the clock (12 times the processor-time limit). The library above takes about 9 seconds and 38 MiB on the Python path. To set explicit supervisor limits, pass them on the command line.

```sh
./slop verify build/bytes.wasm --max-seconds 900 --max-memory 4096
```

This also moves the limit on the clock to 12 times 900 seconds, which is three hours.

Scripts should look at the exit status:

| Status | Meaning |
| --- | --- |
| 0 | Slop accepted the file. Read the warnings and the contracts. |
| 1 | Slop refused the file, or your contracts for `--expect` contain a mistake. Read the message. |
| 2 | Slop could not check the file. It may be missing, an option may be wrong or the checker may have crashed. |
| 3 | Slop gave up at a limit. It neither accepted nor refused the file. |

If you interrupt a check, the status is 128 plus the number of the signal, such as 130 after Ctrl-C.

With `--json`, hitting a limit reports the code `verify_limit`. The `limit` field says whether `memory`, `seconds`, or `clock` ran out; `allowed` gives that limit in MiB or seconds (12 times `--max-seconds` for `clock`); and `flag` names the option that raises it, or `null` if a stricter limit comes from outside Slop (for example, from `ulimit`). If your own library needs more than half of any default limit, `--certified` prints a warning so you can tell its readers. Don't rely on the memory limit on macOS.

Because a certified library embeds the full source of every module it uses, including private functions and comments, make sure you want to share them. Nothing in the file says who built it. Older versions of Slop (`<= 0.5.1`) reject new certified libraries that carry `slop-wasm-code-1` code evidence because they forbid unknown fields in `slop.evidence`. Current Slop still checks older certified libraries by falling back to the Python verifier. A different version of Slop can also reject a good file if it asks different proof questions, so rebuild the file with the version your readers use. See [how the check works](../design/verification.md#libraries-with-their-own-evidence) for details.

A certified library can also import locked local packages (see [the package guide](packages.md)). The file carries each package's name, lock digest, and canonical module identities, along with every `.slop` file in each locked tree, so `./slop verify` can rebuild the locks and replay every proof offline even after the file moves.

### Reuse certified libraries

When building a caller with `--certified`, pass `--component LIBRARY.wasm` once for each direct dependency. You do not need the dependency's own source files on disk: Slop checks the prebuilt library offline first, then builds the caller against the exact sources and contracts carried inside it. If a local copy of those sources is present, it must match the certified copy byte for byte—any weaker local contract is rejected. A tampered library, or one without certified evidence, is rejected before the caller is built. Each caller can use only the certified exports of its direct dependencies. Multiple dependencies can share a library as long as its complete file has the same SHA-256 digest on every branch. Component names and export names must be unique across the graph, and cycles, callbacks, and dependencies with recursive or generic functions are not supported.

The finished module exposes only the caller's exports and memory. `./slop verify` checks every source proof and each library's instructions offline, without Python, Z3, or Zig when the library carries `slop-wasm-code-1` code evidence. Repeat `--component` when verifying to require exact copies of any direct or transitive dependencies. See the [chain and diamond examples](../examples/contracts/README.md#combine-a-chain-or-a-diamond).

## More linked-code examples

For worked examples that check products, signed divisions, 64-bit multiplication, retry delays, transfers, and day counts in linked native and WebAssembly binaries, see the [contract examples](../examples/contracts/README.md).
