# Laws about Base's arrays. A swap changes one place and hands out the old
# value. A read changes nothing. Base does both in place when the program
# runs. A full array of depth d has 2^d places, and a place is a Nat.
#
# Bend's own tests/proof/array_perfect_tree.bend proves the same about get
# and set for arrays of Nat. These laws hold for elements of any type.

import Base
import ./numbers.bend as N
import ./words.bend as W

# Numbers as U32
# --------------

def u32(n: Nat) -> U32:
  U32{W.enc(32n, n)}

# adding one to twice(b, h) carries into h when b is set
def inc_enc.bit(-p: Nat, b: Bool, +h: Nat, ih: {Word.inc(p, W.enc(p, h)) == W.enc(p, 1n+h) : Word(p)})
  -> {Word.inc(1n+p, WCon{b, W.enc(p, h)}) == W.enc(1n+p, 1n+W.twice(b, h)) : Word(1n+p)}:
  match b:
    case False{}:
      W.enc_twice(p, True{}, h)
    case True{}:
      %W.enc_twice(p, False{}, 1n+h) : {WCon{False{}, Word.inc(p, W.enc(p, h))} == _ : Word(1n+p)}
      %ih : {WCon{False{}, Word.inc(p, W.enc(p, h))} == WCon{False{}, _} : Word(1n+p)}
      {==}

def inc_enc(n: Nat, +x: Nat) -> {Word.inc(n, W.enc(n, x)) == W.enc(n, 1n+x) : Word(n)}:
  match n:
    case 0n:
      {==}
    case 1n++p:
      %W.twice_half(x) : {Word.inc(1n+p, W.enc(1n+p, x)) == W.enc(1n+p, 1n+_) : Word(1n+p)}
      inc_enc.bit(p, W.odd(x), W.half(x), inc_enc(p, W.half(x)))

def from_nat(n: Nat) -> {u32(n) == U32.from_nat(n) : U32}:
  match n:
    case 0n:
      {==}
    case 1n++p:
      %from_nat(p) : {u32(1n+p) == U32.inc(_) : U32}
      Equal.sym(U32, U32{Word.inc(32n, W.enc(32n, p))}, u32(1n+p),
        (%inc_enc(32n, p) : {U32{Word.inc(32n, W.enc(32n, p))} == U32{_} : U32}; {==}))

def sub_u32(+a: Nat, +b: Nat) -> {U32.sub(u32(Nat.add(a, b)), u32(b)) == u32(a) : U32}:
  %W.sub_enc(32n, a, b) : {U32.sub(u32(Nat.add(a, b)), u32(b)) == U32{_} : U32}
  {==}

# numbers that fit compare as U32 the way they do as Nat
def lt_u32(+a: Nat, +b: Nat, ea: N.LE(1n+a, W.pow2(32n)), eb: N.LE(1n+b, W.pow2(32n)))
  -> {U32.is_lt(u32(a), u32(b)) == Nat.is_lt(a, b) : Bool}:
  %W.cmp_nat(32n, W.enc(32n, a), W.enc(32n, b)) : {Cmp.is_lt(_) == Nat.is_lt(a, b) : Bool}
  %W.to_nat_enc(32n, a, ea) : {Nat.is_lt(Word.to_nat(32n, W.enc(32n, a)), Word.to_nat(32n, W.enc(32n, b))) == Nat.is_lt(_, b) : Bool}
  %W.to_nat_enc(32n, b, eb) : {Nat.is_lt(Word.to_nat(32n, W.enc(32n, a)), Word.to_nat(32n, W.enc(32n, b)))
      == Nat.is_lt(Word.to_nat(32n, W.enc(32n, a)), _) : Bool}
  {==}

# a shift to the right halves a number that fits
def shr_pad(p: Nat, +y: Nat, e: N.LE(1n+y, W.pow2(p))) -> {Word.shr.pad(p, W.enc(p, y)) == W.enc(1n+p, y) : Word(1n+p)}:
  match p y:
    case 0n 0n:
      {==}
    case 0n 1n+z:
      match e:
    case 1n++q +y:
      %shr_pad(q, W.half(y), W.half_lt(y, W.pow2(q), e)) : {WCon{W.odd(y), Word.shr.pad(q, W.enc(q, W.half(y)))}
          == WCon{W.odd(y), _} : Word(2n+q)}
      {==}

