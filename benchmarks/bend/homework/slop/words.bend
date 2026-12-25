# What the bits of a machine word mean as a Nat. Base defines words of any
# width n by their bits and proves only that addition commutes.
#
# The bridge is enc(n, x), the low n bits of x. Each operation on words is
# the operation on Nat under enc, so no proof has to follow a carry.

import Base
import ./numbers.bend as N

# Bits of a number
# ----------------

def bit(b: Bool) -> Nat:
  match b:
    case False{}:
      0n
    case True{}:
      1n

# the number with low bit b above h
def twice(b: Bool, h: Nat) -> Nat:
  Nat.add(bit(b), Nat.double(h))

def odd(n: Nat) -> Bool:
  match n:
    case 0n:
      False{}
    case 1n:
      True{}
    case 2n+p:
      odd(p)

def half(n: Nat) -> Nat:
  match n:
    case 0n:
      0n
    case 1n:
      0n
    case 2n+p:
      1n+half(p)

def odd_twice(b: Bool, h: Nat) -> {b == odd(twice(b, h)) : Bool}:
  match b h:
    case False{} 0n:
      {==}
    case True{} 0n:
      {==}
    case False{} 1n+p:
      odd_twice(False{}, p)
    case True{} 1n+p:
      odd_twice(True{}, p)

def half_twice(b: Bool, h: Nat) -> {h == half(twice(b, h)) : Nat}:
  match b h:
    case False{} 0n:
      {==}
    case True{} 0n:
      {==}
    case False{} 1n+p:
      %half_twice(False{}, p) : {1n+p == 1n+_ : Nat}
      {==}
    case True{} 1n+p:
      %half_twice(True{}, p) : {1n+p == 1n+_ : Nat}
      {==}

# every number is its low bit above its half
def twice_half(n: Nat) -> {twice(odd(n), half(n)) == n : Nat}:
  match n:
    case 0n:
      {==}
    case 1n:
      {==}
    case 2n++p:
      %twice_half(p) : {twice(odd(p), 1n+half(p)) == 2n+_ : Nat}
      %N.add_succ(bit(odd(p)), 1n+Nat.double(half(p))) : {_ == 2n+twice(odd(p), half(p)) : Nat}
      %N.add_succ(bit(odd(p)), Nat.double(half(p))) : {1n+_ == 2n+twice(odd(p), half(p)) : Nat}
      {==}

