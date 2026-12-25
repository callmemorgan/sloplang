# Give a coding agent Slop's tools

`slop mcp` lets a coding agent ask the compiler instead of guessing. The agent can look up a function by name, find every use of it, check an edit before saving it and see what a change does to effects, contracts and proofs. It works with any client that speaks the [Model Context Protocol](https://modelcontextprotocol.io) (MCP), such as Claude Code, Codex or Cursor.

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

The server works in the folder the client starts it in. Choose another one with `--root DIR`, and another standard library with `--std-root DIR`. It needs Python, and proofs that Slop can't do by itself need [Z3](../GUIDE.md#verification-experiments).

## What the agent gets

| Tool | What it answers |
| --- | --- |
| `slop_outline` | What's in this file, folder or project? Types, signatures, effects and contracts, without bodies. |
| `slop_focus` | What does `parse` look like? One or more functions or types by name, from any file, with the types and signatures they use, their imports and what's declared nearby. Can add what uses each one and which branches no test reaches. |
| `slop_refs` | Where is this name used? Every reference, or the functions that use it, like [`slop refs`](refs.md). |
| `slop_holes` | What fits here? The type each `_` needs and what the compiler accepts there, like [`slop holes`](holes.md). |
| `slop_rename` | What would this rename change? A dry run, unless the agent asks to write the files. Works like [`slop rename`](rename.md). |
| `slop_preview_edit` | Does this edit compile? Checks new code against every file that uses it, without saving anything. Can also compare effects, contracts and proofs. |
| `slop_receipt` | What has been checked in this program, and what hasn't? The same report as [`slop receipt`](receipt.md). |
| `slop_changes` | What did my changes break? The same report as [`slop changes`](changes.md). With `strict`, it also says whether the CI gate would fail. |

The agent doesn't have to know which file something is in. If a name has several declarations, `slop_focus` shows them all, and `slop_refs` and `slop_rename` ask for the file. The end of a file's path can come before a name, so `eval.slop.split`, `awk.eval.split` and `apps/awk/eval.slop:split` all work if only one file ends that way. The same goes for file paths. Your project comes first. If it also declares `map`, ask for `std.option.map` to see the one in the standard library.

An agent pays for every word it reads. That starts before the first call, because a client shows its model what each tool does. All eight tools and the server's instructions together take about 900 tokens (3,900 characters). Parameters that only programs need aren't listed there, but they still work: `format` for every tool, and `strict` and `entry` for `slop_changes`. A wrong call gets an answer that names every parameter.

Answers are short text by default. With `"format": "json"`, a tool returns an object instead. A long outline first leaves out contracts, private functions and inferred effects, then shows only names, files or folders. It always says what's missing. Any other answer over 30,000 characters is cut, and says so.

### What's nearby

The best helper for an edit is often right next to the function. So `slop_focus` also lists up to ten declarations around it, mostly the ones above, and the `use` lines the function needs. Each `use` line is shown in full, so an edit can copy it. If it's over 600 characters, the answer leaves out names the function doesn't need and says the line is cut. This comes with `extent` in [`apps/json/eval.slop`](../apps/json/eval.slop):

```text
Also in apps/json/eval.slop:
  use apps.json.query.{Query,Scope,Bound,unbound,after,streams}
  and 8 more use lines
  712: fn branch(j:Json,q:Query,f:Output,id start next depth mark:usize)->usize
  719: fn resume(rows:Operand,q:Query,f:Output,next stop depth mark:usize)->usize
  736: fn calculated(result:Result[Bytes,CalcError])->Operand
  742: fn emit_operand(f:Output,depth:usize,result:Operand)->usize
  757: fn append_node(b:Buffer,j:Json,id:usize)->Unit
  761: fn variable(s:Scope,n:usize)->Bound
  772: fn variable_text(s:Scope,n:usize)->Bytes
  778: fn same_document(a b:Json)->Bool
  790: fn weight(x y z:Bound)->usize
  796: fn pushed(s:Scope,j:Json,id:usize)->Scope
  and 66 more, which slop_outline shows
```

### Nothing twice

The code around a function often costs an agent more than the function itself, because the same types and signatures come up again and again. So the server remembers which ones it has shown. `slop_focus` shows each one once per session, then only names it:

```text
Also uses CalcError, numeric, decoded, with signatures as shown before.
Also in apps/json/eval.slop: nothing new.
```

Imports and nearby declarations it has already shown are only counted. If a signature, type or contract changes on disk, the agent sees it again. Anything it asks for by name is always shown in full. An agent that no longer has an earlier answer can pass `"include_seen": true`. JSON answers (`"format": "json"`) always include everything, and `"context": false` leaves out the surrounding code.

### Tests

With `"suite": "tests.tsv"`, `slop_focus` runs the tests whose programs include the functions' files, and lists the branches none of them reach:

```text
No test reaches:
  5:3 Pending (never matched)
```

It also names tests that fail or take too long (because they may have stopped early) and tests whose program can't be read.

## Check an edit before saving it

Suppose an agent wants to add a case to the type in [`examples/reply.slop`](../examples/reply.slop). It looks up the type first, with `{"symbols": ["Reply"], "file": "examples/reply.slop", "callers": true}`:

```text
examples/reply.slop:1-1 (revision fa7639a5a56c5cc7)
type Reply = Ok(usize) | Failed(Bytes) | Pending
Used by:
  examples/reply.slop:3:4: show names the type at 3:15

Also in examples/reply.slop:
  3: fn show(reply:Reply)->Unit
```

Then it calls `slop_preview_edit` with the revision it got:

```json
{"edits": [{"file": "examples/reply.slop", "revision": "fa7639a5a56c5cc7",
            "old_text": "| Pending", "new_text": "| Pending | Cancelled"}]}
```

```text
It doesn't compile. The compiler stops at the first mistake in each program, so there can be more. Nothing is saved.
examples/reply.slop:3:30: non-exhaustive match (missing examples/reply.slop.Cancelled)
    3 | fn show(reply:Reply)->Unit = match reply {
```

A syntax error comes with the two lines before and after it.

One call can include several edits, even across different files. Each edit replaces a whole file (`content`), one piece of text that appears once (`old_text` and `new_text`) or the body of a function (`symbol` and `body`).

The revision stands for the exact contents of the file. If somebody changed the file in the meantime, the edit is refused and the agent has to read it again. Only the first edit of a file needs a revision, and a new file has none.

By default, a preview checks types, ownership and effects, but not contracts, proofs or tests. Pass `"prove": true` to compare effects, contracts and proofs with the files on disk. That takes longer, and it needs code that compiles. A mistake that's already on disk is marked `also on disk`. It can hide a new one, because the compiler stops at the first mistake.

A preview never writes to your project. The agent saves the edit with its own tools.

## What an answer doesn't say

"It compiles" isn't a proof, and "no regressions" only compares two versions. The tools name what they couldn't check, such as a file that can't be read, or a generic function that nothing calls, which the edit could still break. The [limits of a receipt](receipt.md) and of [a comparison](changes.md) apply here too.

## What it can read and run

- The file tools only read and write inside the root, and read the standard library. Paths with `..` and links that lead outside are refused, and searches skip them. Searches also skip hidden files and folders (unless a visible link leads there) and files over 4 MiB. Previews skip them too. An outline or preview lists the files it couldn't read.
- If `--root` or `--std-root` is a link, the server follows it once, when it starts.
- Only `slop_rename` writes to your project, and only with `dry_run` set to false and the revision from a dry run. If a file changed since then, it writes nothing.
- `suite` runs your project's programs, just like `slop test`. They can do whatever their effects allow, even outside the root. Without `suite`, `slop_receipt` still compiles and runs functions that have a contract but no effects, to try them on generated inputs. Pass `"skip": ["inputs"]` to leave that out.
- `slop_changes` runs Git in the root. Git reads its own data and settings, wherever they are.
- Nothing loads Python modules from your project.

This keeps the tools within your project, but it isn't a sandbox. For example, another program could swap a folder for a link right between the check and the read. If you don't trust the code, run the server in a container.

## Speed

The server keeps what it has parsed. It reads every Slop file again for each question and compares the contents, not just times and sizes, so an answer is always about the files as they are now. These are median times in milliseconds:

| Question | apps: first | again | after an edit | repository: first | again | after an edit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `slop_outline` | 109 | 8 | 32 | 142 | 18 | 47 |
| `slop_focus` | 403 | 10 | 296 | 408 | 20 | 290 |
| `slop_refs` | 434 | 11 | 290 | 381 | 17 | 244 |
| `slop_preview_edit` | 2,326 | 130 | 139 | 3,192 | 118 | 126 |

`apps` has 97 files (1.0 MB), and the whole repository has 402 files (1.9 MB). "After an edit" means one file changed since the last question. The test machine (Ryzen 9 9900X3D) was busy with other work, so expect lower times on a quiet one. Receipts, `slop_changes` and previews with `prove` run new proofs each time and take seconds or more.

## For client authors

The server speaks JSON-RPC 2.0 over standard input and output, with one message per line. It supports protocol versions 2025-11-25, 2025-06-18, 2025-03-26 and 2024-11-05, and only offers tools.

- Only messages go to standard output. Standard error has one line per call with the time it took. If nobody reads that, lines are dropped.
- Calls run one after another. `ping` and `tools/list` are answered at once, even during a long call. `notifications/cancelled` stops a call, and it gets no answer.
- A tool that fails returns a result with `isError` and a reason the agent can read. Unknown tools and broken messages get a JSON-RPC error.
- After the input closes, the server answers the calls it already has and exits with 0. If the output is closed, it stops right away. After a signal, it stops its commands, removes temporary files and exits with 128 plus the signal number.