def shr_enc(n: Nat, +x: Nat, e: N.LE(1n+x, W.pow2(n))) -> {Word.shr(n, W.enc(n, x)) == W.enc(n, W.half(x)) : Word(n)}:
  match n:
    case 0n:
      {==}
    case 1n++p:
      shr_pad(p, W.half(x), W.half_lt(x, W.pow2(p), e))

# a mask of d ones keeps a number below 2^d
def and_true(b: Bool) -> {b && True{} == b : Bool}:
  match b:
    case True{}:
      {==}
    case False{}:
      {==}

def and_zero(n: Nat) -> {Word.and(n, W.enc(n, 0n), W.enc(n, 0n)) == W.enc(n, 0n) : Word(n)}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      %and_zero(p) : {WCon{False{}, Word.and(p, W.enc(p, 0n), W.enc(p, 0n))} == WCon{False{}, _} : Word(1n+p)}
      {==}

def low(+d: Nat) -> Nat:
  Word.to_nat(d, W.ones(d))

def and_low(n: Nat, +x: Nat, d: Nat, lt: N.LE(1n+x, W.pow2(d))) -> {Word.and(n, W.enc(n, x), W.enc(n, low(d))) == W.enc(n, x) : Word(n)}:
  match n x d:
    case 0n _ _:
      {==}
    case 1n+p 0n 0n:
      and_zero(1n+p)
    case 1n+p 1n+y 0n:
      match lt:
    case 1n++p +x 1n++q:
      +h = W.half(x)
      -both = Word.and(1n+p, W.enc(1n+p, x), W.enc(1n+p, low(1n+q)))
      %and_low(p, h, q, W.half_lt(x, W.pow2(q), lt)) : {both == WCon{W.odd(x), _} : Word(1n+p)}
      %and_true(W.odd(x)) : {both == WCon{_, Word.and(p, W.enc(p, h), W.enc(p, low(q)))} : Word(1n+p)}
      %W.odd_twice(True{}, low(q)) : {WCon{W.odd(x) && _, Word.and(p, W.enc(p, h), W.enc(p, W.half(1n+Nat.double(low(q)))))}
          == WCon{W.odd(x) && True{}, Word.and(p, W.enc(p, h), W.enc(p, low(q)))} : Word(1n+p)}
      %W.half_twice(True{}, low(q)) : {WCon{W.odd(x) && True{}, Word.and(p, W.enc(p, h), W.enc(p, _))}
          == WCon{W.odd(x) && True{}, Word.and(p, W.enc(p, h), W.enc(p, low(q)))} : Word(1n+p)}
      {==}

# Full arrays
# -----------

type Both<-A: Data, -B: Data> is Data:
  Both{a: A, b: B}

# an array of depth d with all of its 2^d places
def Full(-T: Type, d: Nat, a: Array<T>) -> Data:
  match d a:
    case 0n ALeaf{x}:
      Unit
    case 1n+p ANode{xs, ys}:
      Both<Full(T, p, xs), Full(T, p, ys)>
    case _ _:
      Empty

# the value at place k: the left half of a full array holds the lower places
def at(-T: Type, d: Nat, a: Array<T>, +k: Nat) -> T:
  match d a:
    case _ ALeaf{x}:
      x
    case 0n ANode{xs, ys}:
      at(T, 0n, xs, k)
    case 1n++p ANode{xs, ys}:
      Bool.pick(T, Nat.is_lt(k, W.pow2(p)), at(T, p, xs, k), at(T, p, ys, Nat.sub(k, W.pow2(p))))

# does place k sit in the left half?
def left(d: Nat, k: Nat) -> Bool:
  match d:
    case 0n:
      True{}
    case 1n+p:
      Nat.is_lt(k, W.pow2(p))

# the array with v at place k
def put(-T: Type, d: Nat, a: Array<T>, +k: Nat, v: T, side: Bool) -> Array<T>:
  match d a side:
    case _ ALeaf{x} _:
      ALeaf{v}
    case 0n ANode{xs, ys} _:
      ANode{xs, ys}
    case 1n++p ANode{xs, ys} True{}:
      ANode{put(T, p, xs, k, v, left(p, k)), ys}
    case 1n++p ANode{xs, ys} False{}:
      +j = Nat.sub(k, W.pow2(p))
      ANode{xs, put(T, p, ys, j, v, left(p, j))}

