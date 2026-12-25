// a type with no member left is narrowed again in a loop
type S = { kind: "a"; a: number } | { kind: "b"; b: string };
declare function next(s: S): S; declare const u: unknown;
function f0(s: S) {
  if (typeof s === "string") {
    if ((s)) { }
  } else {
    if (s.kind === "a") {
      switch (s.kind) { }
      for (const e of [1]) {
        if ((u || e) && s.kind === "b") { s; }
      }
    }
  }
}
