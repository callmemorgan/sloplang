# Worked contract examples

These walkthroughs show how to prove specific patterns in Slop — arithmetic, bit flags, cursors, slices, lemmas, loops, recursion, stored functions, vectors, output, parallelism, and linked native or WebAssembly checks.

See the [verification guide](../../docs/verification.md) for the core workflow, `--no-z3`, `--partial`, and certificate commands, [docs/libraries.md](../../docs/libraries.md) for standalone native and WebAssembly libraries, and [examples/README.md](../README.md) for the full list of runnable examples.

[Arithmetic & offsets](#arithmetic-ranges-and-offsets) · [Flags, cursors & state](#bit-flags-cursors-state-and-helpers) · [Slices, lemmas & search](#slices-lemmas-and-binary-search) · [Stored functions](#stored-functions) · [Loops & recursion](#loops-recursion-and-recursive-contracts) · [Generics, vectors, output & parallelism](#generics-vectors-output-and-parallelism) · [Saved proofs & TypeScript reader](#saved-proofs-and-the-typescript-reader) · [Certified libraries](#combine-two-certified-libraries) · [Owned vectors](#update-a-field-in-an-owned-vector)

---

## Arithmetic, ranges, and offsets

### Check a range before adding

The [cursor example](advance.slop) advances only when the whole request fits, keeping the old position if there isn't enough room—even when the sum would overflow.

```slop
use std.bounds.{fits_range}

pub fn advance(at count limit:usize)->usize !{}
  ensures out==(if at+count<=limit then at+count else at)
= if fits_range(at,count,limit) then at+count else at
```

The contract uses mathematical integers, while at runtime the addition runs only after [`fits_range`](../../std/bounds.slop) confirms the sum is at most `limit`. Run it to test an exact fit, a request one word too large, and adding one to `usize_max()`:

```sh
./slop run examples/contracts/advance.slop --no-z3
```

On 64-bit Linux, you can also verify the [linked function](../../docs/libraries.md#build-a-verified-native-library) for every possible input:

```sh
./slop lib examples/contracts/advance.slop --export advance --no-z3 -o build/advance.so
```

### Convert element positions to byte offsets

Suppose each element is four bytes wide: elements from index 2 up to (but not including) index 5 occupy bytes 8 through 19. The [byte window](byte_window.slop) example returns the starting byte and the first byte past the end.

```slop
pub fn byte_window(first last count width:usize)->Window !{}
  requires first<=last<=count && count*width<=usize.max
  ensures out.start==first*width && out.end==last*width
  ensures out.start<=out.end && out.end<=count*width
= Window(first*width,last*width)
```

Slop deduces `first<=count` from the two comparisons, and because `width` is unsigned, multiplying both sides by it [preserves their order](../../design/verification.md#product-certificates). Both offsets fit in `usize` whenever the whole allocation does.

```sh
./slop run examples/contracts/byte_window.slop --no-z3
sed '/requires/s/last<=count/last/' examples/contracts/byte_window.slop >build/bad-window.slop
./slop check build/bad-window.slop --no-z3
```

The first command succeeds silently, while the last reports an overflow in `first*width` because the edit dropped the bound tying the requested range to the allocation.

What if a caller can pass any numbers? The same file defines `offset_or(first,last,count,width,fallback)`, which returns the starting byte offset for a valid range and `fallback` if the range is invalid or the allocation exceeds `usize`. The [fallible multiplication](#prove-a-product-and-a-division) `count *? width` catches overflow before `byte_window` is called.

Slop can check the linked instructions for `offset_or` across every input. Run the first command on 64-bit Linux, or the second with Zig installed:

```sh
./slop lib examples/contracts/byte_window.slop --no-z3 --export offset_or -o build/offset.so
./slop wasm examples/contracts/byte_window.slop --proof examples/contracts/byte_window-wasm.proof --export offset_or --require-code-proof -o build/offset.wasm
```

### Check every pair of indices

The [midpoint example](midpoint.slop) implements the same calculation twice. Because `midpoint` requires ordered indices—and a caller from another language might pass them in either order—the library exports `average`, which checks the order itself.

```slop
pub fn average(x y:u32)->u32 !{}
  ensures 2*out <= x+y < 2*out+2
= if x<=y then midpoint(x,y) else midpoint(y,x)
```

This promises the average rounded down. Because the contract uses mathematical integers, it holds even when `x+y` would overflow `u32`, and Slop also proves that both calls to `midpoint` meet its precondition.

After `make ready`, try the [native proof](midpoint-native.proof) on 64-bit Linux or the [WebAssembly proof](midpoint-wasm.proof) with Zig. Both require Python 3.12 or later, and neither needs Z3.

```sh
./slop lib examples/contracts/midpoint.slop --proof examples/contracts/midpoint-native.proof --export average -o build/average.so
./slop wasm examples/contracts/midpoint.slop --proof examples/contracts/midpoint-wasm.proof --export average -o build/average.wasm
```

Each build replays 18 source questions, then [checks the linked instructions](../../design/verification.md#checking-every-input-word) for all 2⁶⁴ pairs of `u32` values using symbolic inputs—covering the entire range without running the function once per pair. Replace `-o` with `--recheck` to verify an existing file.

### Count complete pairs

Suppose a reader consumes two bytes at a time: with five bytes left, it can read two complete pairs. To prove it stops in the right place, the [pair counter](pairs.slop) gives two guarantees:

```slop
pub fn complete_pairs(n:usize)->usize !{}
  ensures all(0,out,|i| 2*i+1<n)
  ensures 2*out+1>=n
= n/2
```

Pair `i` occupies positions `2*i` and `2*i+1`. The first clause says the second byte of every counted pair fits; the second says the next pair would reach past the end. Both clauses use mathematical integers, even at `usize.max`.

Try the [native proof](pairs-native.proof) on 64-bit Linux or the [WebAssembly proof](pairs-wasm.proof) with Zig. Both commands work without Z3 after `make ready`.

```sh
file=examples/contracts/pairs
./slop lib "$file.slop" --export complete_pairs --proof "$file-native.proof" -o build/pairs.so
./slop wasm "$file.slop" --export complete_pairs --proof "$file-wasm.proof" -o build/pairs.wasm
```

Slop replays eight source questions and then [checks the linked instructions](../../design/verification.md#ranges-in-linked-code) for every possible `n` (a 64-bit word natively, 32-bit in WebAssembly). Replace `-o` with `--recheck` to verify a file without running it. If the instructions rounded up instead, a single byte would expose the mistake.

### Prove a product and a division

[Area](area.slop) multiplies two `u32` dimensions and returns the exact answer as a `u64`. Both dimensions must be widened before multiplying.

```slop
pub fn area(w h:u32)->u64 !{}
  ensures out==w*h
= u64(w)*u64(h)
```

```sh
./slop check examples/contracts/area.slop --no-z3
./slop focus area --file examples/contracts/area.slop --prove --no-z3 --body 'u64(w*h)'
```

The second command fails: 65,536 squared is 4,294,967,296, one more than the largest `u32`, so widening after multiplying is too late.

You can also check the compiled `area` function without Z3. On 64-bit Linux, build a library with the [saved source proof](area-native.proof), then re-prove the source and verify the library's instructions:

```sh
./slop lib examples/contracts/area.slop --export area --proof examples/contracts/area-native.proof -o build/area.so
./slop lib examples/contracts/area.slop --export area --no-z3 --recheck build/area.so
```

With Zig installed, try the [WebAssembly proof](area-wasm.proof).

```sh
./slop wasm examples/contracts/area.slop --export area --proof examples/contracts/area-wasm.proof -o build/area.wasm
./slop wasm examples/contracts/area.slop --export area --no-z3 --recheck build/area.wasm
```

The [product proof](../../design/verification.md#product-certificates) covers every pair of `u32` inputs. You can recheck a finished file without a linker or permission to run it.

[Signed division](split.slop) handles two failure cases: a zero divisor returns `Err(ZeroDivisor)`, and dividing the smallest `i32` by `-1` returns `Err(TooLarge)`. Otherwise, the quotient and remainder must reconstruct the dividend—for `split(-17,5)`, that's `-3` and `-2`, since `-3*5 + (-2) == -17`.

```sh
./slop check examples/contracts/split.slop --no-z3
./slop certify examples/contracts/split.slop --target wasm32-wasi --recheck examples/contracts/split-wasm.proof
./slop focus split --file examples/contracts/split.slop --prove --no-z3 --replace 'if d==0' 'if d==1'
```

The first command proves the source, the second replays the [saved proof](split-wasm.proof), and the last tests an edit that lets zero reach the division—Slop reports `split(n=0, d=0)` and leaves the file untouched.

In contracts, use `trunc_div(n,d)` and `trunc_rem(n,d)` for [machine rounding](../../design/verification.md#signed-arithmetic), and `/` and `%` for mathematical division with a positive divisor.

### Check a division in the linked code

[The `divide_or` example](divide_or.slop) takes a numerator, a divisor, and a fallback, returning the fallback whenever the divisor is zero or the quotient would overflow. For instance, `divide_or(-17,5,7)` returns `-3`, while `divide_or(42,0,7)` returns `7`.

On 64-bit Linux, build a [native library](../../docs/libraries.md#build-a-verified-native-library) with the [saved source proof](divide_or-native.proof), then re-prove the source and check the same library without Z3:

```sh
./slop lib examples/contracts/divide_or.slop --export divide_or --proof examples/contracts/divide_or-native.proof -o build/divide.so
./slop lib examples/contracts/divide_or.slop --export divide_or --no-z3 --recheck build/divide.so
```

With Zig installed, you can do the same for [WebAssembly](../../docs/libraries.md#prove-the-linked-webassembly).

```sh
./slop wasm examples/contracts/divide_or.slop --export divide_or --proof examples/contracts/divide_or-wasm.proof -o build/divide.wasm
./slop wasm examples/contracts/divide_or.slop --export divide_or --no-z3 --recheck build/divide.wasm
```

On both targets, Slop [checks the linked instructions](../../design/verification.md#guarded-division-in-linked-code) for every combination of the three `i32` inputs, proving that both unsafe cases skip the division and every path returns the right result.

### Check multiplication at the 64-bit limit

The [scale example](scale.slop) checks whether `n*rate` fits in a `u64`. While the contract can write the mathematical product directly, the body has to answer without overflowing, so it guards against zero before dividing.

```slop
pub fn fits(n rate:u64)->Bool !{}
  ensures out==(n*rate<=u64.max)
= rate==0 || n<=18446744073709551615/rate
```

Ordinary multiplication in `exact` requires the caller to prove `fits(n,rate)`. For example, `4294967295 * 4294967297` fits with no room to spare, while nudging the first factor up by one and the second down by one yields `2^64`—one past the maximum.

| Call | Result for that overflowing product |
| --- | --- |
| `capped(4294967296,4294967296)` | Saturates at `18446744073709551615` |
| `scale_or(4294967296,4294967296,7)` | Returns the fallback `7` |
| `low(4294967296,4294967296)` | Wraps to `0` |

Try replacing saturation with wrapping; Slop checks the proposed change in memory and reports an input that breaks the contract:

```sh
./slop check examples/contracts/scale.slop --no-z3
./slop focus capped --file examples/contracts/scale.slop --prove --no-z3 --body 'n *% rate'
```

With Zig installed, build a WebAssembly module using the [saved proof](scale-wasm.proof), then generate fresh source proofs and recheck the same file:

```sh
./slop wasm examples/contracts/scale.slop --export capped --export scale_or --export low --export fits --proof examples/contracts/scale-wasm.proof -o build/scale.wasm
./slop wasm examples/contracts/scale.slop --export capped --export scale_or --export low --export fits --no-z3 --recheck build/scale.wasm
```

On 64-bit Linux, check the same four functions in a native library with the [saved proof](scale-native.proof).

```sh
./slop lib examples/contracts/scale.slop --export capped --export scale_or --export low --export fits --proof examples/contracts/scale-native.proof -o build/scale.so
./slop lib examples/contracts/scale.slop --export capped --export scale_or --export low --export fits --no-z3 --recheck build/scale.so
```

On both targets, Slop checks the [linked instructions](../../design/verification.md#unsigned-64-bit-multiplication) for every input, including every possible fallback value.

### Split a signed day count

Eight days before a deadline is one week and one day before it. In the [weeks example](weeks.slop), `weeks(-8)` and `extra_days(-8)` both return `-1`. The contract for `extra_days` uses the proved result of `weeks` to check that the two answers add up to the original offset.

```slop
ensures 7*weeks(days)+out==days
```

The [native proof](weeks-native.proof) and [WebAssembly proof](weeks-wasm.proof) let you check the example without Z3. After `make ready`, try the first command on 64-bit Linux or the second with Zig installed.

```sh
./slop lib examples/contracts/weeks.slop --proof examples/contracts/weeks-native.proof \
  --export weeks --export extra_days -o build/weeks.so
./slop wasm examples/contracts/weeks.slop --proof examples/contracts/weeks-wasm.proof \
  --export weeks --export extra_days -o build/weeks.wasm
```

Both checks cover all 65,536 signed 16-bit values. Because the argument arrives in a 32-bit word, the linked code also has to work for every value of the upper 16 bits.

With Z3 installed, try shortening the week in just one function.

```sh
./slop focus extra_days --file examples/contracts/weeks.slop --prove --body 'days%6'
```

The edit fails: for `-8`, `extra_days` now returns `-2` days, and adding `-1` week gives `-9`, breaking the contract.

---

## Bit flags, cursors, state, and helpers

### Prove a change to flags

Suppose you want to remove write access from a file without touching any other permission bit. [This example](flags.slop) proves that guarantee for every pair of 32-bit words.

```slop
pub fn clear(flags mask:u32)->u32 !{}
  ensures out==flags & ~mask
  ensures out & mask == 0
  ensures out | (flags & mask) == flags
= flags & ~mask
```

The second clause ensures none of the selected bits remain set; the third ensures restoring the selected bits from the original value recovers the whole word.

Try replacing the operation with XOR (this edits the body in memory and leaves the file untouched):

```sh
./slop focus clear --file examples/contracts/flags.slop --prove \
  --replace 'flags & ~mask' 'flags ^ mask'
```

Expect a `postcondition` failure: when `flags=0` and `mask=1`, XOR turns a bit on instead of clearing it.

The helper `has` tests a single flag with `flags & 1<<bit != 0`, using `bit<32` to keep the shift safe. Passing `32` triggers a `precondition` failure:

```sh
./slop focus main --file examples/contracts/flags.slop --prove \
  --replace 'has(changed,7)' 'has(changed,32)'
```

On Linux with an x86-64 or 64-bit RISC-V processor, you can check the [native proof](flags-native.proof) without Z3. Slop replays 28 source questions and checks the command's exit status in the linked instructions.

```sh
./slop build examples/contracts/flags.slop --proof examples/contracts/flags-native.proof \
  --require-code-proof -o build/flags
build/flags
```

Use the [WebAssembly proof](flags-wasm.proof) with `./slop wasm`. Here, the source proof covers every input to the helpers, while the instruction check covers the command's exit status. See the [bitwise proof rules](../../design/verification.md#bitwise-operations) for the types and shift counts allowed in contracts.

### Prove a cursor update

[This helper](cursor.slop) reserves a span and returns its starting position. The contract describes both the returned value and the position after the call.

```slop
pub fn reserve(mut at:usize,size:usize)->usize !{state}
  requires at<=usize.max-size
  ensures out==old(at) && at==old(at)+size
= {
  let start=at
  at=at+size
  start
}
```

Starting at 2, what does `at*100 + reserve(mut at,1)*10 + reserve(mut at,1)` produce? Slop reads 2, reserves position 2, then reserves position 3. The result is **223** and the cursor ends at **4**.

Try moving the first call ahead of the plain read (checked in memory by `focus`):

```sh
./slop focus digits --file examples/contracts/cursor.slop --prove \
  --body 'reserve(mut at,1)*100+at*10+reserve(mut at,1)'
```

Expect a `postcondition` failure: starting at 2, the cursor still ends at 4, but the middle digit becomes 3 and the expression returns 233.

You can also update a cursor inside a loop condition. [This reader](accept.slop) counts matching bytes at the start of a string, proving the result for an empty string, a full match, and a mismatch at any position. Try making it consume the first non-matching byte:

```sh
./slop run examples/contracts/accept.slop
./slop focus accept --file examples/contracts/accept.slop --prove \
  --replace 'if found' 'if at<src.len'
```

The second command fails because the cursor moves even when the function returns `false`. Read the [loop rules](../../design/verification.md#induction-and-termination) for how Slop checks progress when the test itself can write.

The cursor example also exports `label`, which uses a local cursor and returns zero for any starting position above 8. These commands replay 25 source questions without Z3 and check the linked instructions for every input to `label`. Use 64-bit Linux for the first and Zig for the second.

```sh
./slop lib examples/contracts/cursor.slop --export label \
  --proof examples/contracts/cursor-native.proof -o build/cursor.so
./slop wasm examples/contracts/cursor.slop --export label \
  --proof examples/contracts/cursor-wasm.proof -o build/cursor.wasm
```

### Prove both sides of a swap

[The swap example](swap.slop) promises where both values end up. `old(right)` means the value of `right` when the function started.

```slop
pub fn swap(mut left right:u32)->Unit !{state}
  ensures left==old(right)
  ensures right==old(left)
= {
  let saved=left
  left=right
  right=saved
}
```

Run `./slop check examples/contracts/swap.slop`. If you remove the second `ensures` in a copy and check again, Slop warns that the contract leaves `right` unconstrained. Restore both clauses and change `right=saved` to `right=left`—now the contract is complete, and Slop finds an input where the swap breaks it.

### Remember a value for a proof

In the [two-transfer example](balance.slop), each balance fits in a `u32`, but their sum can need 33 bits. A [`ghost` binding](../../design/verification.md#proof-snapshots) lets you name the exact total and remember how much was left after the first transfer.

```slop
pub fn pay_twice(mut src dst:u32,first second:u32)->Unit !{state}
  requires first+second <= src && dst+first+second <= u32.max
  ensures src == old(src)-first-second && dst == old(dst)+first+second
= {
  ghost total = src+dst
  transfer(mut src,mut dst,first)
  ghost remaining = src
  transfer(mut src,mut dst,second)
  prove remaining-src == second
  prove src+dst == total
}
```

`old(src)` always refers to the balance at function entry, while `remaining` captures the balance after the first transfer—even after the second transfer updates `src`. Both `ghost` bindings vanish during code generation.

```sh
./slop check examples/contracts/balance.slop
./slop focus pay_twice --file examples/contracts/balance.slop --prove \
  --replace 'src+dst == total' 'total <= u32.max'
```

The second command fails because balances of 2 and 4,294,967,294 sum to 4,294,967,296—one more than `u32.max`. The original program proves the sum stays constant across both balances. You can also [check the exit instructions](../../docs/libraries.md#check-a-native-executable) of this command or [check a transfer for every input](#check-a-transfer-in-linked-code).

### Reuse a verified helper

How many 4,096-byte pages does a file need? An empty file needs none. Otherwise, find the page containing its last byte and add one because pages start at zero.

The [page counter](pages.slop) uses two [helpers](offsets.slop) in its contract.

```slop
use offsets.{last_byte,page_of}

pub fn pages(length:usize)->usize !{}
  ensures out==(if length==0 then 0 else page_of(last_byte(length))+1)
= if length==0 then 0 else (length-1)/4096+1
```

`last_byte` requires a positive length, which the verifier checks on the branch that calls it. Because it also knows `last_byte(length)` equals `length-1` and `page_of(offset)` equals `offset/4096`, the contract can use both helpers without calling either at runtime. Subtracting one first avoids overflow near `usize.max`.

```sh
./slop focus pages --file examples/contracts/pages.slop
./slop check examples/contracts/pages.slop
./slop focus pages --file examples/contracts/pages.slop --prove \
  --replace 'length-1' 'length'
```

The first command [shows both helper contracts](../../tools/focus.md#see-the-helpers-in-a-proof), and the second verifies the program. The edited version fails: at 4,096 bytes, the last byte is at offset 4,095, so the edit would wrongly count two pages. See [which helpers a proof can use](../../design/verification.md#proof-calls).

### Check a retry delay through two helpers

The [retry delay](wait_seconds.slop) uses [a status parser](status.slop) that returns either a validated status record or the invalid number. For a 429 or a server error, a second helper accepts a suggested delay of 1 through 60 seconds and falls back to a one-second wait for zero or anything above 60. Every other status returns zero.

On 64-bit Linux, build the original policy with its [saved proof](wait_seconds-native.proof), then lower the helper's limit to 59 in both its contract and body while leaving the public contract unchanged:

```sh
./slop lib examples/contracts/wait_seconds.slop --export wait_seconds --proof examples/contracts/wait_seconds-native.proof -o build/wait.so
mkdir -p build/wait-59
cp examples/contracts/status.slop build/wait-59/
sed 's/<=60 then/<=59 then/' examples/contracts/wait_seconds.slop > build/wait-59/wait_seconds.slop
./slop check build/wait-59/wait_seconds.slop --no-z3
./slop lib build/wait-59/wait_seconds.slop --export wait_seconds --no-z3 --recheck build/wait.so
```

The edited source passes, but rechecking the original library fails at `seconds=60`: the old binary waits 60 seconds, while the new helper returns `None` and waits one second. The counterexample can show status 429 or any status from 500 through 599.

With Zig installed, you can [check the same policy](../../design/verification.md#exact-export-results) in WebAssembly. Use the edited copy from above.

```sh
./slop wasm examples/contracts/wait_seconds.slop --export wait_seconds --proof examples/contracts/wait_seconds-wasm.proof -o build/wait.wasm
./slop wasm build/wait-59/wait_seconds.slop --export wait_seconds --no-z3 --recheck build/wait.wasm
```

### Check a transfer in linked code

The [transfer example](after_transfer.slop) takes two balances, an amount, and a Boolean, returning the debit balance when the Boolean is false and the credit balance when it's true. Transferring 4 from 10 to 3 leaves 6 and 7; if the debit balance is too low or the credit would overflow, both stay unchanged.

The caller passes plain values, and `after_transfer` updates local copies by calling [`transfer`](accounts.slop) with two `mut` arguments. Slop verifies the helper's preconditions and both updates in the source, then checks the linked function's return value for every input and both balance choices.

Try the [native proof](after_transfer-native.proof) on 64-bit Linux or the [WebAssembly proof](after_transfer-wasm.proof) with Zig. Both work without Z3.

```sh
file=examples/contracts/after_transfer
./slop lib "$file.slop" --export after_transfer --proof "$file-native.proof" -o build/after.so
./slop wasm "$file.slop" --export after_transfer --proof "$file-wasm.proof" -o build/after.wasm
```

Each build replays 15 source questions and verifies the new binary (replace `-o` with `--recheck` to check an existing file). The interface takes four 32-bit words, where any nonzero final word selects the credit balance. See [what local state allows](../../design/verification.md#local-state-in-linked-code).

---

## Slices, lemmas, and binary search

### Read a fixed-width row

In `"id:ABCD"`, the header takes three bytes and each row takes two, so row 1 starts with `C` at byte 5. [This program](row_byte.slop) proves that calculation for every input its contract allows.

```slop
use std.offsets.{element_at}

// Read the first byte of a fixed-width row after a header.
pub fn first_byte(in data:[u8],header width:usize,count index:isize)->u8 !{}
  requires width>0 && 0<=index<count && header+count*width<=data.len
  ensures out==data[header+index*width]
= match element_at(header,index,count,width) {
  Ok(at) => data[at],
  Err(e) => 0
}
```

The caller proves that every row fits in `data` and the selected row exists. [`element_at`](../../std/offsets.slop) checks the full extent before returning an offset, so the verifier uses its contract to prove the read is safe, returns the promised byte, and never hits the error arm.

```sh
./slop run examples/contracts/row_byte.slop --no-z3
sed 's/data\[at\]/data[at+width]/' examples/contracts/row_byte.slop >build/bad-read.slop
./slop check build/bad-read.slop --no-z3
```

That edit reads one row too far, and Slop catches it with a one-byte, one-row input at index 0.

`first_byte` trusts its caller to validate the table. Since an external caller can [break that promise](../../docs/libraries.md#rely-on-a-promise-from-the-caller), the same file defines `first_byte_or`, which accepts any arguments and returns a fallback if the width is zero, the row doesn't exist, or the table doesn't fit in `data`. With [Zig](../../docs/development.md#development-setup) installed, Slop can check its linked WebAssembly for every slice, header, width, count, and index. See how to [call a library that reads your bytes](../../docs/libraries.md#search-your-bytes-with-a-verified-library).

```sh
./slop wasm examples/contracts/row_byte.slop --library first_byte_or --no-z3 -o build/row.wasm
```

### Read a slice in a proof

[`peek`](peek.slop) returns the byte at offset `i`, or zero if the input ends before then. Its contract describes the answer with `at`, while the body slices from `i` and reads the first byte.

```slop
pub fn peek(src:Bytes,i:usize)->usize !{}
  ensures out==at(src,i)
= {
  if i>=src.len { return 0 }
  prove suffix(src,i)
  widen(head(src[i..src.len]))
}
```

The [lemma](#prove-a-lemma-once) `suffix` states that the first byte of `src[i..src.len]` is `src[i]`, requiring `i<src.len`. Try letting the end position slip through:

```sh
./slop run examples/contracts/peek.slop
./slop focus peek --file examples/contracts/peek.slop --prove \
  --replace 'i>=src.len' 'i>src.len'
```

Expect a `precondition` failure: an empty input with `i=0` reaches the lemma with no byte to read. You can also [replay the saved proof](peek-wasm.proof) of the original program without Z3:

```sh
./slop certify examples/contracts/peek.slop --target wasm32-wasi \
  --recheck examples/contracts/peek-wasm.proof
```

### Replay a proof about a slice

In a [window of a slice](window.slop), index 0 is the first element of the window. In `[10,20,30,40]`, for instance, the window from 1 up to 3 is `[20,30]`: index 1 returns `Ok(30)`, while index 2 returns `Err(2)` because the window only has two elements.

```slop
pub fn window_at(in xs:[u32],lo hi i:usize)->Result[u32,usize] !{}
  requires lo<=hi && hi<=xs.len
  ensures match out {
    Ok(value) => i<hi-lo && value==xs[lo+i],
    Err(index) => i>=hi-lo && index==i
  }
= {
  let window=xs[lo..hi]
  get(window,i)
}
```

The [lookup helper](lookup.slop) reads `window[i]`, while the contract refers to `xs[lo+i]`; Slop checks the bounds and proves both expressions read the same cell. Replay the [saved proof](window-wasm.proof) without Z3 or Zig:

```sh
./slop certify examples/contracts/window.slop --library window_at \
  --target wasm32-wasi --recheck examples/contracts/window-wasm.proof
```

Because the module has no `main`, `--library` selects the function and `--target` fixes the word size. Expect four witnesses, six refutations, and zero solver queries. This verifies the [source proof](../../design/verification.md#slice-certificates); the linked-code checkers handle [byte slices](../../docs/libraries.md#search-your-bytes-with-a-verified-library) but not slices of wider integers.

### Find the first maximum

Which index wins a tie? [This scan](max_index.slop) returns 1 for `[2,8,4,8]`, and the contract explains why:

```slop
  requires xs.len>0
  ensures (out<xs.len && all(0,xs.len,|i| xs[i]<=xs[out])
           && all(0,out,|i| xs[i]<xs[out]))
```

The first `all` says no reading exceeds the chosen one, and the second says every earlier reading is strictly smaller. The loop maintains both facts across the slice it has visited so far.

Replay the [saved proof](max_index-wasm.proof) without Z3. Slop checks two witnesses and 18 refutations, including the step from one loop iteration to the next.

```sh
./slop certify examples/contracts/max_index.slop --library max_index \
  --target wasm32-wasi --recheck examples/contracts/max_index-wasm.proof
```

With Z3 installed, try a change that picks the last maximum. This leaves the file alone.

```sh
./slop focus max_index --file examples/contracts/max_index.slop --prove \
  --replace 'xs[i]>xs[best]' 'xs[i]>=xs[best]'
```

Expect an `invariant_step` failure: for `[0,0]`, the second reading replaces the first, leaving an earlier reading equal to the chosen one and breaking the strict-inequality rule.

### Prove a lemma once

A **lemma** is a fact you prove once and reuse in other proofs. Splitting a nonempty range at its midpoint gives two handy facts: the midpoint stays inside the range, and the right half gets the extra element when the length is odd.

The [shared lemma](halves.slop) states these facts about a length `n`. It returns `Unit` because the promises describe its input.

```slop
pub fn split_fits(n:usize)->Unit !{}
  requires n>0
  ensures n/2<n
  ensures 0<n-n/2<=n
  ensures n-n/2==(n+1)/2
= {
  prove n==2*(n/2)+n%2
}
```

In the [binary search](lower_bound.slop), the active range starts at `lo` and ends just before `hi`. Inside the loop, `lo<hi` satisfies the precondition, and the next two lines let the verifier apply all three promises to the midpoint calculation:

```slop
prove split_fits(hi-lo)
let mid=lo+(hi-lo)/2
```

For any sorted byte slice, the search returns the first index whose byte is at least the key, or the slice length if every byte is smaller. The contract handles duplicates and empty slices, and Slop checks that the input is sorted at each call, every read stays in bounds, and every iteration shrinks the range.

```sh
./slop check examples/contracts/lower_bound.slop
./slop focus lower_bound --file examples/contracts/lower_bound.slop --prove \
  --replace 'hi=mid' 'hi=mid+1'
```

The edit fails: with one byte left, `mid` equals `lo`, so setting `hi=mid+1` can leave `hi` unchanged.

[Round up a half](upper_half.slop) uses the same lemma to compute `(n+1)/2` as `n-n/2`, which works even at `usize.max`. Slop can replay the proof for both this example and the [binary search](#build-a-byte-search-without-z3). See the [lemma rules](../../design/verification.md#lemmas) for what Slop checks at each use.

### Build a byte search without Z3

In `"abbc"`, both positions 1 and 2 hold `b`, so the [binary search](lower_bound.slop) must return 1. More generally, it returns the first position with a byte at least as large as the key, or the length if none qualifies.

The [native proof](lower_bound-native.proof) covers every sorted byte slice on a 64-bit target. After `make ready`, try it with Python 3.12 or later.

```sh
file=examples/contracts/lower_bound
./slop build "$file.slop" --proof "$file-native.proof" -o build/lower-bound
build/lower-bound
```

You can also create a fresh proof from the [source](lower_bound.slop) without Z3. This works on both 32-bit and 64-bit hosts.

```sh
./slop certify examples/contracts/lower_bound.slop --no-z3 -o build/search.proof
./slop run examples/contracts/lower_bound.slop --proof build/search.proof
```

Slop finds 5 witnesses and 29 refutations. It proves that every byte before the result is smaller than the key, even when the input is too large to try every index individually.

The build checks 34 questions across the search, its caller, and the [halving lemma](halves.slop), exiting with status 0 after testing duplicate keys, empty input, and a key past the end. For a 32-bit WebAssembly build, use the [WebAssembly proof](lower_bound-wasm.proof) with Zig:

```sh
./slop wasm "$file.slop" --proof "$file-wasm.proof" -o build/lower-bound.wasm
```

These builds verify the [source](../../design/verification.md#byte-certificates), while still relying on the compiler and runtime for the loop and borrowed memory. Passing `--require-code-proof` stops the build because the linked checker doesn't cover those operations yet.

The [newline search](newline.slop) takes arbitrary bytes from stdin. With its [64-bit proof](newline-native.proof), this command exits with status 0 even with a zero byte before the newline.

```sh
printf 'a\000b\n' | ./slop run examples/contracts/newline.slop --proof examples/contracts/newline-native.proof
```

The program exits with status 1 when there is no newline. Its guarantee assumes a successful read.

### Prove a search over binary input

[The newline program](newline.slop) exits with status 0 if stdin contains a newline and 1 otherwise. Its helper makes a stronger promise: it returns the **first** occurrence of any byte, or the input length if the byte isn't found.

```slop
pub fn locate(in src:[u8],needle:u8)->usize !{}
  ensures (out<=src.len && (out==src.len || src[out]==needle)
           && all(0,out,|j| src[j]!=needle))
= {
  for i in 0..src.len
    invariant all(0,i,|j| src[j]!=needle) {
    if src[i]==needle { return i }
  }
  src.len
}
```

`all(0,i,|j| src[j]!=needle)` states that no position before `i` holds the byte. At the start there are no earlier positions, and each iteration adds one more confirmed mismatch—ruling out any earlier match when the byte is found, or covering the whole input if it isn't.

```sh
./slop check examples/contracts/newline.slop
printf 'first\nsecond' | ./slop run examples/contracts/newline.slop
./slop focus locate --file examples/contracts/newline.slop --prove --replace 'return i' 'return src.len'
```

The last command fails: a single-byte input containing the search byte already disproves the edit. Another [example](header.slop) strips an optional `S:` prefix and proves exactly which byte strings are accepted.

The proof begins with the bytes passed to `main` after a successful read—including zeroes and invalid UTF-8—while still relying on the [input driver and runtime](../../design/verification.md#byte-strings-and-bounded-quantifiers) to load and preserve them.

---

## Stored functions

### Prove a stored call

[This example](steps.slop) nudges a byte up by one, or down to 254 when it's already 255. The two functions have different preconditions: `up` requires `n<255`, and `down` requires `n>0`.

```slop
pub type Step = static fn(u8)->u8 !{}

pub fn apply(step:Step,n:u8)->u8 !{}
  requires (if step==up then n<255 else n>0)
  ensures out==step(n)
= step(n)
```

In the contract, `step==up` checks whether `step` refers to the function `up`, and `ensures` uses the selected function's proved equation. At runtime, the executable calls the function only once.

```sh
./slop check examples/contracts/steps.slop --json
./slop focus bounce --file examples/contracts/steps.slop --prove \
  --replace 'choose(n<255)' 'choose(true)'
```

The first command lists the possible targets under `static_functions`. The second forces `bounce` to always choose `up`, triggering a `precondition` failure at `n=255` with `step` set to `up`, without modifying the file.

Use these saved proofs to run on a 64-bit host or build WebAssembly without Z3.

```sh
./slop run examples/contracts/steps.slop --proof examples/contracts/steps-native.proof
./slop wasm examples/contracts/steps.slop --proof examples/contracts/steps-wasm.proof \
  -o build/steps.wasm
```

Each command replays 27 source questions. [Calls through stored functions](../../design/verification.md#stored-functions) rely on the runtime stack guard and aren't covered by the linked instruction checker.

### Replace one stored function

[This table](routes.slop) holds functions that move a byte up or down. Calling `replace` returns the previous function so the caller can still use it.

```slop
pub fn replace(mut table:Vec[Action],i:usize,next:Action)->Action !{state}
  requires i<table.len
  ensures out==old(table[i])
  ensures table.len==old(table.len) &&
          all(0,table.len,|j| table[j]==(if i==j then next else old(table[j])))
= {
  let previous=table[i]
  table.set(i,next)
  previous
}
```

The second promise covers every entry: slot `i` gets `next`, and every other slot keeps its previous function. Try writing to slot 0 every time:

```sh
./slop run examples/contracts/routes.slop --no-z3
./slop focus replace --file examples/contracts/routes.slop --prove --no-z3 \
  --replace 'table.set(i,next)' 'table.set(0,next)'
```

Expect a `postcondition` failure: in a two-entry table, writing to slot 0 leaves slot 1 unchanged when the caller asked to update slot 1, and the counterexample prints the function names. Read the [vector proof rules](../../design/verification.md#vectors-of-functions) for the allocation assumptions.

---

## Loops, recursion, and recursive contracts

### Say what a loop adds up

A van can carry a certain load. How many parcels fit if you take them in order? To promise that, a contract needs the weight of the first few parcels, and `all` can't add anything up. Write a small function that calls itself and use it in the contract.

```slop
fn total(in weights:[u32])->u64
  requires weights.len<=1000000
  decreases weights.len
= if weights.len==0 then 0 else total(weights[0..weights.len-1])+u64(weights[weights.len-1])

pub fn fitting(in weights:[u32],limit:u32)->usize
  requires weights.len<=1000000
  ensures out<=weights.len && total(weights[0..out])<=limit
  ensures out<weights.len ==> total(weights[0..out+1])>limit
= {
  let mut load=u32(0)
  for i in 0..weights.len
    invariant load==total(weights[0..i]) && load<=limit {
    if weights[i]>limit-load { return i }
    load=load+weights[i]
  }
  weights.len
}
```

An empty list weighs zero. For a non-empty list, `total` adds the last parcel's weight to the total for all the earlier parcels. The contract then says that the first `out` parcels fit, and that one more would be too heavy.

The loop computes the same sum from the front, so its invariant ties `load` to the total of the parcels seen so far. Slop unfolds `total` by one parcel per iteration and knows the running sum never shrinks, which it needs for the early return. Because only the proof calls `total`, there is no runtime cost.

```sh
./slop check examples/contracts/parcels.slop
./slop focus fitting --file examples/contracts/parcels.slop --prove \
  --replace 'weights[i]>limit-load' 'weights[i]>=limit-load'
```

The edit fails because it skips a parcel that fits exactly.

Without the limit in `requires`, the check fails inside `total` with `operation can leave the u64 range` and tells you what limit you need. Leave out `decreases` and it asks for one. Remove the last element at each step so the definition matches a loop that reads from the front. See [what a definition can look like](../../design/verification.md#recursive-functions-in-contracts).

### Prove a loop and a recursive call

Imagine packing three items per box. How do you know the loop never loses an item? In [batches.slop](batches.slop), `full` counts boxes and `left` counts loose items. Their combined value must always equal the original count `n`.

```slop
while left>=3
  invariant full*3 + left == n
  decreases left {
  left = left-3
  full = full+1
}
```

Slop checks this equation before the loop and after every iteration, ensuring subtracting three is safe, `full+1` fits, and `left` shrinks each time. When the loop ends, fewer than three items remain. The same program uses `for i in 0..full invariant count == i*3` to tally the packed items.

```sh
./slop check examples/contracts/batches.slop
./slop run examples/contracts/batches.slop
./slop focus split --file examples/contracts/batches.slop --prove --replace 'left-3' 'left-2'
```

The last command fails (checked in memory by `focus`): starting with three items, the edited loop packs a box and still leaves one item behind. Note that a diagnostic can show any state the invariant allows—if that state is impossible in your program, check what your invariant left out.

[Parity](parity.slop) defines two mutually recursive functions, both declaring `decreases n`. Try leaving the argument unchanged in one direction:

```sh
./slop check examples/contracts/parity.slop
./slop focus odd --file examples/contracts/parity.slop --prove --replace 'even(n-1)' 'even(n)'
```

At `n = 1`, the call goes from 1 to 1. Slop rejects the edit before assuming anything about the answer. [Executable builds](../../design/verification.md#induction-and-termination) also check a bound on recursion depth for the chosen target.

### Prove recursion across files

A tree is either `x` or two trees inside parentheses separated by a comma. [This reader](trees.slop) returns the leaf count as its exit status—or zero if the input is invalid or longer than 63 bytes. Use `printf` so the input ends right at the closing parenthesis:

```sh
./slop check examples/contracts/trees.slop --no-z3
./slop build examples/contracts/trees.slop --no-z3 -o build/trees
printf '%s' '(x,(x,x))' | build/trees
echo "$?"
```

The last line prints `3`. [One file](tree_reader.slop) reads a leaf or an opening parenthesis, while [the other](pair_reader.slop) reads both children and the closing parenthesis. If either fails, it leaves the caller's cursor untouched.

On success, each reader proves its result equals the number of `x` bytes consumed. A full tree with `n` leaves has `n-1` opening parentheses, `n-1` closing parentheses, and `n-1` commas—exactly `4*n-3` bytes in all. The [tests](../../lab/test_module_contracts.py) verify syntax separately by reducing each innermost `(x,x)` to `x`; the contracts alone don't prove which strings the reader accepts.

You can [check the saved proof](trees-wasm.proof) for a 32-bit target with just the compiler and Python 3.12 or later—this doesn't run WebAssembly:

```sh
./slop certify examples/contracts/trees.slop --target wasm32-wasi \
  --recheck examples/contracts/trees-wasm.proof
```

Expect 10 witnesses, 50 refutations, and `0 solver queries`. Whenever Slop needs an example showing that a contract rules out a result, it [checks the counts against the actual bytes](../../design/verification.md#byte-count-certificates).

Try updating the cursor even when the second reader fails.

```sh
./slop focus tree --file examples/contracts/tree_reader.slop --prove --no-z3 \
  --replace 'if leaves>0' 'if leaves>=0'
```

Expect a `postcondition` failure: a single opening parenthesis is enough to expose the bug, since the edited reader reports zero leaves while advancing to position 1 instead of staying at 0 as `out==0 ==> at==old(at)` requires.

The two files import each other. To see why the calls terminate, let `r` be the number of unread bytes.

- `tree` starts at `2*r`. It reads the opening parenthesis before calling `pair`, so the next measure is `2*(r-1)+1`.
- `pair` starts at `2*r+1`. It can call `tree` at the same position because `2*r` is already smaller.

Try leaving the opening parenthesis unread.

```sh
./slop focus tree --file examples/contracts/tree_reader.slop --prove --no-z3 \
  --replace 'next=at+1' 'next=at'
```

Expect a `recursive_decrease` failure naming the call in `tree_reader.slop` and the measure in `pair_reader.slop`. With a 63-byte limit, even the larger starting measure is at most 127, fitting within WebAssembly's allowance of 128 guarded calls (including the final call at zero).

---

## Generics, vectors, output, and parallelism

### Prove a generic counter at two widths

In [this program](readings.slop), a reading can be `Pending`, `Dropped`, or `Sample(n)`. The `step` function leaves the first two cases unchanged, and increments a sample—wrapping to zero at the largest value of its type.

```sh
./slop check examples/contracts/readings.slop --json
./slop run examples/contracts/readings.slop
```

Both calls in `main` start at 255: the 8-bit counter wraps to zero while the 16-bit counter reaches 256. The proof covers every input of each concrete type, including both sample-free cases. The JSON report lists the types under `data_types` and both versions of `step` under `functions`.

[Try wrapping both counters at 255](../../tools/focus.md#prove-a-generic-variant) to see which contract breaks.

### Prove what an append preserves

The [countdown](countdown.slop) example builds a vector from `n` down to 1, moves it to the caller, reads the first value through a view, and pops the last one:

```sh
./slop check examples/contracts/countdown.slop --no-z3 --json
./slop run examples/contracts/countdown.slop --no-z3
```

The contract on `append` makes three promises: the vector grows by one, the new slot holds `n`, and every earlier slot keeps its value.

```slop
ensures xs.len==old(xs.len)+1 && xs[old(xs.len)]==n &&
        all(0,old(xs.len),|j| xs[j]==old(xs[j]))
```

Here `old(xs[j])` refers to slot `j` at function entry. Because only the proof uses that snapshot, the executable never copies the vector for this clause. [Try an append that overwrites a previous value](../../tools/focus.md#prove-an-append).

The view in `main` isn't used after the call to `pop`. Slop checks that the requested storage fits on the target and assumes allocation succeeds. You can also [replay the saved proof](countdown-wasm.proof) for a 32-bit target without Z3 or Zig:

```sh
./slop certify examples/contracts/countdown.slop --target wasm32-wasi \
  --recheck examples/contracts/countdown-wasm.proof
```

Expect 31 witnesses, 44 refutations, and `0 solver queries`. Of the 75 questions, 25 come from the Slop code and 50 check the [runtime's storage arithmetic](../../design/verification.md#vector-certificates).

### Prove what a program prints

The [greeting](hello.slop) is the default program for `make run`. Its contract includes the final newline.

```slop
fn main()->Unit !{io}
  ensures stdout=="Hello from Slop!\n"
= print_line("Hello from Slop!")
```

`io` declares that the function can perform I/O, and `stdout` describes the bytes it writes during a call (use `stderr` for error output). A helper's writes are appended to its caller's output in call order.

```sh
printf 'one\r\ntwo' | ./slop run examples/contracts/first_line.slop --no-z3
printf 'a\000b' | ./slop run examples/contracts/echo.slop --no-z3 | od -An -tx1
```

The [first program](first_line.slop) prints `one` followed by a newline, while the [echo loop](echo.slop) proves it writes back the exact input even with zero bytes—the second command outputs `61 00 62`.

Both commands generate fresh proofs without Z3. To check the [saved first-line proof](first_line-wasm.proof) for WebAssembly without Zig or Z3:

```sh
./slop certify examples/contracts/first_line.slop --target wasm32-wasi --recheck examples/contracts/first_line-wasm.proof
```

Expect 5 witnesses and 23 refutations. [Try an edit that drops a newline](../../tools/focus.md#prove-an-output-contract). The proof assumes reads, writes, and flushing succeed; [see the exact rules](../../design/verification.md#output-contracts) for errors and helper calls.

### Prove a parallel byte count

```sh
printf 'one\ntwo\nlast' | ./slop run examples/contracts/parallel_count.slop --no-z3
printf 'one\ntwo\nlast' | ./slop run examples/contracts/parallel_echo.slop --no-z3
```

The [counter](parallel_count.slop) prints `2` (counting newline bytes, so the trailing word adds nothing), and the [echo](parallel_echo.slop) writes every byte in input order.

```slop
fn lines(in src:[u8],jobs:usize)->usize !{alloc,parallel}
  ensures out==count_byte(src,10)
= sum_chunks(src,10,jobs,10,count)
```

The first `10` tells the runtime where it may split the input, and the second tells the worker which byte to count. [Change just the second one](../../tools/focus.md#check-a-parallel-worker) and the proof fails.

Each worker receives a read-only chunk and its starting offset, and its loop proves the count for that chunk. Because the chunks partition the input without overlap, their sum equals the total count and no partial sum can exceed the input length.

If a check fails in a `sum_chunks` visitor, you still get the output a loop would have printed up to that check. [The runtime](../../bootstrap/README.md#streams-files-and-workers) limits how long it waits after a failure, so a slow earlier visitor or a stalled reader can cut the output short.

Short inputs may run entirely on the calling thread; the [proof](../../design/verification.md#parallel-chunk-proofs) holds for every allowed worker count. These examples require a native target.

### Handle a missing worker reply

```sh
printf 'one\ntwo\nlast' | ./slop run examples/contracts/supervised_count.slop --no-z3
```

The [supervised counter](supervised_count.slop) prints `2` when every worker confirms its count. If a worker disappears before confirming, it writes `incomplete` to stderr, leaves stdout empty, and exits with status 1.

```slop
fn checked(in src:[u8],jobs:usize)->Result[usize,usize] !{io,alloc,clock,state,parallel,process}
  ensures match out {
    Ok(n) => n==count_byte(src,10),
    Err(at) => at<src.len && (at==0 || src[at-1]==10)
  }
= try_sum_chunks(src,10,jobs,10,count)
```

The [native supervisor](../../design/verification.md#supervised-chunk-results) returns `Ok(total)` only for a complete count, and `Err(at)` with the starting byte offset of the first unconfirmed chunk (which can be zero, including if workers fail to start). Empty input always returns `Ok(0)`, and the worker must be pure. [Try returning a made-up count after a lost reply](../../tools/focus.md#check-a-parallel-worker) to see why both cases matter.

On a 64-bit native target, replay the [saved proof](supervised_count-native.proof) without starting any workers.

```sh
./slop certify examples/contracts/supervised_count.slop --recheck examples/contracts/supervised_count-native.proof
```

Slop checks 30 questions about the source and 94 about the [runtime model](../../design/verification.md#parallel-certificates). The proof assumes synchronization, allocation, and I/O succeed, while still accounting for a worker that fails to reply.

### File and worker effects

Run `./slop check examples/contracts/effects/staged.slop`, `./slop check examples/contracts/effects/regular.slop --no-z3`, or `./slop check examples/contracts/effects/workers.slop`. Use `./slop certify FILE -o saved.proof` and `./slop build FILE --proof saved.proof -o program` to save and replay a proof.

`published(path,data)` means this call installed exactly those bytes at that path. `unpublished(path)` means the call installed nothing there, though an older file may still exist. Both predicates compare exact path bytes, so `"x"` and `"./x"` count as different paths even when they refer to the same file.

The [staged example](effects/staged.slop) finishes or cancels every file, and failed writes block publication. Because a late error can leave the complete file visible, the example returns 2 for `CreationUnknown`. Inspect the destination before retrying.

`read_bytes(path,data)` records a successful read of a pinned regular file. The limit is capped at half the largest `usize`. The [reader](effects/regular.slop) checks one byte past that limit and returns no partial data on a size, read, or close error.

The [worker example](effects/workers.slop) submits two batches. Only `Confirmed(Value(n))` contributes to a successful total. `Uncertain(Some(answer))` can carry a value even when its acknowledgement was lost, and any failed or missing reply must reach the caller as a failure.

The [file helpers](effects/staged_helpers.slop) return an open file to the caller as `Result[NewFile,FileError]`. Each call to `append` borrows the file with `in file:NewFile`, and the owner later passes it to `publish` or `discard`. The checker tracks the path, the written bytes in order, and the first write error across these calls. This helper profile allows one shared file per call, no mutable parameters, and no loops or recursion in the helpers.

The [streaming fold](effects/worker_stream.slop) sends one row per input byte and waits for its receipt before submitting the next batch. Running `printf 'Hello, Slop!' | ./slop run examples/contracts/effects/worker_stream.slop --no-z3` prints `12`. Empty input gives `0` after a successful launch. The loop invariant `total==i` states the count before each iteration, and Slop also checks that each step adds the confirmed value exactly once—even when every reply carries the same value.

The native worker profile checks one named pure handler and one fold that borrows a fresh team from `main`. It supports straight-line batches, a single range loop that sends and waits, or separate submission and receipt loops. For symbolic ranges, the checker tracks one batch per index and one running total. Separate loops must submit equal-sized batches and wait for the exact same number of receipts. A failed launch or fold must leave stdout empty and return a status whose low byte is nonzero.

These builds keep the C runtime checks enabled. Slop checks application contracts against source-pinned models of the library and runtime, and does not verify the operating system.

---

## Saved proofs and the TypeScript reader

### Check every input without Z3

You can build the status filter as a native library on 64-bit Linux or as a WebAssembly module. The [native certificate](validated.proof) covers the library and its import, while the [WebAssembly certificate](service.proof) also covers the command that calls it.

After `make ready`, build the native library with your C compiler.

```sh
./slop lib examples/contracts/validated.slop --proof examples/contracts/validated.proof --export selected -o build/filter.so
./slop lib examples/contracts/validated.slop --proof examples/contracts/validated.proof --export selected --recheck build/filter.so
```

With Zig installed, you can also build the WebAssembly version.

```sh
./slop wasm examples/contracts/service.slop --proof examples/contracts/service.proof --export selected -o build/filter.wasm
./slop wasm examples/contracts/service.slop --proof examples/contracts/service.proof --export selected --recheck build/filter.wasm
```

Each command replays the source proof and runs a fresh check on the linked instructions for all 4,294,967,296 possible `u32` inputs. Both rechecks work without a linker and never run the supplied file. Add `--json` to see the source evidence under `certificate` and the [linked-code check](../../design/verification.md#linked-integer-checks) under `executable_proof`.

For your own library, run `./slop certify FILE --library NAME -o PROOF`, using the first function you plan to export for `NAME`. For WebAssembly, use `./slop certify FILE --target wasm32-wasi -o PROOF`. For programs within the [supported proof rules](../../design/verification.md#source-proof-certificates), you can also [try `--no-z3`](../../docs/verification.md#make-a-proof-without-z3).

### Prove the TypeScript reader from source

The [TypeScript reader](../../apps/ts/README.md#what-the-reader-proves) covers the UTF-8 decoder, line searches, and comment-skipping logic. To generate and verify a fresh proof using only the native compiler and Python's standard library, run these commands from the repository root:

```sh
make ready
./slop certify apps/ts/utf8.slop --library char_at --no-z3 -o build/reader.proof
./slop certify apps/ts/utf8.slop --library char_at --recheck build/reader.proof
```

The first `./slop certify` builds a fresh proof straight from source without using either saved reader proof, and the second checks that new proof back against the source. Both should report `40 witnesses`, `336 refutations`, and `0 solver queries`, covering all 20 functions in the module—including the rule that malformed input consumes exactly one byte.

This is a source proof. See [what the TypeScript build checks](../../apps/ts/README.md#what-the-build-checks) for the other modules and the parts of the toolchain you still trust.

## Combine two certified libraries

[`digit_value`](digit.slop) turns an ASCII digit into a number, and its caller has to prove that the byte lies between 48 and 57. [`parse_pair`](decimal_pair.slop) checks both bytes before calling it twice, returning 42 for the bytes in `"42"` and 255 if either byte isn’t a digit.

```sh
make ready
./slop wasm examples/contracts/digit.slop --library digit_value --no-z3 --certified -o build/digit.wasm
./slop wasm examples/contracts/decimal_pair.slop --library parse_pair --no-z3 --certified --component build/digit.wasm -o build/pair.wasm
./slop verify build/pair.wasm
```

The second build needs the same Slop sources that went into the first library. It replays the first proof and checks its instructions, then proves the caller using only the certified exports’ contracts before checking the final instructions as well. Both libraries are linked into one module, exposing only `parse_pair` and memory.

You can copy just `pair.wasm` to another computer with Slop. The last command checks both libraries offline—without Zig, Z3, or the original sources—and prints each library’s SHA-256 digest and verified exports. To require your exact copy of the first library, add `--component build/digit.wasm` to `./slop verify build/pair.wasm`. A digest identifies the file. It doesn’t tell you who made it.

## Combine a chain or a diamond

Start with `digit.wasm` and `pair.wasm` from the previous example. [`parse_year`](decimal_year.slop) calls `parse_pair` to read the last two digits of a year, and `parse_pair` calls `digit_value`. You only need to pass the direct dependency on the command line, though the build still needs all three Slop sources.

```sh
./slop wasm examples/contracts/decimal_year.slop --library parse_year --no-z3 --certified --component build/pair.wasm -o build/year.wasm
./slop verify build/year.wasm
```

[`parse_triple`](decimal_triple.slop) calls both [`hundreds`](decimal_hundreds.slop) and `parse_pair`, which both depend on the same `digit.wasm`. Repeat `--component` to pass both branches. Slop checks the shared library once per verification and stores its code and proof once.

```sh
./slop wasm examples/contracts/decimal_hundreds.slop --library hundreds --no-z3 --certified --component build/digit.wasm -o build/hundreds.wasm
./slop wasm examples/contracts/decimal_triple.slop --library parse_triple --no-z3 --certified --component build/hundreds.wasm --component build/pair.wasm -o build/triple.wasm
./slop verify build/triple.wasm
./slop verify build/triple.wasm --component build/digit.wasm --component build/pair.wasm
```

`parse_year(50,54)` returns 2026 and `parse_triple(52,48,52)` returns 404. Both parsers return 65535 if any byte isn’t an ASCII digit. The first verification needs only `triple.wasm`. The second also confirms that the embedded libraries match your copies of `digit.wasm` and `pair.wasm` byte for byte.

## Update a field in an owned vector

[`edit`](owned_rows.slop) writes `table.rows[i].x=v` and increments the edit count. Its caller has to prove that the row exists and that the counter has room. The contract guarantees that the length, every other row, and the selected row’s `y` stay the same. The example also saves a copy of the row before the edit and checks that it still holds its original value after the table moves.

```sh
./slop run examples/contracts/owned_rows.slop --no-z3
./slop check examples/contracts/owned_rows.slop --no-z3 --json
```

Look for `storage.cleanup_fields` in the JSON report to see which fields Slop expects each record to release. Slop checks the generated helpers that move owning records and release their fields in reverse order. Shared arena handles stay with the arena. The proof tracks their types but makes no promises about their contents. It still assumes allocations succeed and the C runtime’s memory operations behave normally.

To measure `--partial` across the 48 programs from the original roadmap, run `python3 -m lab.contract_coverage` with Z3 installed. It counts imported functions each time a program includes them. The `checks` totals count original check sites, leaving out extra copies generated for other processors or conditional fast paths. A function can have some checks removed and still lack a proof for the rest of its body.