# Full again, as evidence that names the parts, so that a proof may leave the
# array itself erased and speak about it as often as it likes
type Leaf<-T: Type, -a: Array<T>> is Data:
  Leaf{-x: T, e: {ALeaf{x} == a : Array<T>}}

type Node<-T: Type, -p: Nat, -a: Array<T>> is Data:
  Node{-xs: Array<T>, -ys: Array<T>, e: {ANode{xs, ys} == a : Array<T>}, l: Shape(T, p, xs), r: Shape(T, p, ys)}

def Shape(-T: Type, d: Nat, -a: Array<T>) -> Data:
  match d:
    case 0n:
      Leaf<T, a>
    case 1n+p:
      Node<T, p, a>

def shape(d: Nat, -T: Type, a: Array<T>, full: Full(T, d, a)) -> Shape(T, d, a):
  match d a full:
    case 0n ALeaf{x} _:
      Leaf{x, {==}}
    case 0n ANode{xs, ys} f:
      match f:
    case 1n++p ALeaf{x} f:
      match f:
    case 1n++p ANode{xs, ys} Both{fx, fy}:
      Node{xs, ys, {==}, shape(p, T, xs, fx), shape(p, T, ys, fy)}

# places
# ------

def pow2_lt(d: Nat, n: Nat, e: N.LE(1n+d, n)) -> N.LE(1n+W.pow2(d), W.pow2(n)):
  match d n:
    case _ 0n:
      match e:
    case 0n 1n++q:
      W.twice_lt(True{}, 0n, W.pow2(q), W.pow2_pos(q))
    case 1n++p 1n++q:
      W.twice_lt(False{}, W.pow2(p), W.pow2(q), pow2_lt(p, q, e))

# the mask of Array.get and Array.swap keeps a place inside the array
def mask(+d: Nat, +k: Nat, lt: N.LE(1n+k, W.pow2(d))) -> {u32(k) == U32.and(u32(k), U32.sub(u32(W.pow2(d)), 1)) : U32}:
  %W.ones_nat(d) : {u32(k) == U32.and(u32(k), U32.sub(u32(_), 1)) : U32}
  %N.add_comm(low(d), 1n) : {u32(k) == U32.and(u32(k), U32.sub(u32(_), 1)) : U32}
  %Equal.sym(U32, U32.sub(u32(Nat.add(low(d), 1n)), 1), u32(low(d)), sub_u32(low(d), 1n)) : {u32(k) == U32.and(u32(k), _) : U32}
  %and_low(32n, k, d, lt) : {U32{_} == U32.and(u32(k), u32(low(d))) : U32}
  {==}

def halve(+p: Nat, deep: N.LE(2n+p, 32n)) -> {u32(W.pow2(p)) == U32.shr(u32(W.pow2(1n+p))) : U32}:
  %Equal.sym(Word(32n), Word.shr(32n, W.enc(32n, W.pow2(1n+p))), W.enc(32n, W.half(W.pow2(1n+p))),
    shr_enc(32n, W.pow2(1n+p), pow2_lt(1n+p, 32n, deep)))
    : {u32(W.pow2(p)) == U32{_} : U32}
  %W.half_twice(False{}, W.pow2(p)) : {u32(W.pow2(p)) == u32(_) : U32}
  {==}

# the test at a node of depth 1 + p
def test(+p: Nat, +k: Nat, +lt: N.LE(1n+k, W.pow2(1n+p)), +deep: N.LE(2n+p, 32n))
  -> {U32.is_lt(u32(k), U32.shr(u32(W.pow2(1n+p)))) == Nat.is_lt(k, W.pow2(p)) : Bool}:
  %halve(p, deep) : {U32.is_lt(u32(k), _) == Nat.is_lt(k, W.pow2(p)) : Bool}
  +q = W.pow2(1n+p)
  lt_u32(k, W.pow2(p), N.le_trans(1n+k, q, W.pow2(32n), lt, N.le_trans(q, 1n+q, W.pow2(32n), N.le_succ(q), pow2_lt(1n+p, 32n, deep))),
    pow2_lt(p, 32n, N.le_trans(1n+p, 2n+p, 32n, N.le_succ(1n+p), deep)))

