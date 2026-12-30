# Give a coding agent Slop's tools

`slop mcp` lets a coding agent ask the compiler instead of guessing. The agent can look up a function by name, find every use of it, edit code and check its callers, and see what a change does to effects, contracts and proofs. It works with any client that speaks the [Model Context Protocol](https://modelcontextprotocol.io) (MCP), such as Claude Code, Codex or Cursor.

Build Slop with `make check` first. Then add the server to your client. In Claude Code, run this in your project:

```sh
claude mcp add slop -- /path/to/sloplang/slop mcp
```

Many other clients read a JSON file:

```json
{
  "mcpServers": {
    "slop": {
      "command": "/path/to/sloplang/slop",
      "args": ["mcp"]
    }
  }
}
```

The server works in the folder the client starts it in. Choose another one with `--root DIR`, and another standard library with `--std-root DIR`. It needs Python, and proofs that Slop can't do by itself need [Z3](../docs/development.md#verification-experiments).

## What the agent gets

| Tool | What it answers |
| --- | --- |
| `slop_outline` | What's in this file, folder or project? Types, signatures, effects and contracts, without bodies. With `find`, what's there for `regex`? |
| `slop_focus` | What does `parse` look like? One or more functions or types by name, from any file, with the types and signatures they use, their imports and what else the file declares. Can add what uses each one and which branches no test reaches. |
| `slop_refs` | Where is this name used? Every reference, or the functions that use it, like [`slop refs`](refs.md). |
| `slop_holes` | What fits here? The type each `_` needs and what the compiler accepts there, like [`slop holes`](holes.md). |
| `slop_edit` | Replace a function or type, add a new one, or edit an exact piece of text. Checks the programs that use those files before saving, can format edited files with `fmt`, and can also check contracts, effects, and proofs. |
| `slop_rename` | Rename a declaration and its uses. Saves the changes by default. Pass `dry_run` for a [preview](rename.md). |
| `slop_receipt` | What has been checked in this program, and what hasn't? The same report as [`slop receipt`](receipt.md). |
| `slop_changes` | What did my changes break? Returns the same report as [`slop changes`](changes.md). With `affected`, it lists affected tests and stale checks without running tests. With `strict`, it also says whether the CI gate would fail. |

The agent doesn't have to know which file something is in. If a name has several declarations, `slop_focus` shows them all, and `slop_refs` and `slop_rename` ask for the file. The end of a file's path can come before a name, so `eval.slop.split`, `awk.eval.split` and `apps/awk/eval.slop:split` all work if only one file ends that way. The same goes for file paths. Your project comes first. If it also declares `map`, ask for `std.option.map` to see the one in the standard library.

An agent pays for every word it reads. That starts before the first call, because the client sends each tool's description to the model. Together, all eight tools and the server's instructions take 848 tokens (3,793 characters) with the o200k_base tokenizer. Parameters meant only for programs are left out of those descriptions, though they still work: `format` on every tool, `strict` and `entry` on `slop_changes`, and `revision` on `slop_rename`. If a call has the wrong arguments, the error response lists every parameter.

Answers are short text by default. With `"format": "json"`, a tool returns an object instead. A long outline first leaves out contracts, private functions and inferred effects, then shows only names, files or folders. It always says what's missing. Any other answer over 30,000 characters is cut, and says so.

### Look something up

An agent often knows what it needs, just not what it's called. `slop_outline` with `{"find": "regex pattern"}` searches names, signatures, contracts, comments and paths across the project, the standard library and the functions built into the language. It shows up to 20 results, best match first. Add `"path": "std"` to search only the library and the language:

```text
std/regex.slop
  50: pub fn fold_ranges(s:Bytes)->Bytes !{alloc,state}
  69: pub fn pattern(source:Bytes,fold:Bool)->Result[Pattern,Bytes] !{alloc}
Built into the language
  regex_compile(Bytes,Bool)->Pattern !{alloc}
  regex_test(Pattern,Bytes)->Bool !{}
  regex_start(Pattern,Bytes,usize)->usize !{}
  regex_end(Pattern,Bytes,usize)->usize !{}
  regex_found(Pattern,Bytes,usize)->Bool !{}
  regex_capture_start(Pattern,Bytes,usize,usize)->usize !{}
  regex_capture_end(Pattern,Bytes,usize,usize)->usize !{}
std/pcre.slop
  2: pub fn perl_pattern(source:Bytes,fold:Bool)->Result[Pattern,Bytes] !{alloc}
```

If nothing matches all the words, the answer says so and shows partial matches instead. A file with a syntax error can't be searched, so the answer just names it if it contains the words. To keep results short, a function with a contract only says `has a contract`. With `"effects": true`, the search also infers effects that aren't declared.

No file declares a function like `regex_test`, but `slop_focus` knows it too. It shows what the function takes, what it returns and which effects it has.

### What else is in the file

To edit a function, an agent needs to know which imports and helpers are available. `slop_focus` includes the `use` lines the function needs, along with the names of up to 100 declarations around it. In the standard library, it only lists public ones. Here is what comes with `extent` in [`apps/json/eval.slop`](../apps/json/eval.slop), with most of the names left out:

```text
Also in apps/json/eval.slop:
  use apps.json.query.{Query,Scope,Bound,unbound,after,streams}
  and 8 more use lines
  Access, lookup, stored, Place, locate, subscript, sort_pairs, plain_path, key_rows, reordered, ...
```

Each `use` line is shown in full so an edit can copy it. If a line is over 600 characters, the answer leaves out names the function doesn't need and notes that the line is cut.

Why only names? We looked at 1,053 functions changed by commits in this repository. When one started using another function in the same file, that function was among the ten closest declarations less than a third of the time. On the command line, [`slop focus`](focus.md#look-up-names-in-a-project) still shows the signatures of those ten.

### Long functions

With `"around": "separator"`, a function of more than 40 lines is shown in part: its signature and the lines near that word in its body. That's enough to change a line with `old_text`. To replace the whole function, the agent has to see all of it first.

### Nothing twice

The code around a function often costs an agent more than the function itself, because the same types and signatures come up again and again. So the server remembers which ones it has shown. `slop_focus` shows each one once per session, then only names it:

```text
Also uses CalcError, numeric, decoded, with signatures as shown before.
```

Imports and same-file names that have already been shown are left out. If a signature, type or contract changes on disk, the agent sees it again. Anything the agent asks for by name is always shown. If an agent no longer has an earlier answer, it can pass `"include_seen": true`. JSON answers (`"format": "json"`) always include everything, and `"context": false` leaves out the surrounding code.

### Tests

With `"suite": "tests.tsv"`, `slop_focus` runs the tests whose programs include the functions' files, and lists the branches none of them reach:

```text
No test reaches:
  5:3 Pending (never matched)
```

It also names tests that fail or take too long (because they may have stopped early) and tests whose program can't be read.

## Change code

Most edits replace a function or add one next to it. With `slop_edit`, the agent sends just the new code, without repeating the old version or running the compiler afterwards. Suppose an agent has read `show` and `Reply` in [`examples/reply.slop`](../examples/reply.slop) with `slop_focus`. It can update `show` and add a helper in one call.

```json
{"edits": [{"file": "examples/reply.slop",
            "code": "fn label(id:usize)->Bytes = if id==0 then \"none\" else \"some\"\n\nfn show(reply:Reply)->Unit = match reply {\n  Ok(id) => print_line(label(id)),\n  Failed(message) => print_line(message),\n  Pending => print_line(\"waiting\")\n}"}]}
```

```text
Saved examples/reply.slop (changed show; added label). It compiles in examples/reply.slop. Contracts, proofs and tests weren't checked.
```

- Each declaration in `code` replaces the existing one with the same name. New declarations go next to it, or at the end of the file above `main`.
- `code` can start with `use` lines. Slop adds missing names. To remove an import, use `old_text` and `new_text`.
- Comments right above a declaration and at the end of its last line stay in place unless the new code provides replacements.
- You only need `file` if no file declares those names yet, or if more than one does. Start a new path with `./` to create a file even if another path ends the same way.
- With `symbol`, the code replaces that declaration, whatever the new one is called. Empty code deletes it.
- For a small change in a long function, `old_text` and `new_text` replace a piece of text. It has to appear once in the file, or in the declaration that `symbol` names.

One call can change several files. All edits apply to the same starting version, so they can't overlap. Slop checks them together and saves them together.

### If it doesn't compile

Slop checks types, ownership and effects across the programs that use the changed files, including callers the edit didn't touch. If a working program would break, nothing is saved. Here the agent adds a case to `Reply` and forgets to update `show`.

```json
{"edits": [{"code": "type Reply = Ok(usize) | Failed(Bytes) | Pending | Cancelled", "file": "examples/reply.slop"}]}
```

```text
Nothing is saved, because this doesn't compile. To fix this, pass draft 2 and only what has to change in it. The compiler stops at the first mistake in each program, so there can be more.
examples/reply.slop:5:30 in show: non-exhaustive match (missing examples/reply.slop.Cancelled)
    5 | fn show(reply:Reply)->Unit = match reply {
```

The server keeps the new version as a numbered draft, so the agent only has to send that draft number and the fix. Slop looks for `old_text` in the draft.

```json
{"draft": 2, "edits": [{"symbol": "show", "old_text": "\"waiting\")", "new_text": "\"waiting\"),\n  Cancelled => print_line(\"cancelled\")"}]}
```

To save a draft after a dry run, send just its number, for example `{"draft": 2}`. Slop checks it again and refuses it if any file in the draft has changed on disk. If only some edits apply, the answer names the ones to resend and gives a draft number for the rest. Use the number in the latest answer about that edit. Each session keeps up to 20 drafts.

An agent can repair a broken program one mistake at a time. Slop can save an edit if the error was already there or if fixing it reveals another mistake in unchanged code. The compiler stops at the first error in each program, so even the new code can still have mistakes. The answer marks errors it also found on disk.

### If somebody else changed it

Before replacing a whole declaration, the agent needs to have seen its current version in this session, for example through `slop_focus`. Otherwise, Slop keeps a draft and shows what it would replace. If several declarations don't fit in one answer, send the draft number again to see more. For a single long declaration, use `slop_focus` with `"format": "json"`. Edits that use `old_text` skip this check, because `old_text` already has to match what's there.

### What else to check

- By default, edits aren't checked against contracts, proofs or tests. With `"prove": true`, Slop compares effects, contracts and proofs with the files on disk, and only saves if it can check everything and finds no regressions. That takes longer. Pass `prove` again when saving a draft if you want the same checks.
- If the new code leaves out a contract clause, the answer calls it out, for example `double loses ensures out==x+x`.
- `"dry_run": true` never saves anything. To make that a rule for the whole session, start the server with `slop mcp --read-only`. It applies to renames too.
- With `"fmt": true`, `slop_edit` runs [`slop fmt`](fmt.md) in memory on every edited file before checking and saving. If formatting, compilation, or `prove` fails, nothing is written to disk.
- To see which entry programs are stale and which tests in a suite depend on your changes—without running any tests—call `slop_changes` with `"affected": true` (and `"suite": "tests.tsv"` if your suite lives elsewhere). `affected` cannot be combined with `strict`.

## What an answer doesn't say

"It compiles" isn't a proof, and "no regressions" only compares two versions. The tools name what they couldn't check, such as a file that can't be read, or a generic function that nothing calls, which the edit could still break. The [limits of a receipt](receipt.md) and of [a comparison](changes.md) apply here too.

## What it can read and run

- The file tools only read and write inside the project root, plus read-only access to the standard library. They can also read [local packages](../docs/packages.md) next to the root (such as `../pkg`), but only when `slop.packages` locks them and every lock in the project holds. They never edit a locked package. Other paths containing `..` and links that point outside the root are refused, and searches skip them. Searches and edits also skip hidden files and folders (unless a visible link points to them) and files over 4 MiB. An outline or edit lists any files it couldn't read.
- If `--root` or `--std-root` is a link, the server follows it once, when it starts.
- Only `slop_edit` and `slop_rename` write to your project. They check the files again just before saving. Avoid editing the same files at the same time, since another write can still land between the check and the save. With `--read-only`, neither tool writes anything.
- `suite` runs your project's programs, just like `slop test`. They can do whatever their effects allow, even outside the root. Without `suite`, `slop_receipt` still compiles and runs functions that have a contract but no effects, to try them on generated inputs. Pass `"skip": ["inputs"]` to leave that out.
- `slop_changes` runs Git in the root. Git reads its own data and settings, wherever they are.
- Nothing loads Python modules from your project.

This keeps the tools within your project, but it isn't a sandbox. For example, another program could swap a folder for a link right between the check and the read. If you don't trust the code, run the server in a container.

## Speed

The server keeps what it has parsed. It reads every Slop file again for each question and compares the contents, not just times and sizes, so an answer is always about the files as they are now. These are median times in milliseconds:

| Question | apps: first | again | after an edit | repository: first | again | after an edit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `slop_outline` | 79 | 8 | 18 | 81 | 16 | 35 |
| `slop_focus` | 137 | 4 | 52 | 169 | 15 | 112 |
| `slop_refs` | 114 | 4 | 45 | 225 | 24 | 141 |
| `slop_edit` | 872 | 61 | 70 | 5,054 | 249 | 266 |

We measured five sessions per tool on a busy Ryzen 9 9900X3D. The `apps` sample had 98 files (1.1 MB) and the repository sample had 545 files (2.5 MB). The first answer includes parsing. "Again" repeats the same question. "After an edit" changes a comment in `apps/json/arithmetic.slop` before each call. For `slop_edit`, the edit itself was a dry run that added a file. Receipts, `slop_changes` and edits with `prove` run new proofs each time and take seconds or more.

## For client authors

The server speaks JSON-RPC 2.0 over standard input and output, with one message per line. It supports protocol versions 2025-11-25, 2025-06-18, 2025-03-26 and 2024-11-05, and only offers tools.

- Only messages go to standard output. Standard error has one line per call with the time it took. If nobody reads that, lines are dropped.
- Calls run one after another. `ping` and `tools/list` are answered at once, even during a long call. `notifications/cancelled` stops a call, and it gets no answer.
- A tool that fails returns a result with `isError` and a reason the agent can read. Unknown tools and broken messages get a JSON-RPC error.
- After the input closes, the server answers the calls it already has and exits with 0. If the output is closed, it stops right away. After a signal, it stops its commands, removes temporary files and exits with 128 plus the signal number.
