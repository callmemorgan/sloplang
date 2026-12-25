# Finding what fits

Put `_` in place of a whole expression. `dev holes plan.slop` prints the type and fitting names for every `_` in that file. A fit can be wrong.

**Search first.** `dev find 'fn deep'`, `'type Soil'` or `'->u32'` (with the quotes) costs 20 tokens a match and shows argument types, even of functions not imported. A hole shows just `deep(_)`, adds two steps and costs 20 to 80 (long files: up to 200). Use one only if you have no type or name to search for.

- Put `_` where other code sets its type: `deep(_)`, `Bed(n,_)`. An unused `let n=_` lists nothing.
- Functions that need `?` appear only for `_?`.
- Never listed: functions not imported, `g.beds[i]`, numbers, strings, operators, built-ins.
- Finish other changes first: an error in this file, or an error or `_` in an import, hides the list.
