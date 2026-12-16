# The Slop v4 bootstrap bridge

The [checksum](v4.sha256) covers both [`v4.slop`](v4.slop) and [`v4_types.slop`](v4_types.slop). These frozen sources stay outside `compiler/*.slop` to avoid compiling or counting them twice. The first file is based on [`d2a9950`](https://github.com/callmemorgan/sloplang/commit/d2a9950700512314c6deb8bd47dc56afd1d28c87) plus [`v4.patch`](v4.patch). The second file supports one concrete instantiation per one-parameter union, enough to compile Slop's own `Option[NodeId]`.

A fresh checkout uses the [Python and Lark seed](../compiler.py) to translate both sources together. An older compatible binary first builds `v4.slop` with a placeholder that checks the tree root. This makes the new compiler operations available so that the intermediate compiler can build both files together. A current compiler skips the bridge entirely.

The [normal build](../README.md#self-hosting) needs no Git, `patch` or downloaded binary. To reproduce the first file and verify both for review, use a checkout with Git history and run these commands from the repository root.

```sh
set -eu
tmp=$(mktemp -d)
base=d2a9950700512314c6deb8bd47dc56afd1d28c87
for file in tokenizer parser check compile emit sums; do
    git show "$base:compiler/$file.slop"
done > "$tmp/compiler.slop"
patch -s "$tmp/compiler.slop" < bootstrap/bridge/v4.patch
cmp "$tmp/compiler.slop" bootstrap/bridge/v4.slop
sha256sum -c bootstrap/bridge/v4.sha256
rm "$tmp/compiler.slop"
rmdir "$tmp"
```

Use `shasum -a 256 -c bootstrap/bridge/v4.sha256` if your system lacks `sha256sum`.

## Changing the bridge

- Keep the [runtime headers](../compiler_runtime.h) compatible. Declare new primitives in a compiler generation before relying on them in the next.
- Replace the snapshot deliberately when the syntax or runtime interface requires it. Keep the source revision, patch, digest and reproduction instructions together.
- Test a clean bootstrap and an upgrade without Python in separate trees. Compare the two `build/stage3.c` files. The [upgrade test](../test_compiler.py) also checks that a failed native build leaves the installed compiler intact.
