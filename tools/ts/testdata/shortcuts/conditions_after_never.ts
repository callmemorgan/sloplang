// several paths share a condition after a call that never returns
class K1 { p1 = 1; same = "s" as string | number }
class K2 { p2 = ""; same?: string }
declare function fail(): never;
function f(k: K1 | K2 | null, s: { a: 1 } | { b: 1 }, u: boolean) {
  fail();
  if (k instanceof K1) { }
  while ("b" in s) { }
  if (u) { }
  const p: never = k?.same;
}
