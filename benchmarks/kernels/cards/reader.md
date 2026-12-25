# Reading by name

You read this project by function and type, not by file. Only `dev focus` prints what is inside a function.

1. Learn the names. Search for a word from the request, or print a file with `dev show model.slop`. Each match in `dev find` shows the function or type that it is in.
2. `dev focus deep Bed` prints both whole, then the signatures of what they call and the types they use. You don't need to know the file.
3. Edit from that text. It is exact, except for shortened `use` lines, which `dev show` prints in full.

| To get | Run |
| --- | --- |
| Whole functions or types | `dev focus deep Bed` |
| Also every function that calls `deep`, whole | `dev focus deep --with-callers` |
| Only the names of its direct and indirect callers | `dev focus deep --callers --transitive` |
| `use` lines, types, comments and signatures of a file | `dev show model.slop` |
| A new name everywhere | `dev rename deep is_deep --file model.slop` |

If several files declare `deep`, write `model.slop.deep`. For a record `Bed` or variant `Clay`, but not a union `Soil`, callers are the functions that build one. Search for patterns, field reads and type mentions. For a new variant, search for an existing one: each `match` names it.

Focus tolerates type errors, not syntax or `use` errors. After such an error, `dev check` shows where it is.

**Rename.** Also takes `Bed`, `Soil.Clay`, `Bed.area` or `deep.s` (parameter or local). `--file` must contain the name. `use` lines change, strings and comments do not. The program must compile, so rename first.