def double_add(a: Nat, -b: Nat) -> {Nat.double(Nat.add(a, b)) == Nat.add(Nat.double(a), Nat.double(b)) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %double_add(p, b) : {2n+Nat.double(Nat.add(p, b)) == 2n+_ : Nat}
      {==}

def pow2(n: Nat) -> Nat:
  match n:
    case 0n:
      1n
    case 1n+p:
      Nat.double(pow2(p))

def half_lt(x: Nat, k: Nat, e: N.LE(1n+x, Nat.double(k))) -> N.LE(1n+half(x), k):
  match x k:
    case _ 0n:
      match e:
    case 0n 1n+j:
      Unit{}
    case 1n 1n+j:
      Unit{}
    case 2n+y 1n+j:
      half_lt(y, j, e)

def twice_lt(b: Bool, x: Nat, k: Nat, e: N.LE(1n+x, k)) -> N.LE(1n+twice(b, x), Nat.double(k)):
  match b x k:
    case _ _ 0n:
      match e:
    case False{} 0n 1n+j:
      Unit{}
    case True{} 0n 1n+j:
      Unit{}
    case False{} 1n+y 1n+j:
      twice_lt(False{}, y, j, e)
    case True{} 1n+y 1n+j:
      twice_lt(True{}, y, j, e)

# Words
# -----

# the low n bits of x
def enc(n: Nat, +x: Nat) -> Word(n):
  match n:
    case 0n:
      WNil{}
    case 1n+p:
      WCon{odd(x), enc(p, half(x))}

def enc_twice(-p: Nat, +b: Bool, +h: Nat) -> {WCon{b, enc(p, h)} == enc(1n+p, twice(b, h)) : Word(1n+p)}:
  %odd_twice(b, h) : {WCon{b, enc(p, h)} == WCon{_, enc(p, half(twice(b, h)))} : Word(1n+p)}
  %half_twice(b, h) : {WCon{b, enc(p, h)} == WCon{b, enc(p, _)} : Word(1n+p)}
  {==}

def to_nat_bit(-p: Nat, b: Bool, -t: Word(p)) -> {twice(b, Word.to_nat(p, t)) == Word.to_nat(1n+p, WCon{b, t}) : Nat}:
  match b:
    case False{}:
      {==}
    case True{}:
      {==}

# a word holds the low bits of its own value
def enc_to_nat(n: Nat, w: Word(n)) -> {enc(n, Word.to_nat(n, w)) == w : Word(n)}:
  match n:
    case 0n:
      match w:
        case WNil{}:
          {==}
    case 1n++p:
      match w:
        case WCon{+b, +t}:
          %to_nat_bit(p, b, t) : {enc(1n+p, _) == WCon{b, t} : Word(1n+p)}
          %enc_twice(p, b, Word.to_nat(p, t)) : {_ == WCon{b, t} : Word(1n+p)}
          %enc_to_nat(p, t) : {WCon{b, enc(p, Word.to_nat(p, t))} == WCon{b, _} : Word(1n+p)}
          {==}

# reading back an encoded number gives it back if it fits
def to_nat_enc(n: Nat, +x: Nat, e: N.LE(1n+x, pow2(n))) -> {Word.to_nat(n, enc(n, x)) == x : Nat}:
  match n:
    case 0n:
      match x:
        case 0n:
          {==}
        case 1n+y:
          match e:
    case 1n++p:
      %to_nat_bit(p, odd(x), enc(p, half(x))) : {_ == x : Nat}
      %Equal.sym(Nat, Word.to_nat(p, enc(p, half(x))), half(x), to_nat_enc(p, half(x), half_lt(x, pow2(p), e)))
        : {twice(odd(x), _) == x : Nat}
      twice_half(x)

# a word of n bits is below 2^n
def to_nat_lt(n: Nat, w: Word(n)) -> N.LE(1n+Word.to_nat(n, w), pow2(n)):
  match n:
    case 0n:
      Unit{}
    case 1n++p:
      match w:
        case WCon{+b, +t}:
          %to_nat_bit(p, b, t) : N.LE(1n+_, pow2(1n+p))
          twice_lt(b, Word.to_nat(p, t), pow2(p), to_nat_lt(p, t))

# Sums and differences
# --------------------

def add_twice(+x: Bool, +y: Bool, +i: Nat, +j: Nat)
  -> {Nat.add(bit(x), Nat.add(bit(y), Nat.double(Nat.add(i, j)))) == Nat.add(twice(x, i), twice(y, j)) : Nat}:
  -sum = Nat.add(bit(x), Nat.add(bit(y), Nat.double(Nat.add(i, j))))
  %N.add_assoc(bit(x), Nat.double(i), twice(y, j)) : {sum == _ : Nat}
  %N.add_swap(Nat.double(i), bit(y), Nat.double(j)) : {sum == Nat.add(bit(x), _) : Nat}
  %double_add(i, j) : {sum == Nat.add(bit(x), Nat.add(bit(y), _)) : Nat}
  {==}

# a full adder's sum bit above its carry and the rest
def carried(sk: Bool & Bool, w: Nat) -> Nat:
  (s, k) = sk
  twice(s, Nat.add(bit(k), w))

def full_add(x: Bool, y: Bool, c: Bool, -w: Nat)
  -> {carried(Bool.full_add(x, y, c), w) == Nat.add(bit(c), Nat.add(bit(x), Nat.add(bit(y), Nat.double(w)))) : Nat}:
  match x y c:
    case False{} False{} False{}:
      {==}
    case False{} False{} True{}:
      {==}
    case False{} True{} False{}:
      {==}
    case False{} True{} True{}:
      {==}
    case True{} False{} False{}:
      {==}
    case True{} False{} True{}:
      {==}
    case True{} True{} False{}:
      {==}
    case True{} True{} True{}:
      {==}

def adc_enc.bits(-p: Nat, sk: Bool & Bool, -at: Word(p), -bt: Word(p), +w: Nat,
  ih: @k: Bool -> {Word.adc(p, at, bt, False{}, k) == enc(p, Nat.add(bit(k), w)) : Word(p)})
  -> {Word.adc.con(p, at, bt, False{}, sk) == enc(1n+p, carried(sk, w)) : Word(1n+p)}:
  (+s, +k) = sk
  %enc_twice(p, s, Nat.add(bit(k), w)) : {WCon{s, Word.adc(p, at, bt, False{}, k)} == _ : Word(1n+p)}
  %ih(k) : {WCon{s, Word.adc(p, at, bt, False{}, k)} == WCon{s, _} : Word(1n+p)}
  {==}

def adc_enc(n: Nat, +a: Nat, +b: Nat, +c: Bool)
  -> {Word.adc(n, enc(n, a), enc(n, b), False{}, c) == enc(n, Nat.add(bit(c), Nat.add(a, b))) : Word(n)}:
  match n:
    case 0n:
      {==}
    case 1n++p:
      +i = half(a)
      +j = half(b)
      -sum = Word.adc(1n+p, enc(1n+p, a), enc(1n+p, b), False{}, c)
      %twice_half(a) : {sum == enc(1n+p, Nat.add(bit(c), Nat.add(_, b))) : Word(1n+p)}
      %twice_half(b) : {sum == enc(1n+p, Nat.add(bit(c), Nat.add(twice(odd(a), i), _))) : Word(1n+p)}
      %add_twice(odd(a), odd(b), i, j) : {sum == enc(1n+p, Nat.add(bit(c), _)) : Word(1n+p)}
      %full_add(odd(a), odd(b), c, Nat.add(i, j)) : {sum == enc(1n+p, _) : Word(1n+p)}
      adc_enc.bits(p, Bool.full_add(odd(a), odd(b), c), enc(p, i), enc(p, j), Nat.add(i, j), k => adc_enc(p, i, j, k))

def undo.bit(-p: Nat, -b: Bool, -xt: Word(p), -yt: Word(p), -k: Bool,
  ih: {Word.adc(p, Word.adc(p, xt, yt, False{}, k), yt, True{}, Bool.not(k)) == xt : Word(p)})
  -> {WCon{b, Word.adc(p, Word.adc(p, xt, yt, False{}, k), yt, True{}, Bool.not(k))} == WCon{b, xt} : Word(1n+p)}:
  %ih : {WCon{b, Word.adc(p, Word.adc(p, xt, yt, False{}, k), yt, True{}, Bool.not(k))} == WCon{b, _} : Word(1n+p)}
  {==}

# taking y away from x + y leaves x, for any carry
def undo(n: Nat, x: Word(n), y: Word(n), c: Bool)
  -> {Word.adc(n, Word.adc(n, x, y, False{}, c), y, True{}, Bool.not(c)) == x : Word(n)}:
  match n:
    case 0n:
      match x:
        case WNil{}:
          {==}
    case 1n+p:
      match x y c:
        case WCon{False{}, xt} WCon{False{}, yt} False{}:
          undo.bit(p, False{}, xt, yt, False{}, undo(p, xt, yt, False{}))
        case WCon{False{}, xt} WCon{False{}, yt} True{}:
          undo.bit(p, False{}, xt, yt, False{}, undo(p, xt, yt, False{}))
        case WCon{False{}, xt} WCon{True{}, yt} False{}:
          undo.bit(p, False{}, xt, yt, False{}, undo(p, xt, yt, False{}))
        case WCon{False{}, xt} WCon{True{}, yt} True{}:
          undo.bit(p, False{}, xt, yt, True{}, undo(p, xt, yt, True{}))
        case WCon{True{}, xt} WCon{False{}, yt} False{}:
          undo.bit(p, True{}, xt, yt, False{}, undo(p, xt, yt, False{}))
        case WCon{True{}, xt} WCon{False{}, yt} True{}:
          undo.bit(p, True{}, xt, yt, True{}, undo(p, xt, yt, True{}))
        case WCon{True{}, xt} WCon{True{}, yt} False{}:
          undo.bit(p, True{}, xt, yt, True{}, undo(p, xt, yt, True{}))
        case WCon{True{}, xt} WCon{True{}, yt} True{}:
          undo.bit(p, True{}, xt, yt, True{}, undo(p, xt, yt, True{}))

def sub_enc(+n: Nat, +a: Nat, +b: Nat) -> {Word.sub(n, enc(n, Nat.add(a, b)), enc(n, b)) == enc(n, a) : Word(n)}:
  %adc_enc(n, a, b, False{}) : {Word.sub(n, _, enc(n, b)) == enc(n, a) : Word(n)}
  undo(n, enc(n, a), enc(n, b), False{})

# Products
# --------

def shl_enc.put(p: Nat, +c: Bool, +x: Nat) -> {Word.shl.put(p, c, enc(p, x)) == enc(p, twice(c, x)) : Word(p)}:
  match p:
    case 0n:
      {==}
    case 1n++q:
      %enc_twice(q, c, x) : {Word.shl.put(1n+q, c, enc(1n+q, x)) == _ : Word(1n+q)}
      %twice_half(x) : {Word.shl.put(1n+q, c, enc(1n+q, x)) == WCon{c, enc(q, _)} : Word(1n+q)}
      %shl_enc.put(q, odd(x), half(x)) : {Word.shl.put(1n+q, c, enc(1n+q, x)) == WCon{c, _} : Word(1n+q)}
      {==}

def shl_enc(n: Nat, +x: Nat) -> {Word.shl(n, enc(n, x)) == enc(n, Nat.double(x)) : Word(n)}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      shl_enc.put(1n+p, False{}, x)

def mul_double(a: Nat, +b: Nat) -> {Nat.mul(a, Nat.double(b)) == Nat.mul(Nat.double(a), b) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %mul_double(p, b) : {Nat.mul(1n+p, Nat.double(b)) == Nat.add(b, Nat.add(b, _)) : Nat}
      -rest = Nat.mul(p, Nat.double(b))
      Equal.sym(Nat, Nat.add(b, Nat.add(b, rest)), Nat.add(Nat.double(b), rest), N.add_double(b, rest))

# Base multiplies by shifting b to the left once for each bit of a
def mul_enc.go(+n: Nat, m: Nat, a: Word(m), +b: Nat, +c: Nat)
  -> {Word.mul.go(n, m, a, enc(n, b), enc(n, c)) == enc(n, Nat.add(c, Nat.mul(Word.to_nat(m, a), b))) : Word(n)}:
  match m:
    case 0n:
      %N.add_zero(c) : {enc(n, c) == enc(n, _) : Word(n)}
      {==}
    case 1n++p:
      match a:
        case WCon{False{}, +t}:
          +v = Word.to_nat(p, t)
          -product = Word.mul.go(n, 1n+p, WCon{False{}, t}, enc(n, b), enc(n, c))
          %mul_double(v, b) : {product == enc(n, Nat.add(c, _)) : Word(n)}
          %mul_enc.go(n, p, t, Nat.double(b), c) : {product == _ : Word(n)}
          %shl_enc(n, b) : {product == Word.mul.go(n, p, t, _, enc(n, c)) : Word(n)}
          {==}
        case WCon{True{}, +t}:
          +v = Word.to_nat(p, t)
          -product = Word.mul.go(n, 1n+p, WCon{True{}, t}, enc(n, b), enc(n, c))
          %mul_double(v, b) : {product == enc(n, Nat.add(c, Nat.add(b, _))) : Word(n)}
          %Equal.sym(Nat, Nat.add(c, Nat.add(b, Nat.mul(v, Nat.double(b)))), Nat.add(Nat.add(c, b), Nat.mul(v, Nat.double(b))),
            N.add_assoc(c, b, Nat.mul(v, Nat.double(b)))) : {product == enc(n, _) : Word(n)}
          %mul_enc.go(n, p, t, Nat.double(b), Nat.add(c, b)) : {product == _ : Word(n)}
          %shl_enc(n, b) : {product == Word.mul.go(n, p, t, _, enc(n, Nat.add(c, b))) : Word(n)}
          %adc_enc(n, c, b, False{}) : {product == Word.mul.go(n, p, t, Word.shl(n, enc(n, b)), _) : Word(n)}
          {==}

def zero_enc(n: Nat) -> {enc(n, 0n) == Word.zero(n) : Word(n)}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      %zero_enc(p) : {WCon{False{}, enc(p, 0n)} == WCon{False{}, _} : Word(1n+p)}
      {==}

# LAW: a product of words is the low part of the true product
law mul_enc:
  for +n: Nat
  for +m: Nat
  for +a: Word(m)
  for +b: Word(n)
  {Word.mul.go(n, m, a, b, Word.zero(n)) == enc(n, Nat.mul(Word.to_nat(m, a), Word.to_nat(n, b))) : Word(n)}

def mul_enc(n, m, a, b):
  +j = Word.to_nat(n, b)
  -true = enc(n, Nat.mul(Word.to_nat(m, a), j))
  %enc_to_nat(n, b) : {Word.mul.go(n, m, a, _, Word.zero(n)) == true : Word(n)}
  %zero_enc(n) : {Word.mul.go(n, m, a, enc(n, j), _) == true : Word(n)}
  mul_enc.go(n, m, a, j, 0n)

def mul_one(a: Nat) -> {a == Nat.mul(a, 1n) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %mul_one(p) : {1n+p == 1n+_ : Nat}
      {==}

def mul_twice(a: Nat, +b: Nat) -> {Nat.double(Nat.mul(a, b)) == Nat.mul(a, Nat.double(b)) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n++p:
      %mul_twice(p, b) : {Nat.double(Nat.add(b, Nat.mul(p, b))) == Nat.add(Nat.double(b), _) : Nat}
      double_add(b, Nat.mul(p, b))

# what enc drops is a multiple of 2^n
def Dropped(n: Nat, +x: Nat) -> Type:
  &k: Nat -> {x == Nat.add(Word.to_nat(n, enc(n, x)), Nat.mul(k, pow2(n))) : Nat}

def dropped.bit(+p: Nat, +x: Nat, w: Dropped(p, half(x))) -> Dropped(1n+p, x):
  (+k, e) = w
  +m = Word.to_nat(p, enc(p, half(x)))
  +y = pow2(p)
  +b = odd(x)
  (k,
    %twice_half(x) : {_ == Nat.add(Word.to_nat(1n+p, enc(1n+p, x)), Nat.mul(k, Nat.double(y))) : Nat};
    %to_nat_bit(p, b, enc(p, half(x))) : {twice(b, half(x)) == Nat.add(_, Nat.mul(k, Nat.double(y))) : Nat};
    %Equal.sym(Nat, half(x), Nat.add(m, Nat.mul(k, y)), e) : {twice(b, _) == Nat.add(twice(b, m), Nat.mul(k, Nat.double(y))) : Nat};
    %mul_twice(k, y) : {twice(b, Nat.add(m, Nat.mul(k, y))) == Nat.add(twice(b, m), _) : Nat};
    %N.add_assoc(bit(b), Nat.double(m), Nat.double(Nat.mul(k, y))) : {twice(b, Nat.add(m, Nat.mul(k, y))) == _ : Nat};
    %double_add(m, Nat.mul(k, y)) : {twice(b, Nat.add(m, Nat.mul(k, y))) == Nat.add(bit(b), _) : Nat};
    {==})

def dropped(n: Nat, +x: Nat) -> Dropped(n, x):
  match n:
    case 0n:
      (x, mul_one(x))
    case 1n++p:
      dropped.bit(p, x, dropped(p, half(x)))

# Comparisons
# -----------

def cmp_twice(x: Bool, y: Bool, i: Nat, j: Nat)
  -> {Nat.cmp(twice(x, i), twice(y, j)) == Word.cmp.fin(x, y, Nat.cmp(i, j)) : Cmp}:
  match x y i j:
    case False{} False{} 0n 0n:
      {==}
    case False{} True{} 0n 0n:
      {==}
    case True{} False{} 0n 0n:
      {==}
    case True{} True{} 0n 0n:
      {==}
    case False{} False{} 0n 1n+q:
      {==}
    case False{} True{} 0n 1n+q:
      {==}
    case True{} False{} 0n 1n+q:
      {==}
    case True{} True{} 0n 1n+q:
      {==}
    case False{} False{} 1n+p 0n:
      {==}
    case False{} True{} 1n+p 0n:
      {==}
    case True{} False{} 1n+p 0n:
      {==}
    case True{} True{} 1n+p 0n:
      {==}
    case False{} False{} 1n+p 1n+q:
      cmp_twice(False{}, False{}, p, q)
    case False{} True{} 1n+p 1n+q:
      cmp_twice(False{}, True{}, p, q)
    case True{} False{} 1n+p 1n+q:
      cmp_twice(True{}, False{}, p, q)
    case True{} True{} 1n+p 1n+q:
      cmp_twice(True{}, True{}, p, q)

# LAW: comparing words is comparing their values
law cmp_nat:
  for n: Nat
  for a: Word(n)
  for b: Word(n)
  {Nat.cmp(Word.to_nat(n, a), Word.to_nat(n, b)) == Word.cmp(n, a, b) : Cmp}

def cmp_nat(n, a, b):
  match n:
    case 0n:
      {==}
    case 1n++p:
      match a b:
        case WCon{+x, +at} WCon{+y, +bt}:
          %to_nat_bit(p, x, at) : {Nat.cmp(_, Word.to_nat(1n+p, WCon{y, bt})) == Word.cmp(1n+p, WCon{x, at}, WCon{y, bt}) : Cmp}
          %to_nat_bit(p, y, bt) : {Nat.cmp(twice(x, Word.to_nat(p, at)), _) == Word.cmp(1n+p, WCon{x, at}, WCon{y, bt}) : Cmp}
          %cmp_nat(p, at, bt) : {Nat.cmp(twice(x, Word.to_nat(p, at)), twice(y, Word.to_nat(p, bt))) == Word.cmp.fin(x, y, _) : Cmp}
          cmp_twice(x, y, Word.to_nat(p, at), Word.to_nat(p, bt))

# LAW: U32.is_eq answers True only for the same number
law same_u32:
  for a: U32
  for b: U32
  for e: {True{} == U32.is_eq(a, b) : Bool}
  {a == b : U32}

def same_u32(a, b, e):
  match a b:
    case U32{+x} U32{+y}:
      %enc_to_nat(32n, x) : {U32{_} == U32{y} : U32}
      %enc_to_nat(32n, y) : {U32{enc(32n, Word.to_nat(32n, x))} == U32{_} : U32}
      Equal.cong(Nat, U32, k => U32{enc(32n, k)}, Word.to_nat(32n, x), Word.to_nat(32n, y),
        N.is_eq_sound(Word.to_nat(32n, x), Word.to_nat(32n, y),
          (%Equal.sym(Cmp, Nat.cmp(Word.to_nat(32n, x), Word.to_nat(32n, y)), Word.cmp(32n, x, y), cmp_nat(32n, x, y))
            : {True{} == Cmp.is_eq(_) : Bool}; e)))

# LAW: and it answers True for every number and itself
law self_u32:
  for a: U32
  {True{} == U32.is_eq(a, a) : Bool}

def self_u32(a):
  match a:
    case U32{+x}:
      %cmp_nat(32n, x, x) : {True{} == Cmp.is_eq(_) : Bool}
      N.is_eq_self(Word.to_nat(32n, x))

def same_char(x: Char, y: Char, e: {True{} == Char.is_eq(x, y) : Bool}) -> {x == y : Char}:
  match x y:
    case Chr{+a} Chr{+b}:
      Equal.cong(U32, Char, c => Chr{c}, a, b, same_u32(a, b, e))

# Ends of the range
# -----------------

def ones(n: Nat) -> Word(n):
  match n:
    case 0n:
      WNil{}
    case 1n+p:
      WCon{True{}, ones(p)}

def ones_nat(n: Nat) -> {1n+Word.to_nat(n, ones(n)) == pow2(n) : Nat}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      %ones_nat(p) : {2n+Nat.double(Word.to_nat(p, ones(p))) == Nat.double(_) : Nat}
      {==}

# Twice the width
# ---------------

# the same number with m more bits
def widen(n: Nat, m: Nat, w: Word(n)) -> Word(Nat.add(n, m)):
  match n w:
    case 0n WNil{}:
      Word.zero(m)
    case 1n+p WCon{b, t}:
      WCon{b, widen(p, m, t)}

def zero_nat(n: Nat) -> {0n == Word.to_nat(n, Word.zero(n)) : Nat}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      %zero_nat(p) : {0n == Nat.double(_) : Nat}
      {==}

def widen_nat(n: Nat, +m: Nat, w: Word(n)) -> {Word.to_nat(n, w) == Word.to_nat(Nat.add(n, m), widen(n, m, w)) : Nat}:
  match n w:
    case 0n WNil{}:
      zero_nat(m)
    case 1n++p WCon{+b, +t}:
      %to_nat_bit(p, b, t) : {_ == Word.to_nat(1n+Nat.add(p, m), WCon{b, widen(p, m, t)}) : Nat}
      %to_nat_bit(Nat.add(p, m), b, widen(p, m, t)) : {twice(b, Word.to_nat(p, t)) == _ : Nat}
      %widen_nat(p, m, t) : {twice(b, Word.to_nat(p, t)) == twice(b, _) : Nat}
      {==}

def pow2_pos(n: Nat) -> N.LE(1n, pow2(n)):
  %ones_nat(n) : N.LE(1n, _)
  Unit{}

def pow2_add(n: Nat, +m: Nat) -> {Nat.mul(pow2(n), pow2(m)) == pow2(Nat.add(n, m)) : Nat}:
  match n:
    case 0n:
      %N.add_zero(pow2(m)) : {_ == pow2(m) : Nat}
      {==}
    case 1n++p:
      %pow2_add(p, m) : {Nat.mul(Nat.double(pow2(p)), pow2(m)) == Nat.double(_) : Nat}
      %mul_double(pow2(p), pow2(m)) : {_ == Nat.double(Nat.mul(pow2(p), pow2(m))) : Nat}
      Equal.sym(Nat, Nat.double(Nat.mul(pow2(p), pow2(m))), Nat.mul(pow2(p), Nat.double(pow2(m))), mul_twice(pow2(p), pow2(m)))

# a product of numbers below x and y is below x * y
def mul_lt(+a: Nat, +b: Nat, +x: Nat, +y: Nat, ax: N.LE(1n+a, x), +by: N.LE(1n+b, y)) -> N.LE(1n+Nat.mul(a, b), Nat.mul(x, y)):
  N.le_trans(1n+Nat.mul(a, b), Nat.add(y, Nat.mul(a, y)), Nat.mul(x, y),
    N.le_trans(1n+Nat.mul(a, b), Nat.add(y, Nat.mul(a, b)), Nat.add(y, Nat.mul(a, y)),
      N.le_add_right(1n, y, Nat.mul(a, b), N.le_trans(1n, 1n+b, y, Unit{}, by)),
      N.le_add_left(y, Nat.mul(a, b), Nat.mul(a, y), N.le_mul_left(a, b, y, N.le_trans(b, 1n+b, y, N.le_succ(b), by)))),
    N.le_mul_right(1n+a, x, y, ax))

# LAW: a product in twice the width is the true product
law mul_wide:
  for +n: Nat
  for +a: Word(n)
  for +b: Word(n)
  {Word.to_nat(Nat.add(n, n), Word.mul.go(Nat.add(n, n), n, a, widen(n, n, b), Word.zero(Nat.add(n, n))))
    == Nat.mul(Word.to_nat(n, a), Word.to_nat(n, b)) : Nat}

def mul_wide(n, a, b):
  +m = Nat.add(n, n)
  +i = Word.to_nat(n, a)
  +j = Word.to_nat(n, b)
  %Equal.sym(Word(m), Word.mul.go(m, n, a, widen(n, n, b), Word.zero(m)), enc(m, Nat.mul(i, Word.to_nat(m, widen(n, n, b)))),
    mul_enc(m, n, a, widen(n, n, b)))
    : {Word.to_nat(m, _) == Nat.mul(i, j) : Nat}
  %widen_nat(n, n, b) : {Word.to_nat(m, enc(m, Nat.mul(i, _))) == Nat.mul(i, j) : Nat}
  to_nat_enc(m, Nat.mul(i, j), (%pow2_add(n, n) : N.LE(1n+Nat.mul(i, j), _);
    mul_lt(i, j, pow2(n), pow2(n), to_nat_lt(n, a), to_nat_lt(n, b))))

# b above a
def join(n: Nat, m: Nat, a: Word(n), b: Word(m)) -> Word(Nat.add(n, m)):
  match n a:
    case 0n WNil{}:
      b
    case 1n+p WCon{x, t}:
      WCon{x, join(p, m, t, b)}
