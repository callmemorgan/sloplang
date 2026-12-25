# See what fits

Write `_` where you haven't decided on an expression yet. `slop holes` tells you which type that place needs and what you could write there. It checks every suggestion with the compiler first and never changes your file.

Run [`make check`](../README.md#build-and-run) first. This command also needs Python 3.11 or later.

Save this as `slowest.slop`:

```slop
type Row = {name:Bytes,ms:usize}

fn slowest(in rows:[Row])->usize !{} = {
  let mut most=0
  for i in 0..rows.len {
    if rows[i].ms>most then { most=_ } else ()
  }
  most
}
```

```console
$ ./slop holes slowest.slop
slowest.slop:6:36: usize in slowest
  i                 loop variable
  most              local
  rows.len          length
  rows[_].ms        field
  rows[_].name.len  length
  slowest(rows)     function  slowest(in rows:[Row])->usize
  Effects allowed: none
```

The place needs a `usize`. A `_` inside a suggestion is a part you still have to fill in. For a call or constructor, the last column shows what it takes. The last line only appears if the function, or the callback you're writing, limits its effects. Here that rules out any call that allocates or prints.

A file can have several holes, and it doesn't need a `main`. The rest of the file has to compile. If it doesn't, `slop holes` shows you what to fix first.

## When a value can't go there

If a local has the right type but can't be used, the report says why. Here `first` still borrows `rows`:

```slop
fn add(mut rows:Vec[usize])->Unit = rows.push(1)
fn count()->usize = {
  let mut rows=Vec[usize]()
  let first=rows.view()
  add(mut _)
  first.len
}
```

```console
$ ./slop holes count.slop
count.slop:5:11: Vec[usize] in count
  no name here fits
  not first: cannot borrow an immutable place
  not rows: cannot mutate an owner with a live view
    line 4: view 'first' borrows 'rows' here
    line 7: view 'first' stays live until this block ends
```

A local that has to give up its value shows as `move(rows)`.

## Read the type

| Report | Meaning |
| --- | --- |
| `usize in total` | The place itself needs this type |
| `usize in total, because of line 9` | Line 9 uses the value in a way that needs this type |
| `integer in total` | More than one integer type works. `number` means that `f64` works too |
| `Result[usize,_] in total` | Nothing decides the part shown as `_` |
| `Row in total, or another type` | This is a guess that compiles. Others might too |
| `any type in total` | Nothing in the file depends on the type |

The report shows a slice like `[Row]` as `Vec[Row]`, and `[u8]` as `Bytes`.

If the line that decides the type is in another file, the report names that file.

If the file doesn't import the type, the report includes the `use` line you need to add.

## What it suggests

- Locals and parameters, starting with the nearest.
- Their fields, lengths and elements, up to four steps away, as in `world.garden.beds[_].id`.
- `true`, `false`, `Ok(_)`, `Err(_)`, an empty vector and a lambda.
- Constructors and functions the file declares or imports, and parameters that are functions themselves. When a function borrows an argument, the report shows up to three locals that could go there.

It doesn't suggest literals, operators or built-in functions. If more than 60 functions return the right type, or more than 40 places inside your locals have it, it tries the likeliest ones and tells you how many it skipped. Pass `--all` to try the rest. The report prints up to 20 suggestions for each hole, and `--json` includes all of them.

These checks cover types, ownership and effects, the same as a build with `--no-verify`. They don't run proofs, so a suggestion can still break a contract.

## Where a hole can't go

- In place of a type, field, function name or match label, or just before a dot or bracket, as in `_.len` or `_[0]`. Put `_` in place of the whole expression instead.
- In a contract, such as `requires n>_`.
- In a standard library file that only compiles when another file imports it, such as `std/fs.slop`.

Sometimes nothing in the file says enough about a type, such as when a generic function gets its type argument from the hole. In that case, the report says it can't tell what fits. Giving a local a type, as in `let rows:Vec[Row]=_`, usually helps.

The compiler skips a generic function until something calls it. To check one, `slop holes` tries a type without any operators, then a number. If neither compiles, it uses the types from your own calls. If there are none, it tells you that nothing calls the function with a known type yet.

`_` doesn't compile in code that your program uses, so you can't run into an unfinished expression by accident. The exception is code where you've used `_` as a name yourself, as in `let _=log("start")`. After that, `_` refers to that local and isn't a hole.

## Use it from an editor or agent

```sh
./slop holes slowest.slop --json
```

```json
{"version":1,"file":"/…/slowest.slop","holes":[
 {"file":"/…/slowest.slop","line":6,"column":36,"start":152,"end":153,"function":"slowest","type":"usize","assumed":false,
  "use":null,"effects":[],"fits":[{"text":"i","kind":"loop variable"}, …],"blocked":[],"unchecked":0,"imports":[],
  "names":[{"name":"rows","kind":"parameter","type":"Vec[Row]"}, …]}]}
```

- `start` and `end` are byte offsets, as in [Focus](focus.md#positions-and-revisions).
- `type` is `null` if any type works. `assumed` is true when `type` is a guess.
- `use` is the place that decided the type, if it wasn't the hole itself. It can be in another file.
- `effects` is `null` if any effect is allowed.
- `blocked` lists locals that can't be used, each with a `message` and `related` places.
- Each call or constructor in `fits` that takes a value also has a `signature`, such as `slowest(in rows:[Row])->usize`.
- `unchecked` counts the places and functions that weren't tried.
- `imports` lists the types the file would need to import, each with `name` and `from`.
- `names` lists every local in scope with its type, whether or not it fits. The type is `null` if it isn't known, such as when it depends on another hole.

By default, `slop holes` looks for imports in the file's folder. Inside a Git repository, it can also use the nearest parent folder where every import can be found, up to the repository root. Pass `--root DIR` to set the root folder, or `--std-root DIR` to use a different standard library.

| Status | Meaning |
| --- | --- |
| 0 | The report is on stdout. A file without holes also gives 0 |
| 1 | Something else has to be fixed first. The reason is on stderr |
| 2 | The command was wrong, the compiler is missing or the report couldn't be written |
| 130 or 141 | The command was interrupted, or nothing was reading its output |

With `--json`, an error is a single JSON object on stderr with `category`, `code` and `message`, plus `file`, `line`, `column`, `start` and `end` when there's a specific location. A missing or unknown option gives plain text instead.

[The tests](test_holes.py) take a local out of every function in the examples and check that it's suggested again.
