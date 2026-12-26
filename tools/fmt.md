# Format Slop files

`slop fmt` gives a file consistent spacing and indentation. It changes only spaces, tabs, blank lines and line endings. Formatting a file twice gives the same bytes as formatting it once.

Run [`make check`](../README.md#build-and-run) first to build it.

```sh
./slop fmt examples/hello.slop         # rewrite one file
./slop fmt examples std                # rewrite every .slop file in two directories
./slop fmt --check examples            # list the files that would change
./slop fmt --diff examples/stream.slop # show the changes
./slop fmt < examples/hello.slop       # write the result to stdout
```

| Command | Status 0 | Status 1 | Status 2 |
| --- | --- | --- | --- |
| `slop fmt PATH ...` | Every file is now formatted | | A file could not be read, formatted or saved |
| `--check`, `--diff` | Nothing would change | Something would change | A file could not be read or formatted |
| `slop fmt < FILE` | The result is on stdout | The input has an error. Nothing is printed to stdout | The input is over 16 MiB or nested too deeply, or the output could not be written |

An error names the file, line and byte column, such as `draft.slop:3:1: expected )`. The other files are still formatted.

An empty parameter list like `fn f()` is fine, but a type argument list like `Vec[]` needs a type. A writable slice argument needs both bounds, as in `mut xs[lo..hi]`. You can assign to `xs[i]`, but you can't assign to a slice or call a method directly on one.

In a directory, `slop fmt` looks for names ending in `.slop`. It skips symbolic links and names that start with a dot. A file or link that you name yourself is always read.

## What it changes

```slop
fn charge( price count:u32 , fee:u32 )->Result[u32,Overflow]!{}=
      ( price*?count )? +? fee

fn first(in xs:[ u32 ])->u32 = {
    let mut i = 0
    while i<xs.len&&xs[ i ]==0 decreases xs.len-i { i = i + 1 }
    if i==xs.len then { 0 } else { xs[i] }
}
```

becomes

```slop
fn charge(price count:u32,fee:u32)->Result[u32,Overflow] !{} =
  (price *? count)? +? fee

fn first(in xs:[u32])->u32 = {
  let mut i=0
  while i<xs.len && xs[i]==0 decreases xs.len-i { i=i+1 }
  if i==xs.len then { 0 } else { xs[i] }
}
```

- **Line breaks stay where you put them.** The formatter never joins or splits a line. One blank line can stay between two lines of code. Extra blank lines are removed, along with blank lines right inside brackets.
- **Indentation follows the structure.** Two spaces per level is the default. If most first-level lines in a file use one space, the file keeps one space per level, like [the compiler](../compiler/parser.slop).
- **A continued line goes one level in.** A condition or a signature goes two levels in, so it stands apart from the block below it.
- **Spaces show how operators group.** `|>`, `||`, `&&`, `|`, `==>` and the [overflow policies](../design/card.md#choose-an-overflow-policy) such as `+?` get spaces. So do `&` and `^` next to a shift or arithmetic. Any other operator gets spaces only if one of its operands contains a spaced operator outside parentheses. That gives `flags&mask==0`, `flags & 1<<bit != 0` and `(a || b)==c`.
- **Assignments are tight**, as in `let n=0`. Most Slop code is already written this way. Spaces around `=` would cost 0.8% more tokens across this repository.
- **Comments keep their text.** A comment on its own line aligns with the code below it. The last comment in a block aligns with the other lines in that block. A comment after code gets one space before it.

There are no options for style.

## Why it is safe to run

The formatter is [a Slop program](fmt.slop) that shares the compiler's [tokenizer](../compiler/tokenizer.slop). It reads stdin and writes stdout. [A short Python script](fmt.py) handles paths and options.

The compiler's parser looks at each token and at whether a line break comes before it. It never looks at the size of a gap. Before printing anything, the formatter reads its own result back and checks that every token, comment and line break is still there. If anything is missing, it prints an error and leaves your file alone.

When rewriting a file, `slop fmt` saves the result next to it first. It then checks that the original has not changed and swaps the two in one step. The owner, permissions and extended attributes stay the same. If you stop it halfway, you have either the old file or the new one. After a crash or a power cut you may also find a `.slop-fmt-` file, which you can delete. A file that is already formatted is not touched. If the file has other hard links, they keep the old contents.

The formatter checks syntax only as far as it needs to. A file it accepts can still fail to compile.

[The tests](test_fmt.py) format every Slop file in this repository and compare the compiler's syntax trees before and after. They also change the spacing at random and expect the same result. Hundreds of edited programs check that the formatter reads whatever the compiler does. If you add syntax to [the parser](../compiler/parser.slop), teach it to the formatter too.
