# Local packages

If `proj/main.slop` needs a public function called `answer` from `pkg/calc.slop`, add a `slop.packages` file in `proj`. From the directory containing both folders, run this command to print the line to put in that file.

```sh
printf 'math ../pkg %s\n' "$(slopc --package-digest pkg)"
```

Then import the function in `proj/main.slop`.

```slop
use math.calc.{answer}
fn main()->Unit = print_num(answer())
```

Run `slop focus main --file proj/main.slop` or `slop run --no-verify proj/main.slop`. The compiler looks for `slop.packages` in the entry file's directory unless you pass `--root DIR`, and it checks every lock even with `--no-verify`.

## What a lock covers

Each line has three fields separated by spaces or tabs. Enter a unique Slop identifier, a relative directory such as `vendor/math` or `../pkg`, and the 64 lowercase hex digits from `slopc --package-digest DIR`. Blank lines and lines starting with `#` are ignored.

- Keep `std` and project directory names free. Only the trusted standard library supplies `std.*`.
- A single leading `../` lets you reach a sibling directory. Avoid other `..` components, absolute paths, whitespace in directory names, overlapping packages, and symlinks. Import vendored files by package name.
- Inside a package, `use local.{number}` looks for `local.slop` in that same package. Use a declared package name to import from another package.

The compiler hashes every `.slop` file, including hidden and unused files, in byte order by path component. For each file, it feeds SHA-256 the relative path followed by the exact file contents, prefixing each field with its decimal byte length and a colon.

If a file changes, builds, Focus, and proof replay report both the expected and actual digests. Review the change before updating the lock and regenerating saved proofs. With the same compiler, moving the project and its packages preserves generated C, Focus revisions, and proof replay. Proof certificates record package names, digests, and relative module identities.

## Ship a package in a certified library

A certified WebAssembly library can use locked packages, whether a package sits beside the project (`../pkg`) or inside it (`vendor/pkg`). The build saves each package name, its lock digest, and the canonical identity of every module (such as `math/calc.slop`) in the library's evidence. It also bundles every `.slop` file in each locked package—even files nothing imports—because the lock digest covers the whole tree.

```sh
./slop wasm proj/answer.slop --library answer --certified --no-z3 -o build/answer.wasm
./slop verify build/answer.wasm
```

The second command works completely offline from any directory, without the original sources, Zig, or Z3. Slop unpacks the carried package files into a private check directory, rebuilds the lock from the recorded digests, and replays the proof against them. Verification rejects the file if any package file was changed, a lock digest is wrong, a package file is a symlink, or the certificate or question list was edited.