# the right half starts at place 2^p
def right(+p: Nat, +k: Nat, ge: N.LE(W.pow2(p), k)) -> {u32(Nat.sub(k, W.pow2(p))) == U32.sub(u32(k), u32(W.pow2(p))) : U32}:
  +q = W.pow2(p)
  +j = Nat.sub(k, q)
  %N.add_sub(k, q, ge) : {u32(j) == U32.sub(u32(_), u32(q)) : U32}
  %N.add_comm(j, q) : {u32(j) == U32.sub(u32(_), u32(q)) : U32}
  Equal.sym(U32, U32.sub(u32(Nat.add(j, q)), u32(q)), u32(j), sub_u32(j, q))

def right_lt(+p: Nat, +k: Nat, lt: N.LE(1n+k, W.pow2(1n+p)), ge: N.LE(W.pow2(p), k)) -> N.LE(1n+Nat.sub(k, W.pow2(p)), W.pow2(p)):
  +q = W.pow2(p)
  N.sub_lt(q, k, q, (%Equal.sym(Nat, Nat.add(q, q), Nat.double(q), N.double_self(q)) : N.LE(1n+k, _); lt), ge)

def size(d: Nat, -T: Type, -a: Array<T>, s: Shape(T, d, a)) -> {(a, u32(W.pow2(d))) == Array.size(T, a) : Array<T> & U32}:
  match d s:
    case 0n Leaf{x, e}:
      %e : {(_, 1) == Array.size(T, _) : Array<T> & U32}
      {==}
    case 1n++p Node{xs, ys, e, l, r}:
      %e : {(_, u32(W.pow2(1n+p))) == Array.size(T, _) : Array<T> & U32}
      %size(p, T, xs, l) : {(ANode{xs, ys}, u32(W.pow2(1n+p))) == Array.size.node(T, ys, _) : Array<T> & U32}
      %W.shl_enc(32n, W.pow2(p)) : {(ANode{xs, ys}, U32{_}) == (ANode{xs, ys}, U32.shl(u32(W.pow2(p)))) : Array<T> & U32}
      {==}

def left_true(+p: Nat, +k: Nat, lt: N.LE(1n+k, W.pow2(1n+p)), deep: N.LE(2n+p, 32n),
  z: {True{} == U32.is_lt(u32(k), U32.shr(u32(W.pow2(1n+p)))) : Bool})
  -> {True{} == Nat.is_lt(k, W.pow2(p)) : Bool}:
  %test(p, k, lt, deep) : {True{} == _ : Bool}
  z

def left_false(+p: Nat, +k: Nat, lt: N.LE(1n+k, W.pow2(1n+p)), deep: N.LE(2n+p, 32n),
  z: {False{} == U32.is_lt(u32(k), U32.shr(u32(W.pow2(1n+p)))) : Bool})
  -> {False{} == Nat.is_lt(k, W.pow2(p)) : Bool}:
  %test(p, k, lt, deep) : {False{} == _ : Bool}
  z

