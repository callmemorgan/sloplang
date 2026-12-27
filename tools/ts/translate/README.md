# Go to Slop

This tool turns a Go program into one Slop file. We wrote it to port the TypeScript 7.1 compiler, which is written in Go. It translates the whole `tsc` command: reading `tsconfig.json`, finding modules, checking types and writing JavaScript, declarations and source maps. It also translates [esbuild](https://esbuild.github.io), a bundler that joins the modules of an app into a few JavaScript files.

The Slop it writes is a build product, so it is not in this repository. The `tsc` command comes to about 270,000 lines and esbuild to about 128,000.

## Build tsc

You need Go 1.27 or later, a 64-bit Slop compiler, Python 3, a C compiler and a TypeScript checkout at commit [`3e9236361fa9`](https://github.com/microsoft/TypeScript/tree/3e9236361fa97a9e6c685f4833ac457ae2d8c50a). The script copies [a small `main`](../cmd/one/main.go) into the checkout.

```sh
make
python3 tools/ts/translate.py path/to/TypeScript/tsc one -o build/tsc
ulimit -s unlimited
TS_LIBS=path/to/TypeScript/tsc/internal/bundled/libs build/tsc -p path/to/project
```

The first run takes a few minutes, most of it in the C compiler. Add `--cflags=-O0` for a quick build that runs much slower.

For `tsc`, the script also makes the checker do less work. It applies [a patch](../patches/checker.patch) to a temporary copy of the source, so your checkout keeps the original. The errors and output files stay the same, but `--extendedDiagnostics` counts fewer symbols and types. Add `--unpatched` to translate the checker as it is.

Some of these shortcuts once printed wrong errors, though only on unusual programs. If you change the patch, compare those programs too:

```sh
python3 tools/ts/compare_tsc.py ~/gotsc build/tsc path/to/TypeScript/tsc/internal/bundled/libs \
  --option=--strict --option=--noEmit --option=--skipLibCheck --option=--experimentalDecorators \
  --option=--target --option=esnext --option=--jsx --option=preserve tools/ts/testdata/shortcuts/*
```

The heap has a fixed size. If the program reports `translated heap exhausted`, rebuild it with a larger `--heap` value, counted in eight-byte words. The default reserves 4 GiB of address space for the heap, and `--heap 2080374784` gives a large project 15.5 GiB. Use `--stack` to set a separate limit for translated stack frames, also in eight-byte words. Its default is 512 MiB. Programs run fastest when the two add up to 2,147,483,648 words or fewer, because a processor can then check an index with a shorter instruction. On 64-bit Linux, the heap sits [at a fixed address](../../../bootstrap/README.md#storage-and-borrowing). With `--stack 0`, all variables go on the heap.

The script uses Clang when it is installed, because programs built with GCC ran about a third slower in our tests. For a faster `tsc`, add `--profile path/to/project`. The script then builds a version that counts how often each part of the code is used, runs it on that project with `--singleThreaded` and builds again with those counts. This takes about three times as long and needs `llvm-profdata`.

## Time it

[`race.py`](../race.py) times any number of compilers on the same projects. It takes turns between them, prints the middle, fastest and slowest time of each and fails if their errors differ.

```sh
python3 tools/ts/race.py --memory --option=--noEmit \
  --tool "go=TS_LIBS=/path/to/libs $HOME/gotsc" \
  --tool "slop=TS_LIBS=/path/to/libs build/tsc" path/to/project
```

## Check again after an edit

`tsc` can keep its work for the next run. Set `TS_STATE` to a folder and check the same project twice.

```sh
TS_STATE=~/.cache/slop-tsc TS_LIBS=path/to/TypeScript/tsc/internal/bundled/libs build/tsc -p path/to/project --noEmit
```

The first run prints the errors, then saves the loaded project in that folder. The next one asks the disk everything the first one asked: which files are there, what they hold and what each folder lists. What happens next depends on the answers.

- **Nothing is different.** It prints the saved errors.
- **Source files were changed or added.** It reads those files and compares what other files can see of them, name by name. It follows a changed name to the files that use it. When a function accepts more types, some simple calls don't need another check. Adding a plain comment at the end of a file can leave the whole check unchanged.
- **Anything else has changed**, such as a setting or a deleted file. It checks everything as usual and saves the result.

**For a final check, unset `TS_STATE` and pass `--checkers 4`** to match how Go splits up the work. Of the [18 cases that differed from Go before M65](../../../design/roadmap.md#known-differences-from-go), 9 still differ in the same tests. Eight change only the message and one misses a possibly null loop variable. Fresh checks with matching checker counts agreed in all 18 cases.

If a file changes while `tsc` runs, the next run notices. If the saved files are damaged, `tsc` starts from scratch.

We counted instructions on T3 Code. The first number is for all processes together, in billions. The second is for the longest chain of work, which decides how long you wait if enough processors are free.

| Run | `apps/server` | In a row | `apps/web` | In a row |
| --- | ---: | ---: | ---: | ---: |
| Without `TS_STATE` ([M54](../../../design/roadmap.md#m54-skip-more-checking-work)) | 252 | 38 | 264 | 32 |
| First run (saves the project) | 272 | 40 | 280 | 35 |
| Nothing changed | 0.01 | 0.01 | 0.01 | 0.01 |
| A change inside one function | 1.4 | 1.2 | 1.8 | 1.5 |
| A new export | 2.0 | 1.7 | 2.1 | 1.8 |
| A field added to `ServerConfig` or a wider parameter type in `isWindowsPlatform` | 193 | 39 | 18 | 15 |

Fresh runs of Go take 394 and 262 billion instructions in all, and fresh runs of ts-rattle take 51 and 38. On the web app, Go uses fewer instructions than `tsc` built with Slop, where eight copies each work out some of the same types.

The [last two changes](../../../design/roadmap.md#m62-follow-a-changed-type) reached 1,012 files on the server and 12 in the web app when we measured them. With [M65](../../../design/roadmap.md#m65-reuse-work-when-checking-an-edit), letting that parameter accept more types or undoing the edit checks just 4 files. Changing a widely used type can still take as much work as a full check, and checking whether Go could drop an error can take even longer.

This only works for projects that check types without writing files. `tsc` saves nothing for a project with `references`, `composite`, `incremental` or `declaration`, one without source files or one on a network drive. It also saves nothing when it detects that an error could depend on the order of checking, for example when types refer to each other in a circle. One kind of change goes unnoticed: a program that writes to a file on `tmpfs` through `mmap`, because Linux doesn't update the file's timestamp.

The folder holds up to 64 projects or 8 GB, at up to about 1.5 GB each. The ones you haven't checked for the longest time are removed first. Only you can read the folder, and deleting it is safe.

To see how many files a run checked, set `SLOP_STATE_WHY` to 1. With 2, it also says why.

### Undo a change to a widely used type

When a single edit makes `tsc` check many files, it can keep both the previous results and the new ones. If you undo the edit, `tsc` verifies that every source file matches the earlier version and that all other inputs still match. When everything matches, it reports the earlier errors without checking types again. The version you just left stays saved for redo. Only one previous version is kept. Any new edit in a caller still needs its own check.

On T3 Code's server, we added three different optional fields to `ServerConfig`, one at a time. Each new field still required checking 1,012 of 4,474 files. Both undo and redo checked zero files. The machine was busy during testing. All times are medians from the same runs.

| Change | Slop with `TS_STATE` | Fresh ts-rattle |
| --- | ---: | ---: |
| Add a new field | 6.49 s | 3.05 s |
| Undo | 0.10 s | 3.14 s |
| Redo | 0.11 s | 3.20 s |

To measure the first edit, undo, and redo separately, pass `--redo` to [time_edits.py](../time_edits.py). Each round uses a different name for the new field.

## Compare it with Go

Build the same command with Go, then run both on projects, files or a list of paths.

```sh
(cd path/to/TypeScript/tsc && GOWORK=off go build -o ~/gotsc ./cmd/one)
python3 tools/ts/compare_tsc.py ~/gotsc build/tsc path/to/TypeScript/tsc/internal/bundled/libs --emit path/to/project
```

The [comparison](../compare_tsc.py) requires the same exit status, the same bytes on stdout and stderr separately, and the same bytes and permissions in every output file.

To compare `tsc -b` or an `incremental` project, name a file to edit. The [build comparison](../compare_build.py) copies the project for each compiler and runs a series of builds. Between builds it adds a comment, an export or an error to that file, then puts the original text back. After every build, both compilers must print the same text and leave the same files, including `.tsbuildinfo`.

```sh
python3 tools/ts/compare_build.py ~/gotsc build/tsc path/to/TypeScript/tsc/internal/bundled/libs path/to/project --edit src/file.ts
```

In a few programs, Go's own errors change with the number of checkers. Slop has to match Go's default output on any number of processors. This script checks that on nine projects like these:

```sh
python3 tools/ts/compare_shares.py ~/gotsc build/tsc path/to/TypeScript/tsc/internal/bundled/libs
```

It needs a computer with at least eight processors. The [known differences](../../../design/roadmap.md#known-differences-from-go) include a possibly null loop variable and the order of union members. Pass `--checkers 4` to match how Go splits the files across checkers.

To test `TS_STATE`, make [random edits](../random_edits.py) to a copy of a project and compare each check with a fresh Go check. [`repeat_cases.py`](../repeat_cases.py) does the same for small projects where an old error could easily stick around.

```sh
python3 tools/ts/random_edits.py ~/gotsc build/tsc path/to/TypeScript/tsc/internal/bundled/libs tools/ts/testdata/repeat
python3 tools/ts/repeat_cases.py ~/gotsc build/tsc path/to/TypeScript/tsc/internal/bundled/libs
```

## Build and compare esbuild

Get the source of esbuild 0.28.2, for example with `go mod download`. The folder must be one you can write to.

```sh
python3 tools/ts/translate.py path/to/esbuild bundle -o build/esbuild
build/esbuild app.ts --bundle --minify --outdir=out
(cd path/to/esbuild && GOWORK=off go build -o ~/goesbuild ./cmd/bundle)
python3 tools/ts/compare_bundle.py ~/goesbuild build/esbuild --option=--bundle --option=--log-limit=0 app.ts
```

It takes esbuild's usual command-line options. The [bundle comparison](../compare_bundle.py) runs both builds on each entry point. It requires the same exit status, messages, output files and file permissions. Messages can come in any order because Go reads files on several threads and its own order changes between runs.

## Results

On December 23, 2026, we ran the Go and Slop builds on the same inputs and compared the results.

| Input | Runs | Result |
| --- | --- | --- |
| TypeScript's own test files, writing output | 12,976 | All the same: 56,993 errors and 38,735 output files |
| [T3 Code](https://github.com/pingdotgg/t3code/tree/22589b5c3920f0b10d138189f71d10343361aee2), writing output | 40 projects | All the same: 10 errors and 13,805 output files |
| T3 Code, checking types only | 40 projects | All the same: 10 errors |
| T3 Code with `incremental`, writing output | 40 projects | All the same: 10 errors and 13,845 output files |
| Effect with `tsc -b`, editing a file between builds | 13 builds of 53 projects | All the same |
| T3 Code's server with `incremental`, editing a file between checks | 8 checks | All the same |

The test files include JavaScript input, JSX and decorators. T3 Code reports the same 10 errors under Go's build, so they are not caused by the translation.

The test files were compared several times: with and without declaration files, and with `--singleThreaded`.

These are the middle times of three or five type-checking runs on December 23, 2026, on a quiet Linux x86-64 machine with 24 hardware threads, measured with [`race.py`](../race.py). Both compilers use four checkers unless the row says otherwise. Both Slop builds use Clang. The profile comes from a `--profile` build that first ran on T3 Code's `packages/client-runtime`. Memory shared between copies counts once.

| Build | `apps/server` | Memory | `apps/web` | Memory |
| --- | --- | --- | --- | --- |
| Go | 7.2 s | 6.8 GB | 4.2 s | 4.1 GB |
| Go, `--singleThreaded` | 13.7 s | 4.7 GB | 8.2 s | 2.6 GB |
| Slop | 7.6 s | 6.2 GB | 4.9 s | 4.9 GB |
| Slop, `--singleThreaded` | 12.7 s | 4.5 GB | 7.7 s | 2.8 GB |
| Slop with a profile | 6.1 s | 6.2 GB | 4.1 s | 4.9 GB |
| Slop with a profile, `--singleThreaded` | 10.1 s | 4.5 GB | 6.1 s | 2.8 GB |

These times are from before [M55 and M59](../../../design/roadmap.md#m59-share-the-checking-evenly). Back then, only checking ran in copies. There were four of them and they didn't finish at the same time. Slop still read and bound every file on one core. We'll measure again when the test computer is quiet.

With a profile, Slop is faster than Go on the server and about as fast on the web app. Without one, it's a little slower with four checkers and a little faster with one. It also uses about half of Go's processor time, partly because Go's garbage collector runs on the other threads. Slop never collects garbage. Checking all 40 projects one after another takes 43.4 seconds without a profile, 34.2 with one and 39.7 with Go.

We also timed two compilers that aren't written in Go: [ts-rattle](https://github.com/pingdotgg/ts-rattle/tree/7816fdb), which we built from source, and the npm package `tsc-rs` 0.9.0. These are the middle times of nine runs on the same machine.

| Build | `apps/server` | Memory | `apps/web` | Memory |
| --- | --- | --- | --- | --- |
| ts-rattle | 1.60 s | 2.4 GB | 0.98 s | 1.6 GB |
| ts-rattle, `--fast` | 1.90 s | 2.6 GB | 1.15 s | 1.7 GB |
| ts-rattle, `--singleThreaded` | 3.33 s | 1.6 GB | 2.09 s | 1.1 GB |
| tsc-rs | 1.66 s | 2.4 GB | 0.96 s | 1.6 GB |
| tsc-rs, `--fast` | 1.88 s | 2.4 GB | 1.20 s | 1.7 GB |
| tsc-rs, `--singleThreaded` | 3.44 s | 1.6 GB | 2.37 s | 1.1 GB |

Both report two errors in T3 Code's `packages/client-runtime` where Go and Slop report none. They match Go on the other 39 projects.

[Effect](https://github.com/Effect-TS/effect) has 53 projects that refer to each other, and T3 Code keeps a copy of it. We timed `tsc -b` on that copy, with `--singleThreaded` for Go. By default Go builds several projects at once and takes 2.7 seconds for the first build and 0.2 when nothing has changed. These projects write declaration files, so Slop checks them in one process. We measured these times on December 22, before M56 to M58 made `tsc` faster.

| Effect build | Go time | Slop time | With a profile |
| --- | --- | --- | --- |
| First build | 5.6 s | 14.2 s | 13.2 s |
| Nothing changed | 0.6 s | 2.9 s | 2.6 s |
| `--clean` | 0.02 s | 7.4 s | 7.3 s |

An unchanged build spends most of its time reading, parsing and hashing files, which is where Slop is furthest behind. Cleaning is slow because Slop has no way to delete a file yet. It starts `/bin/rm` once for each of about 5,900 files.

### Bundling

On December 23, 2026, we also ran both builds of esbuild on these inputs.

| Input | Runs | Result |
| --- | --- | --- |
| Code snippets from esbuild's tests, with three sets of options | 26,349 | All the same |
| Projects from esbuild's bundler tests, with three sets of options | 4,809 | All the same but one project, explained below |
| Some of TypeScript's test files, minified | 1,500 | All the same |
| T3 Code's server: two entry points with code splitting | 1 | The same: 1,243 files, 114 MB |
| T3 Code's web app | 1 | The same: 1,717 files, 183 MB |

The one project that differs has stylesheets that import each other in a circle. Which file the warning names depends on the order Go's threads finish in. Go usually names one file and sometimes another. Slop always names the second.

T3 Code's bundles are minified and have source maps. They leave out Tailwind and the imports that end in `?url` or `?worker`, which T3 Code's own build handles with plugins. T3 Code itself uses a different bundler, so this shows that the two builds of esbuild agree. It does not replace T3 Code's build. The server bundle that Slop made starts under Node and prints its help.

These times are from December 22 too.

| T3 Code bundle | Go time | Slop time | Go processor time | Slop processor time | Go memory | Slop memory |
| --- | --- | --- | --- | --- | --- | --- |
| Server | 0.6 s | 6.1 s | 6.7 s | 5.8 s | 1.8 GB | 3.5 GB |
| Web app | 1.1 s | 9.3 s | 10.1 s | 8.9 s | 2.8 GB | 5.8 GB |

Each number is the middle of three runs. Go finishes about nine times sooner because it uses many threads. Counting the work of all threads, Slop uses slightly less processor time.

## How it works

The translator loads the program with Go's own parser and type checker, starts at `main` and follows every call. It includes the parts of the standard library that the program reaches. Each generic function becomes one Slop function per set of types.

- **Memory.** Go values live in one array of machine words and a pointer is a position in it. [runtime.slop](runtime.slop) has the maps, slices and text.
- **Stack.** Go's compiler reports which variables, short lists and functions never outlive the call that made them. Those go into frames that are reused. Nothing else is freed except the old tables of a growing map, so a long run uses more memory than it does in Go. Some cases are easy to miss. Each of these allocates new memory for an array every time it runs: an array literal, a call that returns an array, reading one from a map, building a struct that holds one and passing that struct to a function or reading it whole in some other way.
- **Recursion.** Every call that could recurse compares the stack pointer with [one limit](../../../bootstrap/README.md#runtime-checks). The build fails if a C stack frame is too big for that check.
- **Bytes.** Slices and arrays of bytes hold eight bytes per word, so a pointer to a byte counts bytes instead of words. Everything else takes at least one word.
- **Arrays and structs.** Assigning one copies it, as in Go. `==`, `switch` and map keys compare what a value holds, even inside an interface.
- **Numbers.** Integers wrap on overflow as they do in Go. A `float32` is stored in 64 bits, and rounding it after every step gives the same results as Go. `math.Float32bits` works. Code that reads the bits with `*(*uint32)(unsafe.Pointer(&x))` is reported as a problem. So is unsafe code that treats a `float32` as bytes or bytes as a `float32`. If the `unsafe.Pointer` is stored in a variable first, the translator misses it and produces the wrong value. In Go, some results depend on the processor, such as `uint8(-1.5)` or the last digit of `math.Exp(0.5)`. Here they always match x86-64.
- **Order.** Calls run from left to right, as Go requires. Go leaves open whether a variable is read before or after a call in the same expression. Here everything is read from left to right, while Go's own compiler often makes the calls first. Packages start in the same order as in Go. In rare cases two packages that don't import each other start the other way round, because Go's order also depends on which values its compiler can work out itself.
- **Panics.** A panic stops the program unless a `recover` in the program's own modules asks for its exact type. The translator has to know that type, so `panic(err)` stops the program when `err` is declared as an `error`. For a panic that can be recovered, the translator finds every function it can pass through and checks for it after each call. The type has to be tested in the function that calls `recover`. A `recover` that asks for any value, or for an interface such as `error`, only catches the types that another `recover` names. Passing on a recovered value with `panic(r)` stops the program. A `recover` in a function called by a deferred function also catches the panic, whereas Go gives it `nil`.
- **Threads.** The program itself has one thread. A `go` statement runs its call at once. A channel holds any number of values, so sending never waits. Receiving from an empty channel stops the program because nothing else could fill it. `select` is reported as a problem.
- **Copies.** `tsc` still uses several cores by [starting copies of itself](../../../bootstrap/README.md#copies-of-a-program). Eight copies read, parse and bind the files [in shared memory](../../../bootstrap/README.md#build-one-result-together). The original process then goes through the files in the same order as Go with `--singleThreaded`, so it doesn't matter which copy finished first. After that, new copies check the types and send back their errors. By default there are eight, or four if `tsc` can use fewer than eight processors. If the errors could depend on that, it checks again with four copies that get the same files as Go's four checkers. Use `--checkers N` to change that or `--singleThreaded` to check everything in one process. If a copy fails, the original process does that work itself, which shows the real error. A build that writes declaration files checks in one process, because writing them needs most of the types that checking works out. Resolving the configuration and writing files run on one core.

Anything it cannot translate is printed as a problem, with the chain of calls that leads there. The program stops if it ever reaches that point. An `init` function in Go's library is left out if it would stop the program, and that is reported too.

The [overlay](overlay) replaces Go code that depends on Go's runtime. Its files follow the import paths. A declaration there replaces the one with the same name. An `init` function replaces all of the package's own, and a file named `replace` drops the original package. For example, Go reads JSON through reflection, so the overlay has a decoder that knows the types TypeScript uses.

## Check it

`make check-ts` translates [a few programs](testdata) that cover the language and library, then compares their output with Go's. It skips them without Go 1.27.

Every build replays the saved proofs for [heap and stack limits](bounds-64.proof) and [slice offsets](offsets-64.proof) against the generated C. It then drops [seven overflow checks](../../../design/verification.md#in-a-partly-verified-program) that these proofs rule out. It also checks how the runtime [passes lengths and capacities](../../../design/verification.md#slice-offsets-in-translated-programs). These checks run without Z3. Add `--keep` to save the Slop and C files beside the executable.

Run `make prove-ts-maps` with Z3 on a 64-bit build to check [heap and stack limits](../../../design/verification.md#heap-and-stack-limits), [packed bytes](../../../design/verification.md#packed-bytes-in-translated-programs), [whole-word slices](../../../design/verification.md#whole-word-slices-in-translated-programs) and the Slop map helpers, including lookup, growth, deletion, clearing and iteration. [Check a translated file](../../../docs/development.md#check-maps-in-a-translated-program) to confirm that it includes the same runtime. The checks assume a valid heap and compare keys by their stored words.

## What it leaves out

- The generated callers and the rest of the runtime use `--no-verify`. The runtime proof covers selected helpers. The comparisons above test the translated applications as a whole.
- Watch mode, the language server and esbuild's own server.
- A `goto` that jumps backward or past a `break` without a label, and reading from a channel with `range` or `v, ok := <-c`.
- Complex numbers, the length of a channel and deferred calls to `copy`, `panic` and `recover`.
- Printing a whole struct, map or array with `fmt`, or a slice of anything but bytes, `int`, text or `any`. It prints `?` and the name of the type. `println` does the same for every value that isn't a number, text or a `bool`.
- Reading input with `fmt`. `fmt.Sscan` only works for values that scan themselves, such as a `big.Int`.
- Parts of `reflect`. Most of what's missing is reported as a problem. `Value.Index` isn't: it stops the program unless the slice holds text, numbers, `bool` or `any`. For a slice of `any`, it gives the value inside instead of the interface around it.
- The reason a flag's `String` method failed on a zero value. Package `flag` prints the rest of Go's message. It also prints that message for a method that writes to stdout or stderr, but not for one that reads through a nil pointer.
- Packages inside Yarn's zip files, which esbuild can normally read. `archive/zip` only handles uncompressed files and gives Go's own error for others.
- Colors in messages. The programs never notice that they are writing to a terminal.
- Checks for nil pointers, except when slicing a pointer to an array. Where Go would panic, a read through nil gives an arbitrary value. A correct program never notices. `fmt` still prints `<nil>` for a nil pointer whose `String` method panics in Go, but only if the translator can tell that the method always reads through the pointer. Otherwise, the method runs and can print an arbitrary value.
- Checks on the function that a `range` loop calls. Go stops the program if that function goes on after the loop has ended or recovers a panic from its body.
- Deferred calls when a panic or an error such as an out-of-range index stops the program. The message for an out-of-range index can also appear before the program's last output.
- The capacity of a slice. `append` can leave more or less room than in Go. If a program appends to the same slice twice, the second item can overwrite the first in one build and not the other.
- A program's own processor-specific files. The translator picks files as Go does for `mips64le`, because Go's library has hardly any assembly for it. `runtime.GOARCH` is `mips64le` too.
- Setting up what the program doesn't use. A package variable gets its first value only if something reads it, it's called `_` or it's in the main package. `init` functions run in packages whose functions or variables the program uses, and in packages imported as `_`. Using only a type or a constant from a package isn't always enough.
- The clock. `time.Now` counts whole seconds, `time.Local` is UTC and `time.Sleep` returns immediately. `os.Stat` reports 1970 for files older than that.
- Where a call came from. `runtime.Caller` and `runtime.Callers` always report the caller as unknown. With `log.Lshortfile`, each line starts with `???:0`.
- How `os.WriteFile` changes a file. It replaces the old file with a new one. That requires write access to the folder, and any hard link keeps the old contents. The new file gets its permissions when the program exits, unless they keep the owner from reading or writing it. After a crash, only the owner can read or write it.
- The sign of a zero used as a map key. A loop over the map gives back `0` for `-0`.
- Unsafe pointers into the middle of a word, unless they point to a byte. Turning one into a pointer to an array of bytes stops the program. Writing a `uint32` or another small number through a pointer to a byte also clears the rest of that word. Each array of bytes starts on a new word, so unsafe code can't read from one row of a table into the next.
- Translated messages, content mappers and profiling.
- Calling `os.Exit` anywhere but in `main`. In another function or a deferred call, the program stops with exit status 2. That includes `log.Fatal` and the `-h` option of package `flag`. If `main` calls itself, `os.Exit` only ends the inner call.
