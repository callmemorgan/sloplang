# The next number, or 0 after the largest. One def serves every width, since
# a word's width n is part of its type.

import Base
import ./words.bend as W

def next(n: Nat, x: Word(n)) -> Word(n):
  Word.inc(n, x)

def next16(x: Word(16n)) -> Word(16n):
  next(16n, x)

# U32.inc is this step on 32 bits and one machine instruction when compiled
def next32(x: U32) -> U32:
  U32.inc(x)

# what next promises: x + 1, or 0 when x is the largest number
def succ(+n: Nat, +x: Word(n)) -> Nat:
  Bool.pick(Nat, Cmp.is_eq(Word.cmp(n, x, W.ones(n))), 0n, 1n+Word.to_nat(n, x))

# LAW: next keeps that promise for every width
law next_spec:
  for +n: Nat
  for +x: Word(n)
  {succ(n, x) == Word.to_nat(n, next(n, x)) : Nat}

# LAW: so does next16
law next16_spec:
  for +x: Word(16n)
  {succ(16n, x) == Word.to_nat(16n, next16(x)) : Nat}

# LAW: and next32
law next32_spec:
  for +x: U32
  {Bool.pick(Nat, U32.is_eq(x, 4294967295), 0n, 1n+U32.to_nat(x)) == U32.to_nat(next32(x)) : Nat}

# proof
# -----

def even_max(c: Cmp) -> {False{} == Cmp.is_eq(Word.cmp.fin(False{}, True{}, c)) : Bool}:
  match c:
    case LT{}:
      {==}
    case EQ{}:
      {==}
    case GT{}:
      {==}

def odd_max(c: Cmp) -> {Cmp.is_eq(c) == Cmp.is_eq(Word.cmp.fin(True{}, True{}, c)) : Bool}:
  match c:
    case LT{}:
      {==}
    case EQ{}:
      {==}
    case GT{}:
      {==}

def pick_double(b: Bool, -y: Nat) -> {Bool.pick(Nat, b, 0n, Nat.double(y)) == Nat.double(Bool.pick(Nat, b, 0n, y)) : Nat}:
  match b:
    case True{}:
      {==}
    case False{}:
      {==}

def next_spec(n, x):
  match n x:
    case 0n WNil{}:
      {==}
    case 1n++p WCon{False{}, +t}:
      +v = Word.to_nat(p, t)
      %even_max(Word.cmp(p, t, W.ones(p))) : {Bool.pick(Nat, _, 0n, 1n+Nat.double(v)) == 1n+Nat.double(v) : Nat}
      {==}
    case 1n++p WCon{True{}, +t}:
      +v = Word.to_nat(p, t)
      +c = Word.cmp(p, t, W.ones(p))
      %next_spec(p, t) : {succ(1n+p, WCon{True{}, t}) == Nat.double(_) : Nat}
      %odd_max(c) : {Bool.pick(Nat, _, 0n, 2n+Nat.double(v)) == Nat.double(succ(p, t)) : Nat}
      pick_double(Cmp.is_eq(c), 1n+v)

def next16_spec(x):
  next_spec(16n, x)

def next32_spec(x):
  match x:
    case U32{+w}:
      next_spec(32n, w)
