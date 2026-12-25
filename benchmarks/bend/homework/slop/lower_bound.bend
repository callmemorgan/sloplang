# Find the first byte at least as large as key in a sorted run of bytes. The
# run is the front of an array, which the search hands back when it is done.
# Places are Nat, so nothing wraps. Only the read itself takes a U32.

import Base
import ./numbers.bend as N
import ./words.bend as W
import ./arrays.bend as A
import ./middle.bend as M

def Run() -> Type:
  Array<U32>

# the byte at place i of an array of depth d
def byte(+d: Nat, a: Run, i: Nat) -> Nat:
  U32.to_nat(A.at(U32, d, a, i))

# each of the first len bytes is at most the next one
type Rises<-d: Nat, -a: Run, -p: Nat> is Data:
  Rises{step: N.LE(byte(d, a, p), byte(d, a, 1n+p)), rest: Sorted(d, a, 1n+p)}

def Sorted(-d: Nat, -a: Run, len: Nat) -> Data:
  match len:
    case 0n:
      Unit
    case 1n:
      Unit
    case 2n++p:
      Rises<d, a, p>

# A read needs evidence that place i is one of the len bytes.
def read(a: Run, i: Nat, -len: Nat, -in: N.LE(1n+i, len)) -> Run & U32:
  Array.get(U32, a, U32.from_nat(i))

def pick(a: Run, +lo: Nat, +h: Nat, m: Nat, -len: Nat, -hm: N.LE(h, m), -in: N.LE(1n+Nat.add(m, lo), len),
  go: Run -> @l: Nat -> @n: Nat -> @-in: N.LE(Nat.add(n, l), len) -> Run & Nat, below: Bool) -> Run & Nat:
  match below:
    case True{}:
      go(a, 1n+Nat.add(h, lo), Nat.sub(m, h), M.right_in(m, h, lo, len, hm, in))
    case False{}:
      go(a, lo, h, M.left_in(m, h, lo, len, hm, in))

# r is the array and the byte in the middle
def look(r: Run & U32, key: Nat, +lo: Nat, +h: Nat, m: Nat, -len: Nat, -hm: N.LE(h, m), -in: N.LE(1n+Nat.add(m, lo), len),
  go: Run -> @l: Nat -> @n: Nat -> @-in: N.LE(Nat.add(n, l), len) -> Run & Nat) -> Run & Nat:
  (a, x) = r
  pick(a, lo, h, m, len, hm, in, go, Nat.is_lt(U32.to_nat(x), key))

# n places from lo on are open. Fuel n is always enough.
def search(fuel: Nat, a: Run, +key: Nat, +lo: Nat, n: Nat, -len: Nat, -in: N.LE(Nat.add(n, lo), len)) -> Run & Nat:
  match fuel n:
    case 1n+f 1n++m:
      +h = Nat.div(m, 2n)
      look(read(a, Nat.add(h, lo), len, M.mid_in(m, h, lo, len, M.half_le(m), in)), key, lo, h, m, len, M.half_le(m), in,
        b => l => k => e => search(f, b, key, l, k, len, e))
    case _ _:
      (a, lo)

# The evidence: the array is full to depth d, holds len bytes and they rise.
def lower_bound(a: Run, +len: Nat, key: Nat, -d: Nat, -full: A.Full(U32, d, a), -deep: N.LE(1n+d, 32n), -room: N.LE(len, W.pow2(d)),
  -s: Sorted(d, a, len)) -> Run & Nat:
  search(len, a, key, 0n, len, len, (%N.add_zero(len) : N.LE(_, len); N.le_refl(len)))

def found(a: Run, +len: Nat, key: Nat, -d: Nat, -full: A.Full(U32, d, a), -deep: N.LE(1n+d, 32n), -room: N.LE(len, W.pow2(d)),
  -s: Sorted(d, a, len)) -> Nat:
  Pair.snd(Run, Nat, lower_bound(a, len, key, d, full, deep, room, s))

