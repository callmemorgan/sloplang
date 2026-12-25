# largest: the proofs, by induction on the list. Facts about larger go by
# induction on its two numbers, so they hold for any way to compute it.

import Base
import ./main.bend as Max
import ./SPEC.bend as Spec
import ./LAWS.bend as Laws

# the larger one is at least a
def first(a: Nat, b: Nat) -> {Nat.is_ge(Max.larger(a, b), a) == True{} : Bool}:
  match a b:
    case 0n 0n:
      {==}
    case 0n 1n+_:
      {==}
    case 1n+p 0n:
      Nat.ge_refl(p)
    case 1n+p 1n+q:
      first(p, q)

# a bound on x stays one when it grows
def grow(h: Nat, m: Nat, x: Nat, e: {Nat.is_ge(m, x) == True{} : Bool}) -> {Nat.is_ge(Max.larger(h, m), x) == True{} : Bool}:
  match h m x:
    case 0n 0n _:
      e
    case 0n 1n+_ _:
      e
    case 1n+_ 0n 0n:
      {==}
    case 1n+a 0n 1n+b:
      %e : Bool.pick(Type, _, {Nat.is_ge(a, b) == True{} : Bool}, Unit)
      Unit{}
    case 1n+_ 1n+_ 0n:
      {==}
    case 1n+a 1n+b 1n+c:
      grow(a, b, c, e)

def Laws.bound(xs, x, i):
  match xs i:
    case Nil{} e:
      match e:
    case h <> t Inl{e}:
      %e : {Nat.is_ge(Max.larger(_, Max.largest(t)), x) == True{} : Bool}
      first(x, Max.largest(t))
    case h <> +t Inr{r}:
      grow(h, Max.largest(t), x, Laws.bound(t, x, r))

# whatever holds for a and for b holds for the larger one
def either(a: Nat, b: Nat, -P: Nat -> Type, pa: P(a), pb: P(b)) -> P(Max.larger(a, b)):
  match a b:
    case 0n 0n:
      pb
    case 0n 1n+_:
      pb
    case 1n+_ 0n:
      pa
    case 1n+p 1n+q:
      either(p, q, n => P(1n+n), pa, pb)

def Laws.occurs(t, h):
  match t h:
    case Nil{} 0n:
      Inl{{==}}
    case Nil{} 1n+_:
      Inl{{==}}
    case x <> +r _:
      either(h, Max.largest(x <> r), n => Spec.In(n, h <> x <> r), Inl{{==}}, Inr{Laws.occurs(r, x)})
