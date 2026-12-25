# Two more commands

`dev focus` only reads. `dev rename` changes files. Copy these forms exactly: a wrong option prints 460 tokens or more.

| To get | Run | Tokens in a 400-line project |
| --- | --- | --- |
| Full text of `deep` and its direct callers | `dev focus deep --file main.slop --with-callers --all-files` | 190 (their files: 630) |
| Names of its direct and indirect callers | `dev focus deep --file main.slop --callers --transitive` | 20 |
| Full text of `deep`, signatures of what it calls, types involved | `dev focus deep --file model.slop` | 145 (its file: 430) |
| A new name everywhere | `dev rename deep is_deep --file model.slop` | 40 |

**Callers.** If the calling lines are enough, search (50 to 80). Keep `--file main.slop`: any other file silently hides callers. `deep` can live in any file, `pub` or not. If several files have a `deep`, write `model.slop.deep`. For a record `Bed` or variant `Clay`, but not a union `Soil`, you get the functions that build one. Search for what is left out: patterns, `use` lines, field reads and type mentions.

To pass a new parameter down from `main`, get the names, then search for their calls or read all with `--with-callers --transitive` (420, their files: 900).

**One function.** `--file` is the declaring file, or the name is "unknown". Each view repeats the types: for three functions, or a long one in `main.slop`, print the file.

**Edits.** This text is exact, except for shortened `use` lines. Focus tolerates type errors, not syntax or `use` errors.

**New variant.** Search for an existing variant: each `match` names it.

**Rename.** Also takes `Bed`, `Soil.Clay`, `Bed.area` or `deep.s` (parameter or local). `--file` must contain the name. `use` lines change, strings and comments do not. The program must compile, so rename first. `--preview` only prints a long diff.
