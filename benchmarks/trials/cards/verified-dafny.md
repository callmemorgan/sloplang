# Dafny card: verified functions

## Answer and build
The task gives a file with a method or function, its contract and two gaps. Reply with one fenced code block that fills them. After the line `=== helpers` come your own types, functions, methods and lemmas with new names, or nothing. After the line `=== body` come the statements between the braces, without the signature. The file is checked with `dafny verify` from Dafny 4.11, where a warning is no failure, then compiled and tested. The contract can't be changed or weakened. `assume`, `expect`, `{:axiom}`, `{:verify false}`, `include`, `import` and `module` are refused.

## Input and output
A method gets its input as parameters and returns its result through named variables, as in `returns (r: int)`. It prints and reads nothing. Assign `r := ...` or write `return x;`. A changed argument is an `array<T>`. A `function` has one expression as its body, without loops or assignments.

## Types and arithmetic
- `int` and `nat` have no size limit. `nat` must not drop below zero. `real` is exact.
- A `newtype` such as `i32` in the example at the end is a limited type. The verifier proves that each result fits. Convert with `x as int` and `y as i32`, and calculate in `int` when a step can be too large.
- `/` and `%` follow Euclid. For a positive divisor `/` rounds down and `%` is never negative, so `-7 / 2` is `-4` and `-7 % 2` is `1`. The divisor must be proved nonzero.
- `==>`, `<==>`, `&&`, `||` and `!` work on `bool`. `0 <= i < n` chains comparisons. `==` compares sequences and datatypes by value.
- `if p then a else b` is an expression.
- `bv32` has bit operations such as `a & b` and `a << 3`.

```dafny
datatype Size = Size(wide: int, high: int)
datatype Lamp = Off | Broken | Level(n: int)

function Area(s: Size): int { s.wide * s.high }

function Next(l: Lamp): Lamp {
  match l
  case Level(n) => Level(if n < 9 then n + 1 else n)
  case _ => l
}
method Dimmer(l: Lamp) returns (r: Lamp)
  ensures r == l || r.Level?
{
  r := l;
  if l.Level? { r := Level(l.n - 1); }
}
```

## Control flow
- Declare with `var x := 1;` and assign with `x := x + 1;`. `a, b := b, a;` assigns both at once. Statements end with `;`.
- `if p { ... } else { ... }` and `match r { case Level(n) => ... case _ => ... }` are statements too.
- `for i := 0 to n` stops before `n` and knows `0 <= i <= n`. `for i := n downto 0` starts at `n - 1`. `while p` often needs `decreases m`, a value that shrinks and stays at zero or more. `invariant` clauses go before the `{`.
- `break;` and `return;` leave early. After a loop only its invariants, the false condition and the facts at each `break` are known.
- A method call is a statement of its own, `var h := Half(n);`. It can't stand inside an expression or a contract. A function can.

## Collections
- `seq<T>` is an immutable value with `|s|`, `s[i]`, `s[lo..hi]`, `s[i := x]`, `s + [x]` and `x in s`. A `string` is a `seq<char>`.
- `array<T>` is changed in place with `a[i] := x;`. It has `a.Length`, `new int[n]` and `a[..]`, which is its contents as a sequence.
- `set<T>`, `map<K, V>` and `multiset(s)` are values as well. `if k in m then m[k] else 0` reads a map and `m[k := v]` changes it.

## Contracts and proofs
- `forall i :: 0 <= i < |s| ==> s[i] > 0` and `exists i :: 0 <= i < |s| && s[i] == x` range over all integers, so give bounds.
- A caller knows only the contract of a method, but the whole body of a function.
- A loop forgets every variable that it changes, except for what its `invariant` clauses say. State lengths, contents and what stays the same.
- A method that writes to an array needs `modifies a`. `old(a[i])` is the element at entry. `old(a)` is only the reference, which never changes.
- A `lemma` is a method that proves its `ensures`. Call it as a statement, `Grows(n);`. A recursive call is an induction step.
- `assert p;` proves a fact and keeps it. `assert p by { ... }` gives the proof steps. `forall i | 0 <= i < n ensures P(i) { ... }` proves a claim for all `i`, and `calc { a; b; c; }` a chain of equal terms.
- `ghost var g := a[..];` remembers a value for proofs. A `ghost function` can't be used in code.
- The verifier doesn't try equalities between slices alone. Help with `assert s[..i + 1] == s[..i] + [s[i]];` or `assert s[..|s|] == s;`.

```dafny
function Twice(n: nat): nat { if n == 0 then 1 else 2 * Twice(n - 1) }

lemma Grows(n: nat)
  ensures Twice(n) > n
{
  if n > 0 { Grows(n - 1); }
}
method Fits(a: int, b: int, c: int) returns (r: bool)
  requires 0 <= a <= b && 0 <= c && b * c <= 1000
  ensures r
{
  assert a * c <= b * c by { assert (b - a) * c >= 0; }
  r := a * c <= 1000;
}
method Cool(a: array<int>, n: nat)
  requires n <= a.Length
  modifies a
  ensures forall j :: 0 <= j < a.Length ==> a[j] == old(a[j]) - (if j < n then 1 else 0)
{
  for i := 0 to n
    invariant forall j :: 0 <= j < a.Length ==> a[j] == old(a[j]) - (if j < i then 1 else 0)
  {
    a[i] := a[i] - 1;
  }
}
```

## Common mistakes
- `this invariant could not be proved to be maintained by the loop`: the invariant is wrong or too weak.
- `a postcondition could not be proved on this return path`: assert the parts before the end to find the missing one.
- `index out of range`: add the bounds or the length to the invariant.
- `cannot prove termination`: add a `decreases` clause.
- `assignment might update an array element not in the enclosing context's modifies clause`: only arrays listed in `modifies` or created in the method can change.
- `result of operation might violate newtype constraint`: calculate in `int`, then convert.
- A quantifier over a product or sum of indices may never be used. Assert the case that you need.

## Complete example
```dafny
newtype i32 = x: int | -0x8000_0000 <= x < 0x8000_0000
method dim(lamps: seq<i32>, top: i32) returns (r: seq<i32>)
  ensures |r| == |lamps|
  ensures forall i :: 0 <= i < |r| ==> r[i] == if lamps[i] > top then top else lamps[i]
```

The answer:

```
=== helpers
function Capped(n: i32, top: i32): i32 {
  if n > top then top else n
}
=== body
r := [];
for i := 0 to |lamps|
  invariant |r| == i
  invariant forall j :: 0 <= j < i ==> r[j] == Capped(lamps[j], top)
{
  r := r + [Capped(lamps[i], top)];
}
```