def abbc() -> Run:
  ANode{ANode{ALeaf{97}, ALeaf{98}}, ANode{ALeaf{98}, ALeaf{99}}}

def find(key: Nat) -> Nat:
  found(abbc(), 4n, key, 2n, A.Both{A.Both{Unit{}, Unit{}}, A.Both{Unit{}, Unit{}}}, Unit{}, Unit{},
    Rises{Unit{}, Rises{Unit{}, Rises{Unit{}, Unit{}}}})

def main() -> IO(Unit):
  IO.exit(Bool.pick(U32,
    Nat.is_eq(find(98n), 1n)
      && Nat.is_eq(found(ALeaf{0}, 0n, 0n, 0n, Unit{}, Unit{}, Unit{}, Unit{}), 0n)
      && Nat.is_eq(find(100n), 4n), 0, 1))

# What an answer promises. The array comes back unchanged and the answer is
# at most the length. A byte before it is below key, any later one is not.
def Answer(-d: Nat, -a: Run, -len: Nat, -key: Nat, -j: Nat, r: Run & Nat) -> Type:
  match r:
    case (back, out):
      {back == a : Run} & N.LE(out, len) & (N.LE(1n+j, out) -> N.LE(1n+byte(d, a, j), key))
        & (N.LE(out, j) -> N.LE(1n+j, len) -> N.LE(key, byte(d, a, j)))

# LAW: the search keeps this promise for every sorted run and every place j
law answer:
  for +d: Nat
  for  a: Run
  for +len: Nat
  for +key: Nat
  for  full: A.Full(U32, d, a)
  for +deep: N.LE(1n+d, 32n)
  for +room: N.LE(len, W.pow2(d))
  for +s: Sorted(d, a, len)
  for +j: Nat
  Answer(d, a, len, key, j, lower_bound(a, len, key, d, full, deep, room, s))

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def main_ok():
  {==}

# An array can be used only once, so the proof speaks about a copy.
type Tree is Data:
  One{x: U32}
  Two{l: Tree, r: Tree}

def of(t: Tree) -> Run:
  match t:
    case One{x}:
      ALeaf{x}
    case Two{l, r}:
      ANode{of(l), of(r)}

def Copy(-a: Run) -> Type:
  &t: Tree -> {of(t) == a : Run}

def copy.node(-xs: Run, -ys: Run, l: Copy(xs), r: Copy(ys)) -> Copy(ANode{xs, ys}):
  (t, e) = l
  (u, f) = r
  (Two{t, u}, (%e : {ANode{of(t), of(u)} == ANode{_, ys} : Run}; %f : {ANode{of(t), of(u)} == ANode{of(t), _} : Run}; {==}))

def copy(a: Run) -> Copy(a):
  match a:
    case ALeaf{x}:
      (One{x}, {==})
    case ANode{xs, ys}:
      copy.node(xs, ys, copy(xs), copy(ys))

# the byte at place i of the copy
def val(+d: Nat, t: Tree, i: Nat) -> Nat:
  byte(d, of(t), i)

def Chain(-d: Nat, -t: Tree, len: Nat) -> Data:
  Sorted(d, of(t), len)

def same(p: Nat, q: Nat, pq: N.LE(p, q), qp: N.LE(q, p)) -> {q == p : Nat}:
  match p q:
    case 0n 0n:
      {==}
    case 0n 1n+b:
      match qp:
    case 1n+a 0n:
      match pq:
    case 1n+a 1n+b:
      %same(a, b, pq, qp) : {1n+b == 1n+_ : Nat}
      {==}

