# The Slop v3 bootstrap bridge

[`v3.slop`](v3.slop) is a frozen intermediate compiler. It stays outside `compiler/*.slop` to avoid counting or compiling it twice. It is based on [`d2a9950`](https://github.com/callmemorgan/sloplang/commit/d2a9950700512314c6deb8bd47dc56afd1d28c87) plus [`v3.patch`](v3.patch), which adds tagged unions in compiler mode, record construction and field access, public declarations and the current runtime signatures. The Python seed and the Slop compilers from `d2a9950`, `de60cbf` and `aee24da` can all read this bridge directly. It compiles today's combined compiler source. The resulting compiler can then load multi-file programs.

[`v3.sha256`](v3.sha256) pins the full source. The [normal build](../README.md#self-hosting) needs no Git, `patch` or downloaded binary. To reproduce the file for review, use a checkout with Git history and run these commands from the repository root.

```sh
set -eu
tmp=$(mktemp -d)
base=d2a9950700512314c6deb8bd47dc56afd1d28c87
for file in tokenizer parser check compile emit sums; do
    git show "$base:compiler/$file.slop"
done > "$tmp/compiler.slop"
patch -s "$tmp/compiler.slop" < bootstrap/bridge/v3.patch
cmp "$tmp/compiler.slop" bootstrap/bridge/v3.slop
sha256sum -c bootstrap/bridge/v3.sha256
rm "$tmp/compiler.slop"
rmdir "$tmp"
```

Use `shasum -a 256 -c bootstrap/bridge/v3.sha256` if your system lacks `sha256sum`.

## Changing the bridge

- Keep the [runtime headers](../compiler_runtime.h) compatible. Declare new primitives in a compiler generation before relying on them in the next.
- Replace the snapshot deliberately when the syntax or runtime interface requires it. Keep the source revision, patch, digest and reproduction instructions together.
- Test a clean bootstrap and an upgrade without Python in separate trees. Compare the two `build/stage3.c` files. The [upgrade test](../test_compiler.py) also checks that a failed native build leaves the installed compiler intact.