# the walk down to place k
def get_go(d: Nat, -T: Data, -a: Array<T>, s: Shape(T, d, a), +k: Nat, +lt: N.LE(1n+k, W.pow2(d)), +deep: N.LE(1n+d, 32n), z: Bool,
  ez: {z == U32.is_lt(u32(k), U32.shr(u32(W.pow2(d)))) : Bool})
  -> {(a, at(T, d, a, k)) == Array.get.go(T, a, u32(W.pow2(d)), u32(k), z) : Array<T> & T}:
  match d s z:
    case 0n Leaf{x, e} True{}:
      %e : {(_, at(T, 0n, _, k)) == Array.get.go(T, _, 1, u32(k), True{}) : Array<T> & T}
      {==}
    case 0n Leaf{x, e} False{}:
      %e : {(_, at(T, 0n, _, k)) == Array.get.go(T, _, 1, u32(k), False{}) : Array<T> & T}
      {==}
    case 1n++p Node{xs, ys, e, l, r} True{}:
      +t = left_true(p, k, lt, deep, ez)
      %e : {(_, at(T, 1n+p, _, k)) == Array.get.go(T, _, u32(W.pow2(1n+p)), u32(k), True{}) : Array<T> & T}
      %t : {(ANode{xs, ys}, Bool.pick(T, _, at(T, p, xs, k), at(T, p, ys, Nat.sub(k, W.pow2(p)))))
          == Array.get.go(T, ANode{xs, ys}, u32(W.pow2(1n+p)), u32(k), True{}) : Array<T> & T}
      %halve(p, deep) : {(ANode{xs, ys}, at(T, p, xs, k))
          == Array.swap.lo(T, ys, Array.get.go(T, xs, _, u32(k), U32.is_lt(u32(k), U32.shr(_)))) : Array<T> & T}
      %get_go(p, T, xs, l, k, N.is_lt_sound(k, W.pow2(p), t), N.le_trans(1n+p, 2n+p, 32n, N.le_succ(1n+p), deep),
        U32.is_lt(u32(k), U32.shr(u32(W.pow2(p)))), {==})
        : {(ANode{xs, ys}, at(T, p, xs, k)) == Array.swap.lo(T, ys, _) : Array<T> & T}
      {==}
    case 1n++p Node{xs, ys, e, l, r} False{}:
      +t = left_false(p, k, lt, deep, ez)
      +ge = N.is_lt_other(k, W.pow2(p), t)
      +j = Nat.sub(k, W.pow2(p))
      %e : {(_, at(T, 1n+p, _, k)) == Array.get.go(T, _, u32(W.pow2(1n+p)), u32(k), False{}) : Array<T> & T}
      %t : {(ANode{xs, ys}, Bool.pick(T, _, at(T, p, xs, k), at(T, p, ys, j)))
          == Array.get.go(T, ANode{xs, ys}, u32(W.pow2(1n+p)), u32(k), False{}) : Array<T> & T}
      %halve(p, deep) : {(ANode{xs, ys}, at(T, p, ys, j))
          == Array.swap.hi(T, xs, Array.get.go(T, ys, _, U32.sub(u32(k), _), U32.is_lt(U32.sub(u32(k), _), U32.shr(_)))) : Array<T> & T}
      %right(p, k, ge) : {(ANode{xs, ys}, at(T, p, ys, j))
          == Array.swap.hi(T, xs, Array.get.go(T, ys, u32(W.pow2(p)), _, U32.is_lt(_, U32.shr(u32(W.pow2(p)))))) : Array<T> & T}
      %get_go(p, T, ys, r, j, right_lt(p, k, lt, ge), N.le_trans(1n+p, 2n+p, 32n, N.le_succ(1n+p), deep),
        U32.is_lt(u32(j), U32.shr(u32(W.pow2(p)))), {==})
        : {(ANode{xs, ys}, at(T, p, ys, j)) == Array.swap.hi(T, xs, _) : Array<T> & T}
      {==}

# LAW: a read returns the same array and the value at place k
law get_spec:
  for +d: Nat
  for -T: Data
  for -a: Array<T>
  for +k: Nat
  for +s: Shape(T, d, a)
  for +room: N.LE(1n+k, W.pow2(d))
  for +deep: N.LE(1n+d, 32n)
  {(a, at(T, d, a, k)) == Array.get(T, a, U32.from_nat(k)) : Array<T> & T}

def get_spec(d, T, a, k, s, room, deep):
  %from_nat(k) : {(a, at(T, d, a, k)) == Array.get(T, a, _) : Array<T> & T}
  %size(d, T, a, s) : {(a, at(T, d, a, k)) == Array.get.at(T, u32(k), _) : Array<T> & T}
  %mask(d, k, room) : {(a, at(T, d, a, k)) == Array.get.go(T, a, u32(W.pow2(d)), _, U32.is_lt(_, U32.shr(u32(W.pow2(d))))) : Array<T> & T}
  get_go(d, T, a, s, k, room, deep, U32.is_lt(u32(k), U32.shr(u32(W.pow2(d)))), {==})