# the step from place p, found in the chain
def step.at(+d: Nat, +t: Tree, +p: Nat, +q: Nat, pq: N.LE(p, q), st: N.LE(val(d, t, q), val(d, t, 1n+q)),
  ih: N.LE(1n+p, q) -> N.LE(val(d, t, p), val(d, t, 1n+p)),
  o: Or(N.LE(q, p), N.LE(1n+p, q))) -> N.LE(val(d, t, p), val(d, t, 1n+p)):
  match o:
    case Inl{qp}:
      %same(p, q, pq, qp) : N.LE(val(d, t, _), val(d, t, 1n+_))
      st
    case Inr{less}:
      ih(less)

def step(+d: Nat, +t: Tree, len: Nat, s: Chain(d, t, len), +p: Nat, +e: N.LE(2n+p, len)) -> N.LE(val(d, t, p), val(d, t, 1n+p)):
  match len s:
    case 0n _:
      match e:
    case 1n _:
      match e:
    case 2n++q Rises{st, rest}:
      step.at(d, t, p, q, e, st, less => step(d, t, 1n+q, rest, p, less), N.le_or_gt(q, p))

def climb(+d: Nat, +t: Tree, +len: Nat, +s: Chain(d, t, len), k: Nat, +i: Nat, +e: N.LE(1n+Nat.add(k, i), len))
  -> N.LE(val(d, t, i), val(d, t, Nat.add(k, i))):
  match k:
    case 0n:
      N.le_refl(val(d, t, i))
    case 1n++p:
      +m = Nat.add(p, i)
      N.le_trans(val(d, t, i), val(d, t, m), val(d, t, 1n+m), climb(d, t, len, s, p, i, N.le_trans(1n+m, 2n+m, len, N.le_succ(1n+m), e)),
        step(d, t, len, s, m, e))

# bytes in a sorted run are in order
def order(+d: Nat, +t: Tree, +len: Nat, +s: Chain(d, t, len), +i: Nat, +j: Nat, +ij: N.LE(i, j), jn: N.LE(1n+j, len))
  -> N.LE(val(d, t, i), val(d, t, j)):
  +e = M.gap(i, j, ij)
  %e : N.LE(val(d, t, i), val(d, t, _))
  climb(d, t, len, s, Nat.sub(j, i), i, (%Equal.sym(Nat, Nat.add(Nat.sub(j, i), i), j, e) : N.LE(1n+_, len); jn))

# what is known about place j while the places from lo to hi are open
def Low(+d: Nat, +t: Tree, +key: Nat, +j: Nat, lo: Nat) -> Type:
  N.LE(1n+j, lo) -> N.LE(1n+val(d, t, j), key)

def High(+d: Nat, +t: Tree, +len: Nat, +key: Nat, +j: Nat, hi: Nat) -> Type:
  N.LE(hi, j) -> N.LE(1n+j, len) -> N.LE(key, val(d, t, j))

def pick_ok(+d: Nat, +t: Tree, +len: Nat, +key: Nat, +s: Chain(d, t, len), +j: Nat, +lo: Nat, +h: Nat, +m: Nat, +hm: N.LE(h, m),
  +in: N.LE(1n+Nat.add(m, lo), len),
  -go: Run -> @l: Nat -> @n: Nat -> @-in: N.LE(Nat.add(n, l), len) -> Run & Nat,
  ih: @+l: Nat -> @+n: Nat -> @fit: N.LE(n, m) -> @+e: N.LE(Nat.add(n, l), len)
    -> @low: Low(d, t, key, j, l) -> @high: High(d, t, len, key, j, Nat.add(n, l))
    -> Answer(d, of(t), len, key, j, go(of(t), l, n, e)),
  low: Low(d, t, key, j, lo), high: High(d, t, len, key, j, 1n+Nat.add(m, lo)), b: Bool,
  eb: {b == Nat.is_lt(val(d, t, Nat.add(h, lo)), key) : Bool})
  -> Answer(d, of(t), len, key, j, pick(of(t), lo, h, m, len, hm, in, go, b)):
  match b:
    case True{}:
      +mid = Nat.add(h, lo)
      ih(1n+mid, Nat.sub(m, h), N.sub_le(m, h), M.right_in(m, h, lo, len, hm, in),
        jl => N.le_trans(1n+val(d, t, j), 1n+val(d, t, mid), key, order(d, t, len, s, j, mid, jl, M.mid_in(m, h, lo, len, hm, in)),
          N.is_lt_sound(val(d, t, mid), key, eb)),
        (%Equal.sym(Nat, Nat.add(Nat.sub(m, h), 1n+mid), 1n+Nat.add(m, lo), M.ends(m, h, lo, hm)) : High(d, t, len, key, j, _); high))
    case False{}:
      +mid = Nat.add(h, lo)
      ih(lo, h, hm, M.left_in(m, h, lo, len, hm, in), low,
        mj => jn => N.le_trans(key, val(d, t, mid), val(d, t, j), N.is_lt_other(val(d, t, mid), key, eb),
          order(d, t, len, s, mid, j, mj, jn)))

