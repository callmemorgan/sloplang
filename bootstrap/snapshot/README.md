# Building from generated C

[`slopc.c`](slopc.c) is a complete C translation of the Slop compiler. It includes the headers and driver in [`bootstrap/`](../). Keep those files together. The [manifest](manifest.sha256) records their exact bytes, including the generated [core library header](../core.h). The [Makefile](../../Makefile) determines the file list independently and checks it before compiling the seed.

From the repository root, run `make bootstrap` to rebuild from that seed or `make verify-seed` to check that it reproduces both `slopc.c` from `compiler/*.slop` and `bootstrap/core.h` from [`std/core.slop`](../../std/core.slop). To inspect just the header, run `build/slopc --core < std/core.slop`. A source edit can legitimately change the output, so `make check` compares the last two live generations and leaves the snapshot alone.

## Updating the snapshot

Start with a trusted compatible compiler. Run these commands when you want to change the tracked snapshot.

```sh
make refresh-seed SLOPC=/path/to/trusted/slopc
make verify-seed
make check
```

A refresh builds the first live compiler with the current header, which must still compile. It uses that compiler to emit a new header and builds the second compiler against it. Both generations must agree on the compiler C and library header before the build replaces those two files and the manifest. It rolls back a failed rename, though a power cut could interrupt the three updates.

Review the Slop source, generated C, runtime changes and hashes together. The checksum detects drift. Reproducing the C checks consistency. Neither check authenticates a checkout or proves compiler correctness.

## Reproducing the transition from the previous compiler

You can regenerate this release without executing the checked-in snapshot or running Python. Use a trusted `slopc` from [`35d22dd`](https://github.com/callmemorgan/sloplang/commit/35d22dde10db28ebc61fc0d0b460c46524613e31) or [`f9d9ee0`](https://github.com/callmemorgan/sloplang/commit/f9d9ee04b8ca87b0934c2bfbe85b4d3434f2e0cb).

```sh
make build/previous SLOPC=/path/to/35d22dd
make refresh-seed SLOPC=build/previous
make verify-seed
```

First the trusted compiler builds the [Slop adapter](../legacy/lower.slop) with the live tokenizer and parser. It expands guarded blocks, shared match arms and comparisons against known `Type` and `NodeKind` constructors into the older syntax. Keep the tokenizer, parser and adapter readable by the older compiler. Comparisons between two variables in the shared subset still use named helpers.

The intermediate omits `compiler/host_*.slop` and [`compiler/templates.slop`](../../compiler/templates.slop), uses the [old C implementation](../legacy/) and scans declarations in source order with [`lookups.slop`](../legacy/lookups.slop). That compiler can build all the current sources, including the typed tables. The normal build works with the archive absent.

To compare before changing any files under `bootstrap/`, run these commands after `make build/previous`.

```sh
make build/compiler.slop
build/previous --compiler < build/compiler.slop > build/from-previous.c
cmp build/from-previous.c bootstrap/snapshot/slopc.c
```
