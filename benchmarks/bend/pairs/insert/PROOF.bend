# insert: the proofs, by induction on the list. A step takes any answer c
# to the test x <= h.

import Base
import ./main.bend as Insert
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws

# the program at a list h <> t, for any answer to its test
def given(c: Bool, +x: Nat, +h: Nat, +t: +List<Nat>) -> +List<Nat>:
  Bool.pick(+List<Nat>, c, x <> h <> t, h <> Insert.insert(x, t))

# x comes first or joins the tail
def place(-x: Nat, -h: Nat, -t: +List<Nat>, c: Bool, rest: Spec.With(x, t, Insert.insert(x, t))) -> Spec.With(x, h <> t, given(c, x, h, t)):
  match c:
    case True{}:
      Inl{{==}}
    case False{}:
      Inr{({==}, rest)}

def Laws.added(xs, x):
  match xs:
    case Nil{}:
      {==}
    case +h <> +t:
      place(x, h, t, (x <= h : Nat), Laws.added(t, x))

# if a isn't at most b, then b is at most a
def flip(a: Nat, b: Nat, e: {False{} == (a <= b : Nat) : Bool}) -> {True{} == (b <= a : Nat) : Bool}:
  match a b:
    case 0n 0n:
      {==}
    case 0n 1n+_:
      Equal.sym(Bool, False{}, True{}, e)
    case 1n+_ 0n:
      {==}
    case 1n+p 1n+q:
      flip(p, q, e)

# both places for x keep the order
def step(-lo: Nat, x: Nat, h: Nat, -t: +List<Nat>, s: Spec.Sorted(lo, h <> t), l: {True{} == (lo <= x : Nat) : Bool}, c: Bool, e: {c == (x <= h : Nat) : Bool},
  rest: Spec.Sorted(h, t) -> {True{} == (h <= x : Nat) : Bool} -> Spec.Sorted(h, Insert.insert(x, t))) -> Spec.Sorted(lo, given(c, x, h, t)):
  (lh, st) = s
  match c:
    case True{}:
      (l, (e, st))
    case False{}:
      (lh, rest(st, flip(x, h, e)))

def ordered(xs: +List<Nat>, -lo: Nat, +x: Nat) -> Spec.Sorted(lo, xs) -> {True{} == (lo <= x : Nat) : Bool} -> Spec.Sorted(lo, Insert.insert(x, xs)):
  match xs:
    case Nil{}:
      s => l => (l, Unit{})
    case +h <> +t:
      s => l => step(lo, x, h, t, s, l, (x <= h : Nat), {==}, ordered(t, h, x))

def zero_le(n: Nat) -> {True{} == (0n <= n : Nat) : Bool}:
  match n:
    case 0n:
      {==}
    case 1n+_:
      {==}

def Laws.sorted(xs, x, s):
  ordered(xs, 0n, x)(s, zero_le(x))
