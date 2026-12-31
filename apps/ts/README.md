# TypeScript in Slop

`sts` is the start of a TypeScript compiler written in Slop. Today it scans, parses and binds `.ts`, `.tsx`, `.mts` and `.cts` files. Binding links each name to its declarations and scope. It also builds the control flow graph that type narrowing needs. This hand-written front end cannot check types or write JavaScript.

For the whole compiler, see [the translated `tsc`](../../tools/ts/translate/README.md). A tool turns TypeScript's Go source into Slop, and the result checks types and writes the same files as the original.

It follows Microsoft's TypeScript 7.1 beta, which is written in Go, at commit [`3e9236361fa9`](https://github.com/microsoft/TypeScript/tree/3e9236361fa97a9e6c685f4833ac457ae2d8c50a). That version is the reference for every node kind, position, flag, symbol and error code.

## Parse and bind a file

Building `sts` needs a 64-bit target because the parser [packs a start and length](#where-the-parser-finds-text-and-children) into a single word. You can still check the reader on its own on a 32-bit target. The build also needs Python 3.12 or later and uses only the Python standard library.

```sh
make build/sts
build/sts tree tools/ts/fixtures/view.tsx
build/sts bind tools/ts/fixtures/bind.ts
```

Each line of `tree` shows a node's kind, start, end, flags and text. Children are indented below their parent. Positions count UTF-8 bytes. A node starts where the previous token ended, so its span includes leading comments. Syntax errors follow the tree as `error CODE START END`.

`bind` prints the same tree with the flags that binding sets, such as `Unreachable` and `HasImplicitReturn`. After the tree, it prints the symbol for each named declaration and the errors found by binding, such as a duplicate name. It leaves the syntax errors to `tree`. `graph` prints everything that binding builds: every scope, symbol, table and flow node.

`sts hash LIST`, `sts hash-bind LIST` and `sts hash-graph LIST` do the same work for each file named in `LIST`, but print numbers that stand for the output. `sts time LIST` reports the total parsing time and the total binding time for those files.

## What the reader proves

The [reader](utf8.slop) starts at any byte offset. If a character starts there, `char_at` returns its Unicode scalar value and its width in bytes. For malformed or incomplete input it returns U+FFFD and consumes one byte. Either way, a read inside the input advances by one to four bytes and stays within the input. At or past the end it returns the scanner’s sentinel of code zero and size one.

To check the [saved proof](utf8-64.proof) on a 64-bit target, run this from the repository root. It works without Z3.

```sh
./slop certify apps/ts/utf8.slop --library char_at --recheck apps/ts/utf8-64.proof
```

On a 32-bit target use [`utf8-32.proof`](utf8-32.proof). With [Z3 installed](../../docs/development.md#development-setup), try accepting one more leading byte.

```sh
./slop focus char_at --file apps/ts/utf8.slop --prove \
  --replace 'b<194' 'b<193'
```

The edit allows overlong encodings. For example, the bytes `193, 129` would decode as `A`, which takes just one byte. The two-byte contract requires a value of at least 128, so the proof fails.

## What the build checks

Running `make build/sts` replays the [listed proofs](modules.json) for the reader and the [position calculations](positions.slop). It checks 399 obligations across 31 functions. Every public function in those two files accepts every value of its input types. Slop checks the private helpers’ preconditions at each call.

To see which files the proofs cover without building the parser, run this command from the repository root.

```sh
./slop check apps/sts.slop --root . --no-verify --module-proofs apps/ts/modules.json --json
```

The report says `"verification":"partial"`. In `modules`, the reader and position calculations have `"verification":"source"`. The other 13 files, including the parser and binder, have `"verification":"disabled"`. The C compiler and runtime remain trusted.

The build drops [64 overflow checks](../../design/verification.md#in-a-partly-verified-program) that these proofs make redundant. That makes no measurable difference to parsing.

The [build script](../../tools/ts/compile.py) uses Slop's [module checker](../../design/verification.md#check-selected-libraries) to compare each library with the generated C in the application. Omitting either proof stops the build. The script checks the inputs again after linking and keeps the previous executable if a check fails. Use `make build/sts` to give the parser the higher recursion limit it needs for deeply nested TypeScript.

## Where a line ends

The scanner’s `line_end` calls [`first_break`](utf8.slop). It stops before the first carriage return, line feed, line separator (U+2028) or paragraph separator (U+2029). In a CRLF pair it stops at the CR. If there is no break it returns the input length. An offset already past the end stays where it is.

The loop proves that no byte it passes starts a line break. Each step leaves fewer bytes to check. The same saved proof covers this loop and the character reader.

```sh
./slop focus first_break --file apps/ts/utf8.slop --prove \
  --replace '!line_break(s,i)' 'at(s,i)!=10'
```

That edit makes the loop stop only at a line feed. A single carriage return (byte 13) shows why the loop invariant fails. The edited loop would walk right past it.

## What the scanner skips

The scanner calls [`skip_trivia`](utf8.slop) to skip whitespace, comments, a leading `#!` line and merge conflicts. Each step either stops or moves to the end of one of those pieces. For example, a block comment ends just after the first `*/` following its opening `/*`. An unfinished comment runs to the end of the file. The loop proves that each step takes it closer to the end. A byte it leaves for the next token can still be a syntax error.

Try leaving the last slash behind.

```sh
./slop focus after_one --file apps/ts/utf8.slop --prove \
  --replace 'j+2 else j' 'j+1 else j'
```

On `/**/` the edit returns offset 3. The closing slash is still there. The contract requires offset 4.

Merge markers follow the pinned TypeScript version’s rule for the start of a line. That rule checks the preceding byte, then the character ending two bytes before the marker. A U+2028 or U+2029 immediately before the marker passes neither check, even though it ends a line comment.

## Where the parser finds text and children

A node’s last word tells the [parser](state.slop) where to find its text. An even word holds a byte offset in 32 bits and a length in 31 bits. The [position helpers](positions.slop) prove that unpacking the word recovers both ends of the original span. If either number is too large, the parser copies the bytes to the same string table it uses for escaped text. An odd word holds the table index.

For example, a three-byte name at offset 4,294,967,296 used to look like four bytes at offset zero. A [Linux test](../../tools/test_ts_positions.py) reads names on both sides of that boundary and at the boundary itself.

Each node takes eight words and each list takes five. The helpers check that a field belongs to its own record and that a child belongs to the requested range. For a bad index, they return the storage length so the runtime rejects the access. The proof covers these calculations. The parser still has to supply the right storage and record information.

You can replay the [saved proof](positions.proof) without a solver on a 64-bit target.

```sh
./slop certify apps/ts/positions.slop --library raw_tag --recheck apps/ts/positions.proof
```

With Z3 installed, try rewriting the subtraction in the bounds check as an addition.

```sh
./slop focus child_index --file apps/ts/positions.slop --prove \
  --replace 'count>words-first' 'first+count>words'
```

If `first` is 1 and `count` is the largest machine word, the sum overflows before the comparison. The original code checks `first<=words` before subtracting.

On 64-bit Linux, `make check-ts-positions` takes this one step further. It builds the [position helpers](positions.slop) as a separate library and [checks the linked instructions](../../design/verification.md#checking-division-by-five) for every input, without Z3. On ARM64, this needs GCC. The full `sts` executable still relies on the C compiler.

## Check it

`make check-ts` checks every Unicode scalar value, every truncated prefix of its encoding and [262,144 cases at byte boundaries](../../tools/test_ts_reader.py). It checks the first line break at 456,971 starting positions and tests where the scanner resumes after comments and merge markers. It compares seven small files with recorded TypeScript trees and three of those files with recorded graphs. It also parses and binds 300 damaged files and tries one that nests too deeply. It runs offline.

To run a full check, use `make check-ts-utf8` on a 64-bit host with Go 1.21 or later and cgo enabled. It [compares the compiled reader](../../tools/ts/check_utf8.go) with Go’s `utf8.DecodeRune` across all 4,311,810,304 nonempty inputs of one to four bytes. The scanner’s end sentinel has its own test.

To compare whole directories, you need Node, the TypeScript source at the commit above and the `typescript@7.1.0-beta` npm package.

```sh
TS_API=path/to/node_modules/typescript python3 -I tools/ts/compare.py build/sts path/to/TypeScript/tsc/testdata/tests/cases --show 3
```

The [comparison tool](../../tools/ts/compare.py) requires exactly one complete row from each program for every file. If a row is missing, duplicated or malformed, it stops before reporting a match count. The [TypeScript reference tool](../../tools/ts/oracle.mjs) lets Node finish writing all rows before exiting. On Linux with Node installed, `make check-ts` includes an [offline test](../../tools/test_ts_compare.py) with a slow reader.

The comparison covers every node, text and flag, along with the code and span of every syntax error. It skips files that are not valid UTF-8 and masks the flags that TypeScript's binder adds. Add `--bind` to compare those flags too, along with binding errors and the symbol of each named declaration.

The npm package does not expose scopes or the control flow graph. To compare them, build [graph.go](../../tools/ts/graph.go) inside the TypeScript checkout, where it can call TypeScript's own binder. This needs Go.

```sh
mkdir -p path/to/TypeScript/tsc/cmd/graph
cp tools/ts/graph.go path/to/TypeScript/tsc/cmd/graph/main.go
(cd path/to/TypeScript/tsc && GOWORK=off go build -o cmd/graph/graph ./cmd/graph)
TS_GRAPH=path/to/TypeScript/tsc/cmd/graph/graph python3 -I tools/ts/compare.py build/sts path/to/TypeScript/tsc/testdata/tests/cases --graph
```

On December 21, 2026, all 12,966 readable test files in that directory matched in all three comparisons. So did 352 library declaration files and other TypeScript sources, and 4,104 test files with random damage. In four of those files, TypeScript's checker had already changed some symbols, so `--bind` skips their symbols. `--graph` includes them.

On the 352 files (10.2 MB), `sts` parsed in 68 to 74 ms and bound in 68 to 73 ms over five runs on one machine. TypeScript's Go code took 50 to 55 ms to parse and 24 to 28 ms to bind the same files, with its garbage collector free to use other cores. The JavaScript parser in TypeScript 6.0.3 took about 240 ms on its first pass in Node and about 135 ms once warm, with JSDoc parsing off. TypeScript 6 builds a different tree, so treat that comparison as a rough guide.

## How it fits together

| File | What it holds |
| --- | --- |
| [utf8.slop](utf8.slop) | [Characters](#what-the-reader-proves), [line breaks](#where-a-line-ends) and [what the scanner skips](#what-the-scanner-skips) |
| [scanner.slop](scanner.slop) | Tokens, escapes, numbers, JSX text and the errors found while scanning |
| [positions.slop](positions.slop) | [Text spans, node fields, lists and child indices](#where-the-parser-finds-text-and-children) |
| [state.slop](state.slop) | The current token, lookahead, nodes and lists |
| [parser.slop](parser.slop) | The grammar and error recovery |
| [binder.slop](binder.slop) | Scopes, symbols, control flow and the rules of strict mode |
| [graph.slop](graph.slop) | The text that `sts graph` prints |
| `kinds.slop`, `codes.slop`, `flags.slop`, `symbols.slop`, `flows.slop`, `tables.slop` | Numbers and tables generated by [names.py](../../tools/ts/names.py) from the TypeScript source |

The tree lives in a few growable `Words` handles. A node is a number that points to eight words: kind, start, end, flags, first child, child count, one extra number and the text. Children stay in the order TypeScript visits them. Zero means an optional child is absent, and a value of at least 2³² names a list.

The binder keeps those node numbers and adds its own handles beside the tree. Symbols, scopes and flow nodes are numbers too. The comment at the top of [binder.slop](binder.slop) lists what each one holds.

The parser predates [stored functions](../../design/card.md#stored-functions), so lists, lookahead and context changes pick a function by number.

After using a new kind, error code or flag of any sort, regenerate the tables and imports.

```sh
python3 -I tools/ts/names.py path/to/TypeScript path/to/node_modules/typescript
```

## What it leaves out

- JavaScript and JSON files. TypeScript reads types from JSDoc comments in JavaScript, and that parser has not been ported. The binder also leaves out JavaScript-only features such as `module.exports`.
- The contents of JSDoc comments. A node only records that it has one and whether it mentions `@deprecated`.
- The words filled into an error message (such as which token was expected) and related notes.
- Lists of referenced files and `@ts-ignore` comments, though a malformed `/// <reference>` is still reported.
- Errors inside a regular expression. TypeScript reports those later.
- Very deep nesting. About 1,000 nested parentheses fit in a default 8 MB stack. Beyond that, `sts` stops with a message. Long chains of operators such as `a + b + c` do not count as nesting while binding.

The port is based on TypeScript, which Microsoft publishes under the [Apache License 2.0](LICENSE-TypeScript.txt). See the [third-party notices](../../THIRD_PARTY_NOTICES.md#typescript).