# the same walk with a new value for place k
def swap_go(d: Nat, -T: Type, -a: Array<T>, s: Shape(T, d, a), +k: Nat, -v: T, +lt: N.LE(1n+k, W.pow2(d)), +deep: N.LE(1n+d, 32n), z: Bool,
  ez: {z == U32.is_lt(u32(k), U32.shr(u32(W.pow2(d)))) : Bool})
  -> {(put(T, d, a, k, v, left(d, k)), at(T, d, a, k)) == Array.swap.go(T, a, u32(W.pow2(d)), u32(k), v, z) : Array<T> & T}:
  match d s z:
    case 0n Leaf{x, e} True{}:
      %e : {(put(T, 0n, _, k, v, True{}), at(T, 0n, _, k)) == Array.swap.go(T, _, 1, u32(k), v, True{}) : Array<T> & T}
      {==}
    case 0n Leaf{x, e} False{}:
      %e : {(put(T, 0n, _, k, v, True{}), at(T, 0n, _, k)) == Array.swap.go(T, _, 1, u32(k), v, False{}) : Array<T> & T}
      {==}
    case 1n++p Node{xs, ys, e, l, r} True{}:
      +t = left_true(p, k, lt, deep, ez)
      -new = put(T, p, xs, k, v, left(p, k))
      %e : {(put(T, 1n+p, _, k, v, left(1n+p, k)), at(T, 1n+p, _, k))
          == Array.swap.go(T, _, u32(W.pow2(1n+p)), u32(k), v, True{}) : Array<T> & T}
      %t : {(put(T, 1n+p, ANode{xs, ys}, k, v, _), Bool.pick(T, _, at(T, p, xs, k), at(T, p, ys, Nat.sub(k, W.pow2(p)))))
          == Array.swap.go(T, ANode{xs, ys}, u32(W.pow2(1n+p)), u32(k), v, True{}) : Array<T> & T}
      %halve(p, deep) : {(ANode{new, ys}, at(T, p, xs, k))
          == Array.swap.lo(T, ys, Array.swap.go(T, xs, _, u32(k), v, U32.is_lt(u32(k), U32.shr(_)))) : Array<T> & T}
      %swap_go(p, T, xs, l, k, v, N.is_lt_sound(k, W.pow2(p), t), N.le_trans(1n+p, 2n+p, 32n, N.le_succ(1n+p), deep),
        U32.is_lt(u32(k), U32.shr(u32(W.pow2(p)))), {==})
        : {(ANode{new, ys}, at(T, p, xs, k)) == Array.swap.lo(T, ys, _) : Array<T> & T}
      {==}
    case 1n++p Node{xs, ys, e, l, r} False{}:
      +t = left_false(p, k, lt, deep, ez)
      +ge = N.is_lt_other(k, W.pow2(p), t)
      +j = Nat.sub(k, W.pow2(p))
      -new = put(T, p, ys, j, v, left(p, j))
      %e : {(put(T, 1n+p, _, k, v, left(1n+p, k)), at(T, 1n+p, _, k))
          == Array.swap.go(T, _, u32(W.pow2(1n+p)), u32(k), v, False{}) : Array<T> & T}
      %t : {(put(T, 1n+p, ANode{xs, ys}, k, v, _), Bool.pick(T, _, at(T, p, xs, k), at(T, p, ys, j)))
          == Array.swap.go(T, ANode{xs, ys}, u32(W.pow2(1n+p)), u32(k), v, False{}) : Array<T> & T}
      %halve(p, deep) : {(ANode{xs, new}, at(T, p, ys, j))
          == Array.swap.hi(T, xs, Array.swap.go(T, ys, _, U32.sub(u32(k), _), v, U32.is_lt(U32.sub(u32(k), _), U32.shr(_)))) : Array<T> & T}
      %right(p, k, ge) : {(ANode{xs, new}, at(T, p, ys, j))
          == Array.swap.hi(T, xs, Array.swap.go(T, ys, u32(W.pow2(p)), _, v, U32.is_lt(_, U32.shr(u32(W.pow2(p)))))) : Array<T> & T}
      %swap_go(p, T, ys, r, j, v, right_lt(p, k, lt, ge), N.le_trans(1n+p, 2n+p, 32n, N.le_succ(1n+p), deep),
        U32.is_lt(u32(j), U32.shr(u32(W.pow2(p)))), {==})
        : {(ANode{xs, new}, at(T, p, ys, j)) == Array.swap.hi(T, xs, _) : Array<T> & T}
      {==}

