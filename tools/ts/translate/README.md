# Go to Slop

This tool turns a Go program into one Slop file. We wrote it to port the TypeScript 7.1 compiler, which is written in Go. It translates the whole `tsc` command: reading `tsconfig.json`, finding modules, checking types and writing JavaScript, declarations and source maps.

The Slop it writes is a build product, so it is not in this repository. The `tsc` command comes to about 250,000 lines.

## Build tsc

You need Go 1.27 or later, a C compiler and a TypeScript checkout at commit [`3e9236361fa9`](https://github.com/microsoft/TypeScript/tree/3e9236361fa97a9e6c685f4833ac457ae2d8c50a). The script copies [a small `main`](../cmd/one/main.go) into the checkout.

```sh
make
python3 tools/ts/translate.py path/to/TypeScript/tsc one -o build/tsc
ulimit -s unlimited
TS_LIBS=path/to/TypeScript/tsc/internal/bundled/libs build/tsc -p path/to/project
```

The first run takes a few minutes, most of it in the C compiler. Add `--cflags=-O0` for a quick build that runs much slower. The heap has a fixed size and the operating system only commits the pages that get used. Pass `--heap 2147483648` for a large project. That is 16 GB of address space.

The script uses Clang when it is installed, because programs built with GCC ran about a third slower in our tests. For a faster `tsc`, add `--profile path/to/project`. The script then builds a version that counts how often each part of the code is used, runs it on that project and builds again with those counts. This takes about three times as long and needs `llvm-profdata`.

## Compare it with Go

Build the same command with Go, then run both on projects, files or a list of paths.

```sh
(cd path/to/TypeScript/tsc && GOWORK=off go build -o ~/gotsc ./cmd/one)
python3 tools/ts/compare_tsc.py ~/gotsc build/tsc path/to/TypeScript/tsc/internal/bundled/libs --emit path/to/project
```

The [comparison](../compare_tsc.py) requires the same exit status, the same printed text and the same bytes in every output file.

To compare `tsc -b` or an `incremental` project, name a file to edit. The [build comparison](../compare_build.py) copies the project for each compiler and runs a series of builds. Between builds it adds a comment, an export or an error to that file, then puts the original text back. After every build, both compilers must print the same text and leave the same files, including `.tsbuildinfo`.

```sh
python3 tools/ts/compare_build.py ~/gotsc build/tsc path/to/TypeScript/tsc/internal/bundled/libs path/to/project --edit src/file.ts
```

## Results

On December 22, 2026 we ran the Go and Slop builds on the same inputs and compared the results.

| Input | Runs | Result |
| --- | --- | --- |
| TypeScript's own test files, writing output | 12,976 | All the same: 56,993 errors and 38,735 output files |
| [T3 Code](https://github.com/pingdotgg/t3code/tree/22589b5c3920f0b10d138189f71d10343361aee2), writing output | 40 projects | All the same: 10 errors and 13,805 output files |
| T3 Code, checking types only | 40 projects | All the same: 10 errors |
| T3 Code with `incremental`, writing output | 40 projects | All the same: 10 errors and 13,845 output files |
| Effect with `tsc -b`, editing a file between builds | 13 builds of 53 projects | All the same |
| T3 Code's server with `incremental`, editing a file between checks | 8 checks | All the same |

The test files include JavaScript input, JSX and decorators. T3 Code reports the same 10 errors under Go's build, so they are not caused by the translation.

Slop is slower and uses more memory. These numbers come from single type-checking runs on one Linux x86-64 machine, one project at a time. Both Slop builds use Clang. The "With a profile" column comes from a `--profile` build that first ran on T3 Code's `packages/client-runtime`. Peak memory was measured in a separate run and is about the same for both Slop builds.

| T3 Code project | Go time | Slop time | With a profile | Go memory | Slop memory |
| --- | --- | --- | --- | --- | --- |
| `apps/server` | 13.3 s | 21.9 s | 19.3 s | 4.4 GB | 5.5 GB |
| `apps/web` | 8.2 s | 13.4 s | 11.7 s | 2.4 GB | 3.3 GB |
| All 40, one after another | 68.1 s | 113.2 s | 98.3 s | | |

Both builds check types on one thread, though Go's garbage collector still uses other cores. TypeScript normally checks across several threads, which these times do not include.

[Effect](https://github.com/Effect-TS/effect) has 53 projects that refer to each other, and T3 Code keeps a copy of it. We timed `tsc -b` on that copy.

| Effect build | Go time | Slop time | With a profile |
| --- | --- | --- | --- |
| First build | 5.6 s | 15.0 s | 13.9 s |
| Nothing changed | 0.6 s | 3.2 s | 2.8 s |
| `--clean` | 0.02 s | 7.3 s | 7.4 s |

An unchanged build spends most of its time reading, parsing and hashing files, which is where Slop is furthest behind. Cleaning is slow because Slop has no way to delete a file yet. It starts `/bin/rm` once for each of about 5,900 files.

## How it works

The translator loads the program with Go's own parser and type checker, starts at `main` and follows every call. It includes the parts of the standard library that the program reaches. Each generic function becomes one Slop function per set of types.

- **Memory.** Go values live in one array of machine words and a pointer is a position in it. [runtime.slop](runtime.slop) has the maps, slices and text.
- **Stack.** Go's compiler reports which variables, short lists and functions never outlive the call that made them. Those go into frames that are reused. Nothing else is freed except the old tables of a growing map, so a long run uses more memory than it does in Go.
- **Numbers.** Go's `int` stops the program on overflow instead of wrapping. The other integer types wrap as they do in Go.
- **Threads.** Everything runs on one thread. A `go` statement runs its call at once. Channels can only be closed and waited for, and a wait that could never end stops the program. Sending or `select` is reported as a problem.

Anything it cannot translate is printed as a problem, with the chain of calls that leads there. That function stops the program if it is ever called.

The [overlay](overlay) replaces Go code that depends on Go's runtime. Its files follow the import paths. A declaration there replaces the one with the same name, and a file named `replace` drops the original package. For example, Go reads JSON through reflection, so the overlay has a decoder that knows the types TypeScript uses.

## Check it

`make check-ts` translates [two programs](testdata) that cover the language and library, then compares their output with Go's. It skips them without Go 1.27.

## What it leaves out

- The generated code is built with `--no-verify`. The comparisons above are the evidence that it is right.
- Watch mode and the language server.
- Checks for nil pointers. Where Go would panic, a read through nil gives an arbitrary value. A correct program never notices.
- Translated messages, content mappers and profiling.
- Calling `os.Exit` anywhere but in `main`. Elsewhere it stops with exit status 2.
