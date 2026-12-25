# Multiply a quantity by a rate, with one function for each way to treat a
# product that does not fit. Word(n) is a number of n bits, so one proof
# covers every width. main uses 64 bits. Base has no machine number of that
# size yet, which makes each bit a cell in memory.

import Base
import ./numbers.bend as N
import ./words.bend as W

# is the product, computed in twice the width, at most the largest number?
def fits(+n: Nat, a: Word(n), b: Word(n)) -> Bool:
  +m = Nat.add(n, n)
  Cmp.is_le(Word.cmp(m, Word.mul.go(m, n, a, W.widen(n, n, b), Word.zero(m)), W.widen(n, n, W.ones(n))))

def exact(+n: Nat, a: Word(n), b: Word(n), -e: {True{} == fits(n, a, b) : Bool}) -> Word(n):
  Word.mul(n, a, b)

def scale_or(+n: Nat, +a: Word(n), +b: Word(n), fallback: Word(n)) -> Word(n):
  Bool.pick(Word(n), fits(n, a, b), Word.mul(n, a, b), fallback)

def capped(+n: Nat, a: Word(n), b: Word(n)) -> Word(n):
  scale_or(n, a, b, W.ones(n))

def low(+n: Nat, a: Word(n), b: Word(n)) -> Word(n):
  Word.mul(n, a, b)

def u64(high: U32, low: U32) -> Word(64n):
  match high low:
    case U32{h} U32{l}:
      W.join(32n, 32n, l, h)

def is_eq(a: Word(64n), b: Word(64n)) -> Bool:
  Cmp.is_eq(Word.cmp(64n, a, b))

def max() -> Word(64n):
  u64(4294967295, 4294967295)

def main() -> IO(Unit):
  IO.exit(Bool.pick(U32,
    is_eq(exact(64n, u64(0, 4294967295), u64(1, 1), {==}), max())
      && is_eq(capped(64n, u64(1, 0), u64(1, 0)), max())
      && is_eq(scale_or(64n, u64(1, 0), u64(1, 0), u64(0, 7)), u64(0, 7))
      && is_eq(low(64n, u64(1, 0), u64(1, 0)), u64(0, 0)), 0, 1))

# the true product
def product(+n: Nat, a: Word(n), b: Word(n)) -> Nat:
  Nat.mul(Word.to_nat(n, a), Word.to_nat(n, b))

# is the true product a number of n bits?
def in_range(+n: Nat, a: Word(n), b: Word(n)) -> Bool:
  Nat.is_lt(product(n, a, b), W.pow2(n))

# LAW: fits says whether the true product is in range
law fits_spec:
  for +n: Nat
  for +a: Word(n)
  for +b: Word(n)
  {fits(n, a, b) == in_range(n, a, b) : Bool}

# LAW: a product that fits is exact
law exact_spec:
  for +n: Nat
  for +a: Word(n)
  for +b: Word(n)
  for +e: {True{} == fits(n, a, b) : Bool}
  {Word.to_nat(n, exact(n, a, b, e)) == product(n, a, b) : Nat}

# LAW: scale_or gives the true product or the fallback
law scale_or_spec:
  for +n: Nat
  for +a: Word(n)
  for +b: Word(n)
  for +fallback: Word(n)
  {Word.to_nat(n, scale_or(n, a, b, fallback)) == Bool.pick(Nat, in_range(n, a, b), product(n, a, b), Word.to_nat(n, fallback)) : Nat}

# LAW: capped gives the true product or the largest number, 2^n - 1
law capped_spec:
  for +n: Nat
  for +a: Word(n)
  for +b: Word(n)
  {Word.to_nat(n, capped(n, a, b)) == Bool.pick(Nat, in_range(n, a, b), product(n, a, b), Nat.sub(W.pow2(n), 1n)) : Nat}

# LAW: low is the remainder of the product by 2^n
law low_spec:
  for +n: Nat
  for +a: Word(n)
  for +b: Word(n)
  exs k: Nat
  {product(n, a, b) == Nat.add(Word.to_nat(n, low(n, a, b)), Nat.mul(k, W.pow2(n))) : Nat}
    & N.LE(1n+Word.to_nat(n, low(n, a, b)), W.pow2(n))

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def main_ok():
  {==}

