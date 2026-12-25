# Three more commands

`dev find` and `dev test` are cheaper, except here.

**Uses of a name.** `dev refs model.slop --symbol Bed.area` prints the declaration and every use. Name any file that has one.

- For calls, and places that build a record, `dev find 'deep('` or `'Bed('` shows the same lines for less.
- If several records have an `area`, `dev refs` costs half of `dev find .area`. Write `Bed.area`, not `area`.
- If several files declare a `deep`, you get only the one your file sees. It also finds `deep` passed as a value.
- `--callers` prints one line per function: `plan.slop:12:4: dig calls it at 14:7, 20:9`. Past three uses, it costs a third less than `dev find`, without the calls.
- Type errors are fine. After a syntax error, it skips files and says so.

**What fits.** If you don't know a value's type or where to get it, put `_` in place of the whole expression. `dev holes plan.slop` prints the type and the locals, fields and imported functions that fit: 50 to 200 tokens.

- If you know the type, `dev find '->Soil'` saves an edit and also shows functions not imported yet.
- Skip it for `usize`: 300 tokens, cut off after 20 names.
- An unused `let x=_` lists nothing. Only `_?` lists functions that need `?`.
- Any other error in the file or its imports hides it.

**What your tests miss.** `dev cover --suite mine.tsv --since HEAD` lists branches on changed lines that no test reached, as in `12:2  if n>9  never true`: 200 tokens, up to 40 seconds.

- If your change has several branches, run it once after `dev test mine.tsv` passes. Otherwise skip it.
- `never false` where the program picks your feature is normal.
- `dev cover --function deep` or `--variant Clay` checks tests.tsv. Without a filter, the report is too long for a reply. `--all` triples it.
