# Contributing to Slop

A small example is a great first contribution. You can build, run and contribute to Slop without a model subscription.

## Report a problem

[Open an issue](https://github.com/callmemorgan/sloplang/issues) with a small program, the command you ran, what you expected and what happened. Include your operating system, C compiler and the output of `./slop --version`. If you built from Git, include the commit ID.

For changes to syntax or ownership rules, start a design discussion in an issue with a concrete use case. Check [what compiles](design/card.md#native-compiler), [what changed since the last release](CHANGELOG.md) and [what's proposed](design/roadmap.md). Please [report security issues privately](SECURITY.md).

## Send a change

Keep the patch focused. Review generated changes, remove private data and add a regression test for a bug fix. Include the commands you ran and any checks you skipped. For an example of a change that touches a type and its callers, try the [Focus exercise](tools/focus.md#add-a-reply-case).

The [roadmap](design/roadmap.md) is for open problems and the first test that would show progress. Keep milestone IDs stable when priorities change. When a feature lands, move its ID and a link to a working [example](examples/README.md) to [Unreleased](CHANGELOG.md#unreleased-on-main). Give new milestones the next unused ID.

[CI](.github/workflows/ci.yml) runs read-only Linux jobs on every push or pull request to `main` that changes more than documentation. A change to the [short guide](design/short-guide.md) counts, too, because a test checks its examples. One job rebuilds Slop and checks the examples, the command-line tools and some [translated Go programs](tools/ts/translate/README.md#check-it). Every group in `make check-verified` and `make check-tests` has its own job. Another job checks the [proof of the proof kernel's rules](proofs/kernel/README.md). The last two jobs build a library that carries its proof and check that file on a computer with a different processor. That computer also tests the ARM version of the code that [compares 64 bytes at once](bootstrap/marks.h).

CI installs Go 1.27, Node 24 and Zig 0.16 for the jobs that need them. A job fails if any of its tests are skipped. When you add a test module, add it to one group in the [Makefile](Makefile). `tools.test_ci` fails until you do. The `tests-apps` job also runs `make test-repairs`, which builds and runs deliberately broken compilers.

To reproduce the main part of the first job from a clean checkout, run these commands.

```sh
make -s check check-apps CFLAGS=-O0 APPFLAGS=-O0
./slop focus NodeKind --matches
```

The smoke test skips optimization to keep feedback quick. Run `make check` and `make check-apps` without those overrides to test the normal builds.

For broader checks, install the [development dependencies](GUIDE.md#development-setup) using Python 3.11 or later. Choose the checks that cover your change.

- `make test` runs the compiler, lab, benchmark and tooling tests.
- `make check-tests` runs the six groups of compiler, benchmark and tooling tests that CI uses. It leaves out `make test-repairs`. It also leaves out most of the lab tests, which `make check-verified` covers. Pick one group with a command like `make tests-runtime` or use `make -j2 check-tests` to run two at a time.
- `make check-focus` compares [native Focus](tools/focus.md) with the Python reference and verifies edits against clean builds.
- `python3 -m unittest tools.test_focus_case tools.test_view_diagnostics` checks multi-file previews and borrow diagnostics. It compiles and runs trusted examples in temporary directories.
- `make check-cache` compares [cached edits, rejections and repeat builds](bootstrap/README.md#persistent-native-cache) against clean processes for the compiler and five app entry files.
- `make check-verified` includes the [proofs about parts of the compiler and the C runtime](GUIDE.md#verification-experiments). Each proof records a digest of the source it describes and fails when that source changes. Review the change against the proof before you update the digest.
- `make check-kernel-proof` checks the [proof of the proof kernel's rules](GUIDE.md#check-the-proof-kernel-itself) and has the proved checker decide every saved proof again. It needs Lean, which `make fetch-lean` downloads.
- `make check-map` tests [ordered maps](design/card.md#ordered-maps), compares inventory reports with Python and [replays compiler lookups](design/building-slop.md#measure-a-map-on-compiler-bindings).
- `make verify-seed` checks that the pinned compiler reproduces both generated files. An ordinary compiler edit can change that output. Follow the [snapshot guide](bootstrap/snapshot/README.md) when deliberately updating the seed.

Only run behavioral repair scoring on trusted inputs. It compiles and executes edited native code without a sandbox.

Please submit work you have the right to share under the [MIT license](LICENSE) and preserve applicable [third-party notices](THIRD_PARTY_NOTICES.md).
