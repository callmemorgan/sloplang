# Find where a name is used

`slop refs` shows where something is declared and every place that refers to it, across all your Slop files. It understands imports and scopes, so comments, strings and other things with the same name never show up.

```sh
./slop refs FILE --symbol NAME            # by name
./slop refs FILE:LINE:COLUMN              # by place
./slop refs FILE --symbol NAME --callers  # the functions that use it
```

`FILE` can be any file that declares or uses the name. The first line of the result is the declaration, and each line after it is one reference:

```text
$ ./slop refs examples/reply.slop --symbol Failed
examples/reply.slop:1:26: variant Reply.Failed: type Reply = Ok(usize) | Failed(Bytes) | Pending
examples/reply.slop:5:3: match in show: Failed(message) => print_line(message),
examples/reply.slop:11:8: call in main: show(Failed("offline"))
2 references in 1 file
```

Each reference says what happens there. It can be an `import`, a `call`, a `match`, a `write` to a field or local, a `type`, a `contract` or another use of its `value`. You also see the function it's in.

## Find callers

With `--callers`, you get one line for each function or type that uses the name, showing the line and column of each use:

```text
$ ./slop refs examples/reply.slop --symbol show --callers
examples/reply.slop:3:4: function show: fn show(reply:Reply)->Unit = match reply {
examples/reply.slop:9:4: main calls it at 10:3, 11:3, 12:3
1 function uses it
```

These are direct uses. To follow callers of callers, use [Focus](focus.md#follow-callers-across-files).

## Say which one you mean

A name can mean several things in one file. In that case, `slop refs` lists them. Rerun with the one you want:

```text
$ ./slop refs examples/calculator.slop --symbol n
slop refs: n has 3 meanings here. Choose one
  examples/calculator.slop:9:11	local examples/calculator.slop.number.n
  examples/calculator.slop:18:11	local examples/calculator.slop.product.n
  examples/calculator.slop:24:11	local examples/calculator.slop.sum.n
$ ./slop refs examples/calculator.slop:9:11
```

You don't have to count columns. `FILE:LINE --symbol NAME` finds the name on that line, and `--symbol OWNER.NAME` finds a field, variant, parameter or local, such as `Reply.Failed` or `product.n`.

## Where it looks

By default, `slop refs` searches the file's Git repository, or just the file's own folder outside a repository. Choose another folder with `--root DIR`, and another standard library with `--std-root DIR`. If it finds nothing, it says which folder it searched.

Hidden files and folders are left out unless `FILE` is inside one.

Slop still reads declarations and signatures across imports, but to find uses of a name it only looks inside functions that mention that name. If a file contains a `_` hole, Slop checks all its functions because the hole can affect type inference.

The files have to parse and their imports have to exist, but they don't have to compile. So you can use it in the middle of an edit. If a file that seems to use the name can't be read, `slop refs` warns about it and still shows the rest. In a generic function, Slop can't always tell which record a field belongs to. Those places are marked `maybe`. So are uses of a variant called `Ok` or `Err`, because the same name can build a `Result`. If a file uses the name without declaring or importing it, you get a warning.

Names built into the language, such as `print_num`, have no declaration, so `slop refs` can't look them up.

## Use it in a script

`--json` prints one object with the `symbol`, `name`, `kind`, `file`, `line`, `column` and `text` of the declaration, the `root` that was searched and the files it `skipped`. `references` has a row for each place, with the same position fields, the byte offsets `start` and `end`, the `use` and the function it's `in`. `certain` is `false` where the text output says `maybe`. With `--callers`, there's a list of `callers` instead, each with its `uses`.

The exit code is 0 if the name was found, even if nothing refers to it. It's 1 if the name can't be found or has several meanings, and 2 if an option is wrong.
