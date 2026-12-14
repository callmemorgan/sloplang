# The Slop v2 bootstrap bridge

[`v2.slop`](v2.slop) is a frozen intermediate compiler. It stays outside `compiler/*.slop` to avoid counting or compiling it twice. It is based on [`d2a9950`](https://github.com/callmemorgan/sloplang/commit/d2a9950700512314c6deb8bd47dc56afd1d28c87) plus [`v2.patch`](v2.patch), which adds ordinary tagged unions in compiler mode and declares the receiver, byte I/O and diagnostic primitives. Compared with v1, the only source change is the list of built-ins in the prelude. The bridge can read the new compiler, and the Python seed and both earlier Slop compilers (`d2a9950` and `de60cbf`) can read the bridge directly.

[`v2.sha256`](v2.sha256) pins the full source. The [normal build](../README.md#self-hosting) needs no Git, `patch` or downloaded binary. To reproduce the file for review, use a checkout with Git history and run these commands from the repository root.

```sh
set -eu
tmp=$(mktemp -d)
base=d2a9950700512314c6deb8bd47dc56afd1d28c87
for file in tokenizer parser check compile emit sums; do
    git show "$base:compiler/$file.slop"
done > "$tmp/compiler.slop"
patch -s "$tmp/compiler.slop" < bootstrap/bridge/v2.patch
cmp "$tmp/compiler.slop" bootstrap/bridge/v2.slop
sha256sum -c bootstrap/bridge/v2.sha256
rm "$tmp/compiler.slop"
rmdir "$tmp"
```

Use `shasum -a 256 -c bootstrap/bridge/v2.sha256` if your system lacks `sha256sum`.

## Changing the bridge

- Keep the [runtime headers](../compiler_runtime.h) compatible. Declare new primitives in a compiler generation before relying on them in the next.
- Replace the snapshot deliberately when the syntax or runtime interface requires it. Keep the source revision, patch, digest and reproduction instructions together.
- Test a clean bootstrap and an upgrade without Python in separate trees. Compare the two `build/stage3.c` files. The [upgrade test](../test_compiler.py) also checks that a failed native build leaves the installed compiler intact.
