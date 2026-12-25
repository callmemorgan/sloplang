# Small kernels in four languages

We wrote ten small programs in Slop, Rust, C++ and Go. All four versions use the same algorithm and produce the same answers. Then we counted their tokens and the instructions their native code runs.

- **Whole programs:** Slop and Rust need almost the same number of tokens. Go needs 3% more than Slop and C++ 15% more.
- **Language only:** without imports, input and output, Rust needs 8% more tokens than Slop, Go 12% and C++ 28%. Compact formatting explains much of this. Without indentation and optional spaces, Slop and Rust are even and Go is 3% longer.
- **Native code:** Slop runs 23% more instructions than Rust and 28% more than C++ on average, when all three check overflow and indices. Across the ten kernels, that ranges from 17% fewer to twice as many.

These results come from Clang 23.1.7, GCC 16.2.1, Rust 1.97.1 and Go 1.27.5 on x86-64 Linux. The exact versions and every count are in [results.json](results.json).

![Token and instruction counts for the kernels](../../assets/kernels.svg)

### Tokens

These counts use `o200k_base`. The last column divides each total by Slop's on every tokenizer, so a number above 1 means more tokens than Slop.

<!-- tokens -->
| Tokens | Slop | Rust | C++ | Go | Compared with Slop on 8 tokenizers |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whole source | 5,105 | 5,110 | 5,860 | 5,241 | Rust 0.96–1.04, C++ 1.11–1.24, Go 0.97–1.10 |
| Language only | 3,394 | 3,652 | 4,354 | 3,818 | Rust 1.05–1.09, C++ 1.25–1.39, Go 1.00–1.17 |
| Language only, without layout | 3,012 | 3,003 | 3,563 | 3,093 | Rust 0.98–1.06, C++ 1.14–1.35, Go 0.97–1.03 |
<!-- end tokens -->

### Native code

The checked builds stop on overflow and bad indices like Slop does. The next two columns are the usual release builds without the overflow checks. In the last two columns, a number above 1 means Slop runs more instructions.

<!-- native -->
| Instructions per input byte | Slop | Rust, checked | C++, checked | Rust | C++ | Slop, GCC | C++, GCC | Slop ÷ Rust, checked | Slop ÷ C++, checked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [byte_search](byte_search/kernel.slop) | 30.3 | 24.0 | 21.8 | 16.0 | 11.7 | 25.2 | 14.9 | 1.26 | 1.39 |
| [csv_total](csv_total/kernel.slop) | 24.2 | 21.7 | 22.1 | 21.5 | 22.0 | 15.9 | 18.6 | 1.12 | 1.09 |
| [decimal_parse](decimal_parse/kernel.slop) | 39.6 | 19.9 | 21.0 | 19.7 | 19.4 | 38.9 | 19.1 | 1.99 | 1.89 |
| [even_sum](even_sum/kernel.slop) | 3.2 | 2.0 | 1.6 | 1.6 | 1.6 | 2.2 | 1.9 | 1.55 | 2.00 |
| [lexer](lexer/kernel.slop) | 15.9 | 14.0 | 14.1 | 13.7 | 13.8 | 21.2 | 12.3 | 1.13 | 1.13 |
| [log_report](log_report/kernel.slop) | 10.1 | 9.4 | 9.3 | 9.3 | 9.9 | 15.2 | 7.7 | 1.07 | 1.09 |
| [lower_bound](lower_bound/kernel.slop) | 15.4 | 10.1 | 10.0 | 10.0 | 8.3 | 16.6 | 10.1 | 1.53 | 1.54 |
| [range_merge](range_merge/kernel.slop) | 1.4 | 1.7 | 1.4 | 1.7 | 1.4 | 1.4 | 1.3 | 0.83 | 0.97 |
| [utf8_scan](utf8_scan/kernel.slop) | 14.7 | 14.9 | 14.0 | 12.1 | 10.2 | 10.4 | 8.6 | 0.98 | 1.05 |
| [varint_sum](varint_sum/kernel.slop) | 12.0 | 10.2 | 11.1 | 16.9 | 16.9 | 25.6 | 14.8 | 1.18 | 1.08 |
| **Geometric mean** |  |  |  |  |  |  |  | **1.23** | **1.28** |
<!-- end native -->

Slop runs more instructions than checked Rust in eight of the ten kernels, and more than checked C++ in nine. Compared with the usual release builds, it runs 28% more than Rust and 38% more than C++. We know the main causes of the three largest gaps:

- **`decimal_parse` and `even_sum`** use signed arithmetic. To detect overflow, Slop's runtime compares numbers with their limits. Rust and C++ use the processor's overflow flag. When we tried that in a copy of the runtime, `even_sum` ran 50% fewer instructions and `decimal_parse` 37% fewer. The other eight kernels didn't change.
- **`lower_bound`** checks on every step that the search range got smaller, because Slop checks at run time that a `while` loop makes progress. It also tests the midpoint for overflow.

### Code size

This covers all code the kernel can reach in its own file, without shared libraries, for the three matched builds.

<!-- code -->
| Bytes of code | Slop | Rust | C++ |
| --- | ---: | ---: | ---: |
| byte_search | 566 | 271 | 278 |
| csv_total | 737 | 506 | 605 |
| decimal_parse | 756 | 336 | 452 |
| even_sum | 395 | 91 | 81 |
| lexer | 786 | 602 | 632 |
| log_report | 1,049 | 828 | 878 |
| lower_bound | 328 | 220 | 221 |
| range_merge | 933 | 840 | 756 |
| utf8_scan | 475 | 474 | 410 |
| varint_sum | 600 | 455 | 528 |
<!-- end code -->

### Memory

Kernels that don't build a result made no allocator calls in any build. The rest push onto an empty vector, so the calls mostly depend on how large each library makes its first allocation. Slop starts with room for 16 items.

