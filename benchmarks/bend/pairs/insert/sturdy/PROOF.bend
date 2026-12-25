# insert: the proofs, by induction on the list.

import Base
import ./main.bend as Insert
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws

# whatever holds for both places holds for the choice, by induction on its
# numbers
def either(x: Nat, h: Nat, -a: +List<Nat>, -b: +List<Nat>, -P: +List<Nat> -> Type, first: {True{} == (x <= h : Nat) : Bool} -> P(a),
  later: {True{} == (h <= x : Nat) : Bool} -> P(b)) -> P(Insert.before(+List<Nat>, x, h, a, b)):
  match x h:
    case 0n 0n:
      first({==})
    case 0n 1n+_:
      first({==})
    case 1n+_ 0n:
      later({==})
    case 1n+p 1n+q:
      either(p, q, a, b, P, first, later)

def Laws.added(xs, x):
  match xs:
    case Nil{}:
      {==}
    case +h <> +t:
      either(x, h, x <> h <> t, h <> Insert.insert(x, t), ys => Spec.With(x, h <> t, ys), _ => Inl{{==}}, _ => Inr{({==}, Laws.added(t, x))})

def ordered(xs: +List<Nat>, -lo: Nat, +x: Nat, l: {True{} == (lo <= x : Nat) : Bool}, s: Spec.Sorted(lo, xs)) -> Spec.Sorted(lo, Insert.insert(x, xs)):
  match xs:
    case Nil{}:
      (l, Unit{})
    case +h <> +t:
      (lh, st) = s
      either(x, h, x <> h <> t, h <> Insert.insert(x, t), ys => (Spec.Sorted(h, t) -> Spec.Sorted(lo, ys)),
        e => r => (l, (e, r)), e => r => (lh, ordered(t, h, x, e, r)))(st)

def zero_le(n: Nat) -> {True{} == (0n <= n : Nat) : Bool}:
  match n:
    case 0n:
      {==}
    case 1n+_:
      {==}

def Laws.sorted(xs, x, s):
  ordered(xs, 0n, x, zero_le(x), s)