# LAW: a swap puts v at place k and hands out what was there. T may be a
# type of functions, which nobody can copy.
law swap_spec:
  for +d: Nat
  for -T: Type
  for -a: Array<T>
  for +k: Nat
  for -v: T
  for +s: Shape(T, d, a)
  for +room: N.LE(1n+k, W.pow2(d))
  for +deep: N.LE(1n+d, 32n)
  {(put(T, d, a, k, v, left(d, k)), at(T, d, a, k)) == Array.swap(T, a, U32.from_nat(k), v) : Array<T> & T}

def swap_spec(d, T, a, k, v, s, room, deep):
  -new = put(T, d, a, k, v, left(d, k))
  -old = at(T, d, a, k)
  %from_nat(k) : {(new, old) == Array.swap(T, a, _, v) : Array<T> & T}
  %size(d, T, a, s) : {(new, old) == Array.swap.at(T, u32(k), v, _) : Array<T> & T}
  %mask(d, k, room) : {(new, old) == Array.swap.go(T, a, u32(W.pow2(d)), _, v, U32.is_lt(_, U32.shr(u32(W.pow2(d))))) : Array<T> & T}
  swap_go(d, T, a, s, k, v, room, deep, U32.is_lt(u32(k), U32.shr(u32(W.pow2(d)))), {==})

# What a swap leaves behind
# -------------------------

# LAW: the new array is full again
law put_full:
  for  d: Nat
  for -T: Type
  for -a: Array<T>
  for +k: Nat
  for -v: T
  for  s: Shape(T, d, a)
  for  side: Bool
  Shape(T, d, put(T, d, a, k, v, side))

def put_full(d, T, a, k, v, s, side):
  match d s side:
    case 0n Leaf{x, e} side:
      %e : Shape(T, 0n, put(T, 0n, _, k, v, side))
      Leaf{v, {==}}
    case 1n++p Node{xs, ys, e, l, r} True{}:
      %e : Shape(T, 1n+p, put(T, 1n+p, _, k, v, True{}))
      Node{put(T, p, xs, k, v, left(p, k)), ys, {==}, put_full(p, T, xs, k, v, l, left(p, k)), r}
    case 1n++p Node{xs, ys, e, l, r} False{}:
      +j = Nat.sub(k, W.pow2(p))
      %e : Shape(T, 1n+p, put(T, 1n+p, _, k, v, False{}))
      Node{xs, put(T, p, ys, j, v, left(p, j)), {==}, l, put_full(p, T, ys, j, v, r, left(p, j))}

def one_place(k: Nat, j: Nat, ke: N.LE(1n+k, 1n), je: N.LE(1n+j, 1n)) -> {True{} == Nat.is_eq(k, j) : Bool}:
  match k j:
    case 0n 0n:
      {==}
    case 0n 1n+q:
      match je:
    case 1n+p _:
      match ke:

