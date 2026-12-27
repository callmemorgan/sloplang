# Contributing to Slop

A small example is a great first contribution. You can build, run, and contribute to Slop without a model subscription.

## Report a problem

[Open an issue](https://github.com/callmemorgan/sloplang/issues) with a small program, the command you ran, what you expected, and what actually happened. Include your operating system, C compiler, the output of `./slop --version`, and your Git commit ID if you built from source.

If you want to change syntax or ownership rules, start a design discussion in an issue with a concrete use case. Before posting, check [what compiles today](design/card.md#native-compiler), [recent changes](CHANGELOG.md#unreleased-on-main), and [the roadmap](design/roadmap.md). Please [report security issues privately](SECURITY.md).

## Send a change

Keep patches focused. Review any generated changes, strip out private data, and add a regression test for bug fixes. In your description, list the commands you ran and any checks you skipped. For a quick walkthrough of editing a type and its callers, try the [Focus exercise](tools/focus.md#add-a-reply-case).

In [design/roadmap.md](design/roadmap.md), keep milestone IDs stable even when priorities shift. When a feature lands, move its ID along with a link to a working [example](examples/README.md) into [Unreleased](CHANGELOG.md#unreleased-on-main). Give new milestones the next unused ID.

## CI and checks

[CI](.github/workflows/ci.yml) runs read-only Linux jobs on every push or pull request to `main` that touches more than documentation. Edits to [design/short-guide.md](design/short-guide.md) also trigger CI because `tools.test_guide` tests its examples. A separate [`macos-15` workflow](.github/workflows/macos.yml) smoke-tests Apple Silicon weekly, on `v*` release tags, and on manual dispatch, checking builds along with key worker, link, and regex cases.

- The main build job rebuilds Slop, checks the examples and CLI tools, and runs translated Go smoke tests ([tools/ts/translate/README.md](tools/ts/translate/README.md#check-it)).
- Each group in `make check-verified` and `make check-tests` runs as its own job.
- One job checks the [Lean proof of the proof kernel's rules](proofs/kernel/README.md).
- Two cross-architecture jobs build a certified WebAssembly library and verify it on a different CPU architecture, which also exercises the ARM path of [bootstrap/marks.h](bootstrap/marks.h).

CI installs Go 1.27, Node 24, and Zig 0.16 where needed, and fails if any test is skipped. When you add a Python test module, register it in a group in [Makefile](Makefile) — `tools.test_ci` fails until you do. The `tests-apps` job also runs `make test-repairs`, which compiles and runs deliberately broken compilers.

For a quick smoke test from a clean checkout (matching the main CI job, without optimization):

```sh
make -s check check-apps CFLAGS=-O0 APPFLAGS=-O0
./slop focus NodeKind --matches
```

Run `make check` and `make check-apps` without those overrides to test the normal builds.

For broader test suites, install the [development dependencies](docs/development.md#development-setup) (Python 3.11 or later) and pick the targets that cover your change. See the full table in [docs/development.md](docs/development.md), including `make test`, `make check-tests`, `make check-focus`, `make check-unused`, `make check-arena`, `make check-cache`, `make check-verified`, `make check-kernel-proof`, `make check-map`, and `make verify-seed`.

Only run behavioral repair scoring on trusted inputs: it compiles and executes edited native code with no sandbox.

Please only submit work you have the right to share under the [MIT license](LICENSE), and preserve any applicable [third-party notices](THIRD_PARTY_NOTICES.md).
