# Local packages

If `proj/main.slop` needs a public function called `answer` from `pkg/calc.slop`, lock the package from the directory that contains both folders:

```sh
slop pkg lock math ../pkg --root proj
```

This adds a line with the package's name, folder, and digest to `proj/slop.packages`. Then import the function in `proj/main.slop`:

```slop
use math.calc.{answer}
fn main()->Unit = print_num(answer())
```

Run `slop focus main --file proj/main.slop` or `slop run --no-verify proj/main.slop`. The compiler looks for `slop.packages` in the entry file's directory unless you pass `--root DIR`, and it checks every lock even when `--no-verify` is set.

## Lock and check packages

| Command | What it does |
|---|---|
| `slop pkg lock NAME DIR` | Adds a package to `slop.packages` in the current folder, or updates its digest. Target another project with `--root DIR` or `--manifest FILE`. Your comments and line order stay intact |
| `slop pkg check [DIR]` | Checks every lock reachable from a project, including locks inside its packages |
| `slop pkg digest DIR` | Prints the digest of a folder, just like `slopc --package-digest DIR` |

In `slop pkg lock`, `DIR` is written the way the manifest records it—relative to the folder containing `slop.packages`, no matter where you run the command.

If a package has changed, `slop pkg check` prints both digests along with the commands to accept the update. Review the changes before running them:

```text
$ slop pkg check proj
slop pkg: pkg/slop.packages:1: util: expected SHA-256 33e4…8471, actual c18d…df3e
slop pkg: review the changes. To accept them, run these in order, and check again after each one:
  slop pkg lock util ../util --root pkg
```

## Packages that use other packages

A package can have its own `slop.packages` file. In this example, `pkg` depends on `util`, which sits next to it:

```sh
slop pkg lock util ../util --root pkg
slop pkg lock math ../pkg --root proj
```

Paths in a manifest are relative to the folder that holds that manifest. A project only lists packages it imports directly: here `proj` can import `math`, but not `util`, unless you add `util` to `proj/slop.packages` as well. A package without any entries in a manifest of its own can still import whatever the project lists.

All packages in a project share one namespace:

- If two manifests lock the same package, its name, digest, and folder must all match. Otherwise the compiler stops with `package_conflict`.
- Packages cannot depend on each other in a cycle (`package_cycle`).
- Importing a package that the importing project or package does not list is an error (`package_undeclared`).

A lock covers every lock below it. After editing `util`, update `pkg/slop.packages` first, then `proj/slop.packages`.

## What a lock covers

Each line has three fields separated by spaces or tabs: a unique Slop identifier, a relative directory such as `vendor/math` or `../pkg`, and 64 lowercase hex digits. Blank lines and lines starting with `#` are ignored.

- Keep `std` and project directory names free. Only the trusted standard library supplies `std.*`.
- A single leading `../` lets you reach a sibling directory. Avoid other `..` components, absolute paths, whitespace in directory names, overlapping packages, and symlinks. Import vendored files by package name.
- Inside a package, `use local.{number}` looks for `local.slop` in that same package. Use a declared package name to import from another package.

The compiler hashes every `.slop` file—including hidden and unused files—in byte order by path component. For each file, it feeds SHA-256 the relative path followed by the exact file contents, prefixing each field with its decimal byte length and a colon. If the package's own `slop.packages` has any lines, the hash continues with the field `slop.packages` followed by the name and digest of each listed package, sorted by name. Comments, spacing, and folder paths in that file do not affect the hash. The digest of a package that lists no other packages is unchanged from Slop 0.4.

Slop 0.4 did not read a locked package's own manifest. If one of your packages already has a `slop.packages` with entries in it, lock it again.

If a file changes, builds, Focus, and proof replay report both the expected and actual digests. Review the change before updating the lock and regenerating saved proofs. With the same compiler, moving the project and its packages preserves generated C, Focus revisions, and proof replay. Proof certificates record the names and digests of all packages along with relative module identities.

## Packages in the other tools

`slop refs`, `slop holes`, `slop changes`, `slop cover`, `slop test`, the [editor server](../tools/lsp.md), and the [MCP server](../tools/mcp.md) all follow locks too, including packages next to the project.

- **Nothing edits a locked package.** `slop rename` and the MCP server refuse to modify files inside a locked package because that would break its lock. Edit the package yourself, then update the lock.
- **`slop changes`** reads both versions of a package from Git. If a package outside the repository has changed, only its current files are available, so the old version is reported as not checked.
- **`slop cover`** runs packages without instrumenting them, because adding coverage marks would break the lock.
- **`slop test`** checks every lock before reusing a cached pass. Changing any locked file reruns the project's tests, even if they don't use that file.
- **`slop fuzz`** doesn't follow locks yet. `slop receipt` notes this where it would list generated inputs.

## Ship a package in a certified library

A certified WebAssembly library can use locked packages, whether a package sits beside the project (`../pkg`) or inside it (`vendor/pkg`). The build saves each package name, its lock digest, and the canonical identity of every module (such as `math/calc.slop`) in the library's evidence. It also bundles every `.slop` file in each locked package—even files nothing imports—because the lock digest covers the whole tree. That includes transitive packages and what their manifests list.

```sh
./slop wasm proj/answer.slop --library answer --certified --no-z3 -o build/answer.wasm
./slop verify build/answer.wasm
```

The second command works completely offline from any directory, without the original sources, Zig, or Z3. Slop unpacks the carried package files into a private check directory, rebuilds the lock from the recorded digests, and replays the proof against them. Verification rejects the file if any package file or manifest was changed, a lock digest is wrong, a package file is a symlink, or the certificate or question list was edited.