def put_at(d: Nat, -T: Type, -a: Array<T>, s: Shape(T, d, a), +k: Nat, -v: T, +ke: N.LE(1n+k, W.pow2(d)), +j: Nat,
  +je: N.LE(1n+j, W.pow2(d)),
  kl: Bool, +ek: {kl == left(d, k) : Bool}, jl: Bool, +ej: {jl == left(d, j) : Bool})
  -> {at(T, d, put(T, d, a, k, v, kl), j) == Bool.pick(T, Nat.is_eq(k, j), v, at(T, d, a, j)) : T}:
  match d s kl jl:
    case 0n Leaf{x, e} kl _:
      %e : {at(T, 0n, put(T, 0n, _, k, v, kl), j) == Bool.pick(T, Nat.is_eq(k, j), v, at(T, 0n, _, j)) : T}
      %one_place(k, j, ke, je) : {v == Bool.pick(T, _, v, x) : T}
      {==}
    case 1n++p Node{xs, ys, e, l, r} True{} True{}:
      -new = put(T, p, xs, k, v, left(p, k))
      -other = at(T, p, ys, Nat.sub(j, W.pow2(p)))
      %e : {at(T, 1n+p, put(T, 1n+p, _, k, v, True{}), j) == Bool.pick(T, Nat.is_eq(k, j), v, at(T, 1n+p, _, j)) : T}
      %ej : {Bool.pick(T, _, at(T, p, new, j), other) == Bool.pick(T, Nat.is_eq(k, j), v, Bool.pick(T, _, at(T, p, xs, j), other)) : T}
      put_at(p, T, xs, l, k, v, N.is_lt_sound(k, W.pow2(p), ek), j, N.is_lt_sound(j, W.pow2(p), ej), left(p, k), {==}, left(p, j), {==})
    case 1n++p Node{xs, ys, e, l, r} True{} False{}:
      -new = put(T, p, xs, k, v, left(p, k))
      -other = at(T, p, ys, Nat.sub(j, W.pow2(p)))
      %e : {at(T, 1n+p, put(T, 1n+p, _, k, v, True{}), j) == Bool.pick(T, Nat.is_eq(k, j), v, at(T, 1n+p, _, j)) : T}
      %ej : {Bool.pick(T, _, at(T, p, new, j), other) == Bool.pick(T, Nat.is_eq(k, j), v, Bool.pick(T, _, at(T, p, xs, j), other)) : T}
      %N.is_eq_less(k, j, N.le_trans(1n+k, W.pow2(p), j, N.is_lt_sound(k, W.pow2(p), ek), N.is_lt_other(j, W.pow2(p), ej)))
        : {other == Bool.pick(T, _, v, other) : T}
      {==}
    case 1n++p Node{xs, ys, e, l, r} False{} True{}:
      +i = Nat.sub(k, W.pow2(p))
      -new = put(T, p, ys, i, v, left(p, i))
      -other = Nat.sub(j, W.pow2(p))
      %e : {at(T, 1n+p, put(T, 1n+p, _, k, v, False{}), j) == Bool.pick(T, Nat.is_eq(k, j), v, at(T, 1n+p, _, j)) : T}
      %ej : {Bool.pick(T, _, at(T, p, xs, j), at(T, p, new, other))
          == Bool.pick(T, Nat.is_eq(k, j), v, Bool.pick(T, _, at(T, p, xs, j), at(T, p, ys, other))) : T}
      %N.is_eq_more(k, j, N.le_trans(1n+j, W.pow2(p), k, N.is_lt_sound(j, W.pow2(p), ej), N.is_lt_other(k, W.pow2(p), ek)))
        : {at(T, p, xs, j) == Bool.pick(T, _, v, at(T, p, xs, j)) : T}
      {==}
    case 1n++p Node{xs, ys, e, l, r} False{} False{}:
      +i = Nat.sub(k, W.pow2(p))
      +h = Nat.sub(j, W.pow2(p))
      +ki = N.is_lt_other(k, W.pow2(p), ek)
      +jh = N.is_lt_other(j, W.pow2(p), ej)
      -new = put(T, p, ys, i, v, left(p, i))
      %e : {at(T, 1n+p, put(T, 1n+p, _, k, v, False{}), j) == Bool.pick(T, Nat.is_eq(k, j), v, at(T, 1n+p, _, j)) : T}
      %ej : {Bool.pick(T, _, at(T, p, xs, j), at(T, p, new, h))
          == Bool.pick(T, Nat.is_eq(k, j), v, Bool.pick(T, _, at(T, p, xs, j), at(T, p, ys, h))) : T}
      %N.is_eq_sub(W.pow2(p), k, j, ki, jh) : {at(T, p, new, h) == Bool.pick(T, _, v, at(T, p, ys, h)) : T}
      put_at(p, T, ys, r, i, v, right_lt(p, k, ke, ki), h, right_lt(p, j, je, jh), left(p, i), {==}, left(p, h), {==})

# LAW: only place k changes
law put_spec:
  for +d: Nat
  for -T: Type
  for -a: Array<T>
  for +k: Nat
  for -v: T
  for  s: Shape(T, d, a)
  for +room: N.LE(1n+k, W.pow2(d))
  for +j: Nat
  for +in: N.LE(1n+j, W.pow2(d))
  {at(T, d, put(T, d, a, k, v, left(d, k)), j) == Bool.pick(T, Nat.is_eq(k, j), v, at(T, d, a, j)) : T}

def put_spec(d, T, a, k, v, s, room, j, in):
  put_at(d, T, a, s, k, v, room, j, in, left(d, k), {==}, left(d, j), {==})
