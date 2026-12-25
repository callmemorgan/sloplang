# clamp: the proofs, by induction on the three numbers. With f, a claim
# follows from the one for their predecessors.

import Base
import ./main.bend as Clamp
import ./LAWS.bend as Laws

# evidence that a match can refute when b computes to False{}
def Is(b: Bool) -> Type:
  match b:
    case True{}:
      Unit
    case False{}:
      Empty

def yes(-b: Bool, e: {True{} == b : Bool}) -> Is(b):
  %e : Is(_)
  Unit{}

def no(-b: Bool, e: {False{} == b : Bool}) -> Is(Bool.not(b)):
  %e : Is(Bool.not(_))
  Unit{}

def zero(n: Nat) -> Is((0n <= n : Nat)):
  match n:
    case 0n:
      Unit{}
    case 1n+_:
      Unit{}

def low(x: Nat, lo: Nat, hi: Nat, -f: Nat -> Nat, ok: Is((lo <= hi : Nat)), b: Is((x < lo : Nat))) -> {Clamp.choose(Nat, x, lo, hi, f(lo), f(hi), f(x)) == f(lo) : Nat}:
  match x lo hi:
    case _ 0n _:
      match b:
    case _ 1n+_ 0n:
      match ok:
    case 0n 1n+_ 1n+_:
      {==}
    case 1n+p 1n+l 1n+h:
      low(p, l, h, n => f(1n+n), ok, b)

def high(x: Nat, lo: Nat, hi: Nat, -f: Nat -> Nat, ok: Is((lo <= hi : Nat)), a: Is((x > hi : Nat))) -> {Clamp.choose(Nat, x, lo, hi, f(lo), f(hi), f(x)) == f(hi) : Nat}:
  match x lo hi:
    case 0n _ 0n:
      match a:
    case 0n _ 1n+_:
      match a:
    case 1n+_ 0n 0n:
      {==}
    case 1n+_ 1n+_ 0n:
      match ok:
    case 1n+0n 0n 1n+0n:
      match a:
    case 1n+0n 0n 1n+1n+_:
      match a:
    case 1n+1n+p 0n 1n+h:
      +g = h
      high(1n+p, 0n, g, n => f(1n+n), zero(g), a)
    case 1n+p 1n+l 1n+h:
      high(p, l, h, n => f(1n+n), ok, a)

def mid(x: Nat, lo: Nat, hi: Nat, -f: Nat -> Nat, b: Is(Bool.not((x < lo : Nat))), a: Is(Bool.not((x > hi : Nat)))) -> {Clamp.choose(Nat, x, lo, hi, f(lo), f(hi), f(x)) == f(x) : Nat}:
  match x lo hi:
    case 0n 0n 0n:
      {==}
    case 0n 0n 1n+_:
      {==}
    case 0n 1n+_ _:
      match b:
    case 1n+_ _ 0n:
      match a:
    case 1n+0n 0n 1n+0n:
      {==}
    case 1n+0n 0n 1n+1n+_:
      {==}
    case 1n+1n+p 0n 1n+h:
      mid(1n+p, 0n, h, n => f(1n+n), Unit{}, a)
    case 1n+p 1n+l 1n+h:
      mid(p, l, h, n => f(1n+n), b, a)

def Laws.below(x, lo, hi, ok, b):
  low(x, lo, hi, n => n, yes((lo <= hi : Nat), ok), yes((x < lo : Nat), b))

def Laws.above(x, lo, hi, ok, a):
  high(x, lo, hi, n => n, yes((lo <= hi : Nat), ok), yes((x > hi : Nat), a))

def Laws.inside(x, lo, hi, b, a):
  mid(x, lo, hi, n => n, no((x < lo : Nat), b), no((x > hi : Nat), a))
