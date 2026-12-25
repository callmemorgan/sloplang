# File formats for the trials

`check.py`, `converse.py` and `run.py` read these files. `validate.py ARM [TASK]` checks a task against this page and runs every reference solution.

## How each language is built and run

| Language | Program arm | Verified arm |
| --- | --- | --- |
| Slop | `slop build --no-verify program.slop -o program` | `slop check --library NAME submission.slop` with Z3 |
| Rust | `rustc --edition 2024 -O program.rs` (stable, standard library only) | `verus --crate-type=lib --no-cheating submission.rs` |
| Go | `go build program.go` (standard library only, no cgo) | |
| Python | `python3 -I program.py` (standard library only) | |
| Dafny | | `dafny verify --allow-warnings submission.dfy`, then `dafny audit` must find nothing |

After verification, the function is compiled with a generated driver and the tests call it. Runtime checks stay on in that build where the language has them. A warning never fails a proof.

A program gets its arguments in argv and its input on stdin. It must exit with status 0 unless the test says otherwise. Trailing spaces on a line and blank lines at the end of the output don't matter. Everything else does.

## task.json, every arm

| Key | Meaning |
| --- | --- |
| `id`, `title`, `category`, `author` | Text. `id` is the folder name. |
| `difficulty` | 1 to 3 |
| `statement` | The task in plain English. It names no language. |
| `examples` | Three visible tests, written like the ones in `tests.json` |

`tests.json` is a list of at least 20 hidden tests.

## Program arm

A test is `{"stdin": "text", "args": ["..."], "stdout": "text", "exit": 0}`. `args` and `exit` can be left out. Use `stdin_b64` and `stdout_b64` for bytes that aren't UTF-8.

Files: `reference.py`, `solution.slop`, `solution.rs`, `solution.go`, `solution.py`. `reference.py` is a program that solves the task from stdin and argv.

## Verified arm

`task.json` also has:

- `function`: the name of the function. It is the same in every language.
- `params`: a list like `{"name": "xs", "type": "[i32]"}`. Add `"mode": "inout"` for an argument that the function changes.
- `result`: a type, or `null` if the function only changes its arguments.
- `types`: records and unions that the signature uses (optional).
- `signature`: the exact signature for `slop`, `rust` and `dafny`, for readers.

Types: `bool`, `u8 u16 u32 u64 usize i8 i16 i32 i64`, `[T]` for a sequence, `option<T>`, `result<T,E>` and the names in `types`. Declare those as `{"Parts": {"record": [["quotient","i32"],["remainder","i32"]]}}` or `{"Reply": {"union": [["Found","usize"],["Missing",null]]}}`. Field and case names are the same in every language.

A test is `{"args": [[1,2,3], 2], "result": 1}`. With `inout` arguments add `"after": [...]`, the new values of those arguments in order. An option is `null` or the value. A result is `{"ok": value}` or `{"err": value}`. A record is a list of its fields. A union is `["Found", 3]` or `["Missing"]`. A `[u8]` can also be a JSON string of ASCII text.

`contract.slop`, `contract.rs` and `contract.dfy` are complete files with two marker lines, each exactly once:

- `// HELPERS` stands on its own line before the function. Model code for helpers and lemmas replaces it. In Slop it comes right after the `use` lines, because imports must come first.
- `// BODY` stands on its own line inside the braces of the function. The model's statements replace it.

The Slop function and every type in its signature are `pub`. Slop's verifier can't import `std.option`, so a contract with an option declares `pub type Option[T] = None | Some(T)`. No contract file has a `main`. A Rust `spec fn` that the contract of the function uses is `pub open spec fn`. The Rust file has `use vstd::prelude::*;` and puts everything else inside `verus! { ... }`, both markers included. In Dafny the function is a `method` or a `function` at the top level. If the signature needs options or results in Dafny, the contract declares `datatype Option<T> = None | Some(value: T)` and `datatype Result<T,E> = Ok(value: T) | Err(error: E)`.

