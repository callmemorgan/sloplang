# Building from generated C

[`slopc.c`](slopc.c) is a complete C translation of the Slop compiler. It includes the headers and driver in [`bootstrap/`](../). Keep those files together. The [manifest](manifest.sha256) records their exact bytes. The [Makefile](../../Makefile) determines the file list independently and checks it before compiling the seed.

From the repository root, run `make bootstrap` to rebuild from that seed or `make verify-seed` to check that it emits exactly the same C from the current Slop sources. A source edit can legitimately change the output, so `make check` compares the last two live generations and leaves the snapshot alone.

## Updating the snapshot

Start with a trusted compatible compiler. Run these commands when you want to change the tracked snapshot.

```sh
make refresh-seed SLOPC=/path/to/trusted/slopc
make verify-seed
make check
```

The first command builds two live generations and compares their output before replacing the snapshot and manifest. Review the Slop source, generated C, runtime changes and hashes together. The checksum detects drift. Reproducing the C checks consistency. Neither check authenticates a checkout or proves compiler correctness.

## Reproducing the transition from the previous compiler

You can regenerate this release without executing the checked-in snapshot or running Python. Use a trusted `slopc` from [`f9d9ee0`](https://github.com/callmemorgan/sloplang/commit/f9d9ee04b8ca87b0934c2bfbe85b4d3434f2e0cb).

```sh
make build/previous SLOPC=/path/to/f9d9ee0
make refresh-seed SLOPC=build/previous
make verify-seed
```

The previous compiler can build the vector implementation. The only source it cannot yet read is [`compiler/templates.slop`](../../compiler/templates.slop), which uses a vector itself. The intermediate build leaves out that file and uses the former C table. Its Slop code now understands `Vec[T]`, so it can build the complete compiler with the typed table.

To compare before changing any files under `bootstrap/`, run these commands after `make build/previous`.

```sh
make build/compiler.slop
build/previous --compiler < build/compiler.slop > build/from-previous.c
cmp build/from-previous.c bootstrap/snapshot/slopc.c
```