<!-- memory -->
| Kernel | Slop, allocator calls | Rust, allocator calls | C++, allocator calls | Slop, peak heap KiB | Rust, peak heap KiB | C++, peak heap KiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| range_merge | 12 | 14 | 16 | 256 | 256 | 384 |
<!-- end memory -->

## What each number means

We keep these measurements separate. They answer different questions, so a sum or an average across them would mean nothing.

- **Whole source** counts each complete program as written, with imports, input and output. It depends on the standard library. Rust reads a list of numbers in one line, while Slop needs a small loop.
- **Language only** counts the kernel's types and functions without imports. All four versions use the same algorithm, names and comments. A second count also drops indentation and optional spaces, because each language has its own formatter. We build and test those stripped versions too.
- **Editing** counts the messages in a scripted change: the edit, the compiler's or test's reply, and the repair. The replies are real. The edits are written in advance, so this says nothing about how often a model gets them right. The [runner](edits.py) has one [sample change](edits/plus_sign.toml) so far, not enough to compare languages.
- **Native cost** counts the instructions, allocator calls and code bytes of the kernel alone. The input is decoded before counting starts.

Instruction counts hardly change on a busy computer, which is why we use them. They are not run times. A division counts as one instruction but takes much longer than an addition, and Slop checks some multiplications by dividing.

## The kernels

| Kernel | What it exercises |
| --- | --- |
| [utf8_scan](utf8_scan/kernel.slop) | Validates UTF-8 byte by byte, counts characters and finds the first bad sequence |
| [byte_search](byte_search/kernel.slop) | Finds every separate match of a short text |
| [lower_bound](lower_bound/kernel.slop) | Looks up unsorted queries in sorted numbers with a binary search |
| [csv_total](csv_total/kernel.slop) | Adds one CSV column, with quoted fields and four kinds of errors |
| [log_report](log_report/kernel.slop) | Parses log lines with a cursor and sums them up in a record |
| [even_sum](even_sum/kernel.slop) | A checked signed fold over a filtered list, written as a pipeline in Slop and Rust |
| [lexer](lexer/kernel.slop) | Splits source text into names, numbers, texts and marks |
| [varint_sum](varint_sum/kernel.slop) | Decodes variable-length integers with shifts and masks, then adds them with wraparound |
| [decimal_parse](decimal_parse/kernel.slop) | Parses signed 64-bit decimals up to their exact limits |
| [range_merge](range_merge/kernel.slop) | Merges sorted intervals into a new vector |

## How we keep it fair

- **Same behavior on every input.** When an input can trigger an overflow or a bad index, all four languages return an explicit error at the same position. Each kernel comes with an independent [Python model](decimal_parse/cases.py). The [suite](suite.py) compares every program with it on ordinary, extreme, broken and random inputs, and checks the exit status.
- **Same checks in native code.** Slop stops when ordinary arithmetic overflows or an index is out of range, even where that can never happen. The main comparison builds Rust with `overflow-checks=on`. It builds C++ with Clang's integer checks and the standard library's index checks. We also report the usual release builds without them. Slop has one more check that the others lack. It makes sure that every `while` loop makes progress.
- **Same back end and options.** Slop's C code, C++ and Rust all go through LLVM at their highest optimization level for ordinary x86-64. We turn off the stack guards that some Linux distributions add to C and C++, since Rust has none. A second column uses GCC.
- **Same memory use.** Kernels that build a result push onto an empty vector. All others must finish without a single allocator call. The [runner](native.py) stops if one doesn't.
- **Natural code.** Each version should pass review by someone who writes that language. No version may hand its main work to a library routine that the others don't use, and none uses `unsafe`. A second author tried to break every kernel and looked for handicaps as well as shortcuts.

## Reproduce

You need 64-bit Linux on x86, GCC, Clang, Rust, Go and [the development environment](../../GUIDE.md#development-setup). Run these from the repository root after `make check`.

```sh
.venv/bin/python -m benchmarks.kernels.suite
.venv/bin/python -m benchmarks.kernels.tokens --check
.venv/bin/python -m benchmarks.kernels.edits
.venv/bin/python -m benchmarks.kernels.native
.venv/bin/python -m benchmarks.kernels.report --extended
.venv/bin/python -m unittest benchmarks.test_kernels
```

Add kernel names to run only those. The first run builds everything and takes a few minutes. Later runs reuse `build/kernels`. Set `KERNEL_BUILD` to keep those files elsewhere. The report command saves [results.json](results.json) and redraws the graphic. It needs `rsvg-convert` and the [optional tokenizers](../README.md#how-to-reproduce).

## Limits

- These are small functions. They can't predict the size or speed of a whole application.
- The authors know all four languages and tried to treat them alike, but they chose the tasks. A different set would give different ratios.
- The language-only count leaves out imports. That helps Slop most in `even_sum`, where the error type and its conversion come from Slop's library while the others declare their own.
- Slop has no hex or character literals. We write byte limits as decimals in all four languages, but keep `'0'` where the others would normally use it.
- `log_report` adds up digits in 64 bits, which suits Slop and Go. Checked 32-bit arithmetic would make the Rust version slightly shorter.
- `varint_sum` runs fewer instructions in the checked builds than in the usual ones. The checks tell LLVM how long the loop can get, so it unrolls the loop into larger code.
- The search in `lower_bound` assumes sorted input and doesn't check it.
- The Slop code size includes a small function that prints runtime errors. The matching functions in Rust and C++ live in their libraries and aren't counted.
- Go appears only in the token counts. Its runtime would need a different way to measure native code.
- We haven't published run times. They need a quiet computer, several trials and different cache states, as the [evaluation plan](../../design/lab.md#tests-that-could-change-the-design) describes.