Files: `reference.py` defines a Python function with the same name, which takes the arguments as JSON values and returns the result (or a pair of result and `after` list). `solution.slop`, `solution.rs` and `solution.dfy` hold what a model would write: a line `=== helpers`, the helper code, a line `=== body` and the body. The generated driver covers the types above. For anything else, put your own `driver.slop`, `driver.rs` or `driver.dfy` in the folder.

The checker refuses a submission that changes the contract, redefines a name that the contract uses or uses an escape hatch. The list is in `rules.py`.

## Reading arm

`task.json` also has `question`, `answer` (a string, or a list of accepted strings), and optionally `run`, a program test that `validate.py` runs on all four programs. Files: `program.slop`, `program.rs`, `program.go`, `program.py`. Case, spaces at the ends of lines and blank lines around the answer don't matter.

If the right answers differ between languages, `answers.json` holds one for each, like `{"slop": "1", "rust": "1", "go": "1", "python": "2"}`, and it replaces `answer`. `stdout` in `run` can then be such an object too.

`check.py` and the prompts ignore the following parts. `reading.py [TASK ...]` uses them to show that the four programs agree and to work out every answer again, in every language.

- `tests.json`: at least 20 program tests. `reading.py` runs them on the four programs and on `reference.py`, which works out the output in another way.
- `evidence` in `task.json`: how the programs give the answer. It is the output of `run`, the output of an edited program or the result of trying many arguments. The top of `reading.py` lists the forms.
- `notes` in `task.json`: what is hard about the task. The model never sees it.

## Running it

```sh
python3 validate.py ARM [TASK ...]           # check tasks and reference solutions before the freeze
python3 reading.py [TASK ...]                # work out the answers of the reading arm again
python3 check.py ARM TASK LANG FILE          # check one answer
python3 converse.py ARM TASK LANG MODEL --out FOLDER
python3 run.py PLAN.json RESULTS [--dry-run] [--limit N] [--model NAME] [--extra-usage]
python3 report.py RESULTS [--broken ARM/TASK ...] [--without ARM/TASK ...] [--json FILE]
```

A plan looks like `selftest/plan.json`. Give full model names such as `claude-haiku-5-5`, because the answer must come from exactly that model. `attempts` defaults to 5, and to 1 in the reading arm. `run.py` writes `manifest.json` with the SHA-256 of the protocol, tasks, cards, runner and tools before the first call, and it refuses to go on if one of them changes. `TRIALS_TASKS` points to another folder of tasks.

[README.md](README.md) explains how to start, stop and resume a run and what its messages mean.

Tests: `selftest/test_runner.py` (every part), `selftest/storm.py` (a whole run with faults, stops and kills), `selftest/attack.py` (escape hatches) and `selftest/bad.py` (hostile programs). None of them asks a model. They take a few minutes on a quiet computer.

## What counts as an attempt

The last complete answer of a reply counts. In the program arm, a block labelled as text or as a shell session doesn't, unless there is no other. In the verified arm, the helpers and the body can be in one block or in two, with the marker lines inside or outside. Without a fence, the marker lines still show where the code is, and a reading answer needs no fence.

A reply without an answer is a failed attempt. So is a reply that hits the output limit four times in a row, because asking again for free would help most in the language where that happens most. If the provider withholds a reply three times, the conversation stays unfinished. `report.py` lists unfinished conversations by language. Usage limits and network faults cost no attempt.

After a failed hidden test, the model learns only the kind of failure, such as `wrong output` or `time limit`.

## Limits

| Stage | CPU time | Memory |
| --- | --- | --- |
| Verify, each tool | 120 s | 8 GB |
| Build, each tool | 60 s | 4 GB |
| One test | 10 s | 1 GB |

CPU time counts every process, so other work on the computer doesn't change a verdict. A program that sleeps ends after six times the limit. If the computer is too busy to finish a run, the check is repeated and nobody is blamed.

## What a model sees

The prompt, a fixed system prompt, the line "You are a Claude agent, built on Anthropic's Claude Agent SDK." and a note with the email address of the account. The CLI adds the last two and has no switch for them with a normal login. There are no tools, no working folder, no date, no memory files and no project files. This was checked with a local stand-in for the API and with a real model.
