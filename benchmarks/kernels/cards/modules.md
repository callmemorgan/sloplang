# Modules

Even in one folder, a file sees another's names only through `use`. No `mod`, `::`, `as`, `*` or `model.deep(s)`.

```slop
// model.slop
pub type Soil = Sand | Clay(u32)
pub type Bed = {area:u32,soil:Soil}
pub fn deep(s:Soil)->Bool = s!=Sand

// plan.slop
use model.{Bed,Soil,deep}
fn clay_bed(n:u32)->Bed = Bed(n,Clay(9))
```

- `pub` goes only before `fn` or `type`. It exports all fields and variants, and can only expose `pub` types.
- List types, never variants: `Soil`, not `Clay`.
- `Bed` does not bring `Soil`. Without `Soil`, `Clay(9)`, `Sand =>` and `s:Soil` are "unknown". `b.area` and `deep(b.soil)` work without it.
- No re-exports: import from the declaring file.
- A new field or variant changes no `use` line, unless a file now names another type, like `Mix` in `Loam(Mix(1,2))`.
- A new variant can clash wherever its type is listed. Unlisted names never clash.
- Cycles, `use main.{f}` and unused imports work.
