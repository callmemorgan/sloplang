# clamp: the proofs. Each one puts the answers of the two tests into the
# program and lets it compute.

import Base
import ./main.bend as Clamp
import ./LAWS.bend as Laws

# the program, for any answers to its tests
def given(x: Nat, lo: Nat, hi: Nat, below: Bool, above: Bool) -> Nat:
  Bool.pick(Nat, below, lo, Bool.pick(Nat, above, hi, x))

def Laws.below(x, lo, hi, ok, b):
  %b : {given(x, lo, hi, _, (x > hi : Nat)) == lo : Nat}
  {==}

def Laws.inside(x, lo, hi, b, a):
  %b : {given(x, lo, hi, _, (x > hi : Nat)) == x : Nat}
  %a : {given(x, lo, hi, False{}, _) == x : Nat}
  {==}

# a value above hi isn't below lo, because lo is at most hi
def not_below(x: Nat, lo: Nat, hi: Nat, ok: {True{} == (lo <= hi : Nat) : Bool}, a: {True{} == (x > hi : Nat) : Bool}) -> {False{} == (x < lo : Nat) : Bool}:
  match x lo hi:
    case 0n 0n _:
      {==}
    case 1n+_ 0n _:
      {==}
    case _ 1n+l 0n:
      %ok : Bool.pick(Type, _, Unit, {False{} == (x < 1n+l : Nat) : Bool})
      Unit{}
    case 0n 1n+_ 1n+_:
      Equal.sym(Bool, True{}, False{}, a)
    case 1n+p 1n+l 1n+h:
      not_below(p, l, h, ok, a)

def Laws.above(x, lo, hi, ok, a):
  %not_below(x, lo, hi, ok, a) : {given(x, lo, hi, _, (x > hi : Nat)) == hi : Nat}
  %a : {given(x, lo, hi, False{}, _) == hi : Nat}
  {==}