def fits_spec(n, a, b):
  +m = Nat.add(n, n)
  %W.cmp_nat(m, Word.mul.go(m, n, a, W.widen(n, n, b), Word.zero(m)), W.widen(n, n, W.ones(n))) : {Cmp.is_le(_) == in_range(n, a, b) : Bool}
  %W.widen_nat(n, n, W.ones(n)) : {Nat.is_le(Word.to_nat(m, Word.mul.go(m, n, a, W.widen(n, n, b), Word.zero(m))), _)
      == in_range(n, a, b) : Bool}
  %Equal.sym(Nat, Word.to_nat(m, Word.mul.go(m, n, a, W.widen(n, n, b), Word.zero(m))), product(n, a, b), W.mul_wide(n, a, b))
    : {Nat.is_le(_, Word.to_nat(n, W.ones(n))) == in_range(n, a, b) : Bool}
  %W.ones_nat(n) : {Nat.is_le(product(n, a, b), Word.to_nat(n, W.ones(n))) == Nat.is_lt(product(n, a, b), _) : Bool}
  N.is_le_lt(product(n, a, b), Word.to_nat(n, W.ones(n)))

def exact_spec(n, a, b, e):
  %Equal.sym(Word(n), Word.mul(n, a, b), W.enc(n, product(n, a, b)), W.mul_enc(n, n, a, b)) : {Word.to_nat(n, _) == product(n, a, b) : Nat}
  W.to_nat_enc(n, product(n, a, b), N.is_lt_sound(product(n, a, b), W.pow2(n), (%fits_spec(n, a, b) : {True{} == _ : Bool}; e)))

def scale_or_spec.if(+n: Nat, +a: Word(n), +b: Word(n), -fallback: Word(n), t: Bool, e: {t == fits(n, a, b) : Bool})
  -> {Word.to_nat(n, Bool.pick(Word(n), t, Word.mul(n, a, b), fallback))
    == Bool.pick(Nat, t, product(n, a, b), Word.to_nat(n, fallback)) : Nat}:
  match t:
    case False{}:
      {==}
    case True{}:
      exact_spec(n, a, b, e)

def scale_or_spec(n, a, b, fallback):
  %fits_spec(n, a, b) : {Word.to_nat(n, scale_or(n, a, b, fallback)) == Bool.pick(Nat, _, product(n, a, b), Word.to_nat(n, fallback)) : Nat}
  scale_or_spec.if(n, a, b, fallback, fits(n, a, b), {==})

def capped_spec(n, a, b):
  +top = Word.to_nat(n, W.ones(n))
  %W.ones_nat(n) : {Word.to_nat(n, capped(n, a, b)) == Bool.pick(Nat, in_range(n, a, b), product(n, a, b), Nat.sub(_, 1n)) : Nat}
  %N.sub_zero(top) : {Word.to_nat(n, capped(n, a, b)) == Bool.pick(Nat, in_range(n, a, b), product(n, a, b), _) : Nat}
  scale_or_spec(n, a, b, W.ones(n))

def low_spec.of(-n: Nat, -x: Nat, -w: Word(n), same: {w == W.enc(n, x) : Word(n)}, lt: N.LE(1n+Word.to_nat(n, w), W.pow2(n)),
  d: W.Dropped(n, x))
  -> &k: Nat -> {x == Nat.add(Word.to_nat(n, w), Nat.mul(k, W.pow2(n))) : Nat} & N.LE(1n+Word.to_nat(n, w), W.pow2(n)):
  (k, e) = d
  (k, (%Equal.sym(Word(n), w, W.enc(n, x), same) : {x == Nat.add(Word.to_nat(n, _), Nat.mul(k, W.pow2(n))) : Nat}; e), lt)

def low_spec(n, a, b):
  low_spec.of(n, product(n, a, b), low(n, a, b), W.mul_enc(n, n, a, b), W.to_nat_lt(n, low(n, a, b)), W.dropped(n, product(n, a, b)))
