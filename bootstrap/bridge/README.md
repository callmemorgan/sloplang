# Historical v4 bootstrap bridge

The [checksum](v4.sha256) covers both [`v4.slop`](v4.slop) and [`v4_types.slop`](v4_types.slop). These frozen sources stay outside `compiler/*.slop` to avoid compiling or counting them twice. The first file is based on [`d2a9950`](https://github.com/callmemorgan/sloplang/commit/d2a9950700512314c6deb8bd47dc56afd1d28c87) plus [`v4.patch`](v4.patch). The second file supports one concrete instantiation per one-parameter union, enough to compile Slop's own `Option[NodeId]`.

The native build now starts from [generated C](../snapshot/README.md). The [Python and Lark seed](../compiler.py) still translates both bridge sources together for a regression test. The [intermediate build](../snapshot/README.md#reproducing-the-transition-from-the-previous-compiler) uses the archived C host and scans declarations in source order. It then compiles the entire current compiler, including the typed tables. The test compares its generated C with the native build.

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

The bridge is a frozen compatibility fixture. Use [the snapshot procedure](../snapshot/README.md) when updating the native build.
