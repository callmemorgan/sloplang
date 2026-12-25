# Facts about the middle of an open range, for lower_bound. From lo on, 1 + m
# places are open. The middle is h places above lo, with h = m / 2.

import Base
import ./numbers.bend as N
import ./words.bend as W

def gap(+a: Nat, +b: Nat, e: N.LE(a, b)) -> {Nat.add(Nat.sub(b, a), a) == b : Nat}:
  %N.add_comm(a, Nat.sub(b, a)) : {_ == b : Nat}
  N.add_sub(b, a, e)

def half_le(+m: Nat) -> N.LE(Nat.div(m, 2n), m):
  +top = Nat.mul(m, 2n)
  +less = {(%Equal.sym(Nat, m, Nat.mul(m, 1n), W.mul_one(m)) : N.LE(_, top); N.le_mul_left(m, 1n, 2n, Unit{})) : N.LE(m, top)}
  N.is_lt_sound(Nat.div(m, 2n), 1n+m, (%Equal.sym(Bool, Nat.is_lt(Nat.div(m, 2n), 1n+m), Nat.is_lt(m, 2n+top),
    N.floor(m, 1n+m, 1n)) : {True{} == _ : Bool};
    N.is_lt_true(m, 2n+top, N.le_trans(m, top, 1n+top, less, N.le_succ(top)))))

# the right half ends where the whole did
def ends(+m: Nat, +h: Nat, +lo: Nat, e: N.LE(h, m)) -> {Nat.add(Nat.sub(m, h), 1n+Nat.add(h, lo)) == 1n+Nat.add(m, lo) : Nat}:
  +d = Nat.sub(m, h)
  %N.add_succ(d, Nat.add(h, lo)) : {_ == 1n+Nat.add(m, lo) : Nat}
  %gap(h, m, e) : {1n+Nat.add(d, Nat.add(h, lo)) == 1n+Nat.add(_, lo) : Nat}
  %N.add_assoc(d, h, lo) : {1n+Nat.add(d, Nat.add(h, lo)) == 1n+_ : Nat}
  {==}

def right_in(+m: Nat, +h: Nat, +lo: Nat, -len: Nat, hm: N.LE(h, m), in: N.LE(1n+Nat.add(m, lo), len))
  -> N.LE(Nat.add(Nat.sub(m, h), 1n+Nat.add(h, lo)), len):
  %Equal.sym(Nat, Nat.add(Nat.sub(m, h), 1n+Nat.add(h, lo)), 1n+Nat.add(m, lo), ends(m, h, lo, hm)) : N.LE(_, len)
  in

def mid_in(+m: Nat, +h: Nat, +lo: Nat, +len: Nat, hm: N.LE(h, m), in: N.LE(1n+Nat.add(m, lo), len)) -> N.LE(1n+Nat.add(h, lo), len):
  N.le_trans(1n+Nat.add(h, lo), 1n+Nat.add(m, lo), len, N.le_add_right(h, m, lo, hm), in)

def left_in(+m: Nat, +h: Nat, +lo: Nat, +len: Nat, hm: N.LE(h, m), in: N.LE(1n+Nat.add(m, lo), len)) -> N.LE(Nat.add(h, lo), len):
  +mid = Nat.add(h, lo)
  N.le_trans(mid, 1n+mid, len, N.le_succ(mid), mid_in(m, h, lo, len, hm, in))
