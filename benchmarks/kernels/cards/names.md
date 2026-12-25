# Reading by name

1. Search for a word from the request with `dev find`.
2. Print all functions that you will change with one `dev focus`. It finds their files.
3. Edit from that text, which is exact. For a small change, one `dev find` line without `model.slop:9 deep:` or indentation works as the old text.

| To get | Run | Tokens |
| --- | --- | --- |
| Lines with an exact text, such as calls | `dev find '"deep"'`, `dev find 'deep('` | 30 a line |
| A signature or one-line type | `dev find 'fn deep('`, `dev find 'type Bed '` | 30 |
| Whole functions or types, with the signatures, types and `use` lines around them | `dev focus deep Bed` | 50 to 1,000 each, first time 300 more |
| Only the functions, as examples | `dev focus deep dig --no-context` | 50 to 1,000 each |
| Also the names of direct callers | `dev focus deep --callers` | 25 more a caller |
| A file without function bodies | `dev show model.slop` | 100 to 2,000 |

- What is around a function is printed once per task, and again if it changes. Functions that you name are always printed whole, so don't ask twice, even after an edit.
- Give up to 12 names at once, fewer if the functions are long.
- `deep` prints every `deep` in the project, `model.slop.deep` just one. Other commands need the whole path.
- Put options last. Older options, such as `--with-callers`, print 500 tokens of help. `--file` misses callers.
- For a variant or field, `--callers` lists users of the whole type. Use `dev find Clay` or `dev find .area`.
- Type errors are fine. A syntax error hides its file. Like a wrong `use`, it also hides callers.

**Rename.** `dev rename deep is_deep --file model.slop` changes every use, for 50 tokens. Also takes `Soil.Clay`, `Bed.area` or `deep.s` (parameter or local). The program must compile.

**Holes.** Put `_` in place of a whole expression. `dev holes plan.slop` prints its type and the locals, fields and imported functions that fit: up to 350 tokens. If you know the type, `dev find ')->Soil'` saves the edit. Other errors in the file or its imports hide the list.