def search_ok(f: Nat, +d: Nat, +t: Tree, +full: A.Shape(U32, d, of(t)), +deep: N.LE(1n+d, 32n), +len: Nat, +room: N.LE(len, W.pow2(d)),
  +key: Nat, +s: Chain(d, t, len), +j: Nat, +lo: Nat, n: Nat, +fit: N.LE(n, f), +in: N.LE(Nat.add(n, lo), len),
  low: Low(d, t, key, j, lo), high: High(d, t, len, key, j, Nat.add(n, lo)))
  -> Answer(d, of(t), len, key, j, search(f, of(t), key, lo, n, len, in)):
  match f n:
    case 0n 0n:
      ({==}, in, low, high)
    case 0n 1n+m:
      match fit:
    case 1n+g 0n:
      ({==}, in, low, high)
    case 1n++g 1n++m:
      +h = Nat.div(m, 2n)
      +mid = Nat.add(h, lo)
      +hm = M.half_le(m)
      %A.get_spec(d, U32, of(t), mid, full, N.le_trans(1n+mid, len, W.pow2(d), M.mid_in(m, h, lo, len, hm, in), room), deep)
        : Answer(d, of(t), len, key, j, look(_, key, lo, h, m, len, hm, in, b => l => k => e => search(g, b, key, l, k, len, e)))
      pick_ok(d, t, len, key, s, j, lo, h, m, hm, in, b => l => k => e => search(g, b, key, l, k, len, e),
        l => k => less => e => lw => hg =>
          search_ok(g, d, t, full, deep, len, room, key, s, j, l, k, N.le_trans(k, m, g, less, fit), e, lw, hg),
        low, high, Nat.is_lt(val(d, t, mid), key), {==})

def answer.of(+d: Nat, -a: Run, +len: Nat, +key: Nat, +deep: N.LE(1n+d, 32n), +room: N.LE(len, W.pow2(d)), +j: Nat, c: Copy(a))
  -> @full: A.Full(U32, d, a) -> @+s: Sorted(d, a, len) -> Answer(d, a, len, key, j, lower_bound(a, len, key, d, full, deep, room, s)):
  (+t, e) = c
  %e : @full: A.Full(U32, d, _) -> @+s: Sorted(d, _, len) -> Answer(d, _, len, key, j, lower_bound(_, len, key, d, full, deep, room, s))
  full => s => search_ok(len, d, t, A.shape(d, U32, of(t), full), deep, len, room, key, s, j, 0n, len, N.le_refl(len),
    (%N.add_zero(len) : N.LE(_, len); N.le_refl(len)),
    e => Empty.absurd(N.LE(1n+val(d, t, j), key), e),
    (%N.add_zero(len) : High(d, t, len, key, j, _);
      mj => jn => Empty.absurd(N.LE(key, val(d, t, j)), N.lt_self(j, N.le_trans(1n+j, len, j, jn, mj)))))

def answer(d, a, len, key, full, deep, room, s, j):
  answer.of(d, a, len, key, deep, room, j, copy(a))(full, s)
