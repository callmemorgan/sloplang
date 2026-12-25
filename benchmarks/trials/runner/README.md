# The runner

These scripts asked the models, judged the answers and made the tables of [the trial](../README.md). [FORMAT.md](FORMAT.md) describes the files of a task, the limits and what a model sees. Run `python3 benchmarks/trials/unpack.py` first, because the tasks are in an archive.

| Script | What it does | Needs |
| --- | --- | --- |
| `report.py` | Tables from a folder of results | Python 3.11 |
| `run.py PLAN RESULTS --dry-run` | Prints the order of a plan | Python 3.11 |
| `check.py`, `../judge.py` | Judge one answer, or saved answers again | the sandbox and one language |
| `validate.py` | Runs every reference solution of an arm | the sandbox and all languages of the arm |
| `reading.py` | Works out the answers of the reading arm again, without the sandbox | Slop, Rust, Go and Python |
| `run.py`, `converse.py` | Ask models | everything below, Claude Code and an account |

These are the scripts that ran the trial. Only `config.py` changed, because it named folders on our computer. FORMAT.md also mentions a self test with rehearsal tasks and escape hatches. It isn't published here.

## The sandbox

An answer is a program that nobody has read, so each one runs in bubblewrap with a cgroup for its limits. That needs:

- Linux with cgroup v2 and a systemd session of your own user, for `systemd-run --user`
- `bwrap`, `prlimit`, `nice` and a C compiler named `cc` in `/usr/bin`
- Python in `/usr/bin`. The sandbox sees `/usr` and nothing beside it. Set `TRIALS_PYTHON` for a name other than `/usr/bin/python3`.

**We ran it only on Arch Linux (x86-64).** `SYSTEM` in `box.py` links `/lib64` to `/usr/lib`, as Arch does. Debian, Ubuntu and Fedora keep the loader in `/usr/lib64`, so you have to change that line there. We haven't tried it.

## The languages

`config.py` looks for the tools in `build/trials/toolchains` and for Slop in `build/trials/slop`. Set `TRIALS_TOOLS`, `TRIALS_SLOP` or `TRIALS_GOROOT` to use other folders.

| Language | Version | Where |
| --- | --- | --- |
| Slop | commit 6104d79, see [the steps](../README.md#how-to-check-it) | `slop` with `build/slopc`, `toolchains/slop-venv` with `z3-solver` 5.5.0.0 |
| Verus | 0.2026.12.20.7c69201 for x86 Linux, from its GitHub releases | `toolchains/verus/verus-x86-linux` |
| Rust for Verus | 1.100.1 | `toolchains/rustup` (`RUSTUP_HOME`) and `toolchains/cargo` (`CARGO_HOME`) |
| Rust | 1.101.0 as `stable` | the same two folders |
| Dafny | 4.11.0 for x64 Ubuntu 22.04, from its GitHub releases | `toolchains/dafny/dafny` |
| Go | 1.27.5 | `toolchains/go`, or `TRIALS_GOROOT` |
| Python | 3.14.10 | `/usr/bin/python3` |

Go and Dafny also need a filled build cache and a stand-in for `goimports`. This makes both, once Go is there:

```sh
cd benchmarks/trials/runner && python3 -c 'import languages; languages.prepare()'
```

The manifest in each folder of results has the SHA-256 of every tool that we used. Compilers from another source can have other digests and still give the same verdicts.

## Another run

`run.py` takes a plan like the one in a manifest. It writes a manifest of its own before the first call and stops if a file changes later. New answers cost money or usage, and they won't be the same as ours. The command-line tool adds your account's email address to every prompt, so look at `partial` before you share a folder of results.
