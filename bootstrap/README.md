# Building the Slop compiler

## Self-hosting

The [compiler](../compiler/) runs the same passes for normal programs and for itself. Passing `--compiler` enables the runtime primitives for working with tokens, syntax trees, symbols and output buffers. It selects the compiler entry points instead of the usual program's `main`. Use this mode for the trusted compiler sources.

On a fresh tree, [Python and Lark](compiler.py) translate a [pinned intermediate compiler](bridge/v1.slop) to C. This bridge is written in older Slop syntax and understands additional tagged unions, so it can compile today's compiler sources. The [seed grammar](seed.lark) stays small.

An existing compiler gets a tiny test program first. Only the previous compiler's specific error on a second `type` triggers the [bridge build](bridge/README.md). In that case the build checks the source digest with `sha256sum` or `shasum` and builds the bridge without Python. A current compiler takes the direct native path. Errors in the live source fail the build.

The native rebuild has three steps.

1. The previous compiler or the bridge builds a candidate from the current sources. This allows the code generator itself to change.
2. The candidate emits `build/stage2.c`. Once compiled, that version emits `build/stage3.c` from the same input.
3. The build compares those C files byte for byte, compiles the third stage and installs it as `build/slopc`. It also reports whether the native binaries match. Binary identity can depend on the toolchain.

From the repo root, run `make check` to seed if needed, rebuild natively and exercise all four example programs. `make selfhost` requires an existing compiler and never uses Python. To start with a compatible compiler on a fresh tree use `make check SLOPC=/absolute/path/to/slopc`. For a binary from before `self` and `for`, run `make bootstrap` once to upgrade from Python. `make test` includes the Python tests.

The [regression tests](test_compiler.py) change the tokenizer and C generator in temporary copies and check that the rebuilt compiler picks up each change. They also check evaluation order, invalid inputs, arithmetic failures and the runtime signatures. With `patch` installed, the suite reconstructs the previous compiler source and tests the native upgrade, including a damaged bridge and a failed rebuild.

## Compiler boundary

The Slop compiler reads one UTF-8 source unit from stdin and writes C11 on stdout. Compile the result with `-Ibootstrap` for the runtime headers. Source errors go to stderr with zero-based byte ranges and produce no partial C. The code generator accepts a smaller subset than the parser. Generic functions, records and proof contracts remain outside the native backend.

Both ordinary programs and the compiler can declare tagged unions with one scalar payload per variant or no payload. The backend emits C11 structs with a tag and union, then switches on the tag. In `--compiler` mode, the leading `Token` declaration still uses the private scanner representation (kind and end offset). Unions declared after `Token` work like ordinary tagged unions. The compiler's runtime types are available in compiler mode only.

The current subset checks indices, arithmetic and `while` loop measures at runtime. [Counted loops](../design/language.md#counted-loops-and-receivers) need no explicit measure. Integer literals are limited to 0 through 4294967295 and `usize` operations use the target's `size_t`. The low eight bits of a `usize` entry point result become the exit status. See the [scalar lab](../design/lab.md) for the separate verification experiment.

`build/slopc --tree` parses stdin and emits each child before its parent, without type checking. Discard the stream if parsing fails. The [focus tool](../tools/focus.py) uses these byte ranges to show one function and direct signatures. It submits edits to the native compiler with the full source in memory.

## Inspect individual passes

The commands below are development tools that use the Python seed to isolate each pass. The native rebuild does not call them.

The [tokenizer](../compiler/tokenizer.slop) decides where each token ends and what kind it is. The [Python bootstrap compiler](seed.py) translates a small [subset of Slop](seed.lark) to C11. The [runtime](runtime.h) checks byte access and arithmetic as the program runs. Each `while` loop's `decreases` expression must get smaller on every iteration.

The standalone front-end tools compile the trusted tokenizer and parser sources. The [scalar verifier](../design/lab.md) handles proof contracts separately.

## Run it

From the repo root, use Python 3.11+, Lark from the [lab dependencies](../lab/requirements.txt) and a C11 compiler named `cc`.

```sh
python3 -m bootstrap.lex --check
python3 -m bootstrap.lex examples/mid.slop
printf 'fn id(x:u32)->u32 = x\n' | python3 -m bootstrap.lex
python3 -m unittest discover -s bootstrap -v
```

Pass a file path or pipe UTF-8 source through stdin. The [command](lex.py) prints one JSON object per token. Each object contains `kind`, `text`, zero-based `start` and exclusive `end` byte offsets, and one-based `line` and `column` numbers. Columns count bytes. The output keeps spaces, comments, newlines and the final `Eof`. CRLF counts as one newline.

The scanner recognizes ASCII names, decimal integers, operators, punctuation, `//` comments and double-quoted UTF-8 strings. Strings can escape a quote, a backslash, or use `\n`, `\r` and `\t`. The scanner emits `BadEscape`, `UnclosedString` or `Invalid` and keeps going. The command exits with status 1 if any token is an error. Invalid UTF-8 stops the command before scanning.

## What the tokenizer self-check establishes

1. Lark reads the tokenizer source for the first build. Python generates C and `cc` builds the native executable.
2. That executable reads the same source. Joining the token texts must reproduce it exactly. Every significant token and its byte range must agree with the initial lexer.
3. Slop's tokens go straight into Lark's parser, skipping spaces, comments and newlines for this limited grammar. The generated C must match the first build byte for byte.

For a standalone build, `python3 -m bootstrap.lex --emit-c` prints the complete C11 source. The [native driver](driver.c) reads stdin and prints just the token kind and exclusive end offset. The Python command adds the original text, positions and JSON formatting.

## Parser bootstrap

Python and Lark read the trusted compiler sources first, and Python emits C. The [runtime](parser_runtime.h) supplies the token cursor and a stream of tree nodes. The native [Slop parser](../compiler/parser.slop) reads user input directly. [Python](parse.py) reconstructs the tree from those records without asking Lark to parse the user's file.

```sh
python3 -m bootstrap.parse --check
python3 -m bootstrap.parse examples/mid.slop
printf 'fn f(a b c:u32)->u32 = a+b*c\n' | python3 -m bootstrap.parse
```

The check compares Slop's syntax trees with Lark's for the tokenizer alone and for the combined tokenizer and parser sources. Both comparisons require identical generated C.

Pass a file path or pipe UTF-8 source through stdin. Each JSON node includes `kind`, zero-based `start` and exclusive `end` byte offsets, and either `children` or the original token `text`. Errors go to stderr as JSON with a one-based line number and byte column. The parser stops at the first error. The runtime limits nested parser calls to 512.

The parser handles the syntax in the example files. Parsing does not establish correct types, prove contracts or enable arbitrary Slop programs to compile. For instance, the parser can read a pipeline while the bootstrap compiler has no code generation rule for it yet.

`python3 -m bootstrap.parse --emit-c` prints the standalone C11 parser source. Its [driver](parse_driver.c) reads UTF-8 on stdin and writes each child before its parent. The Python command turns those records into JSON.
