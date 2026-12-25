# Count the positions where two inputs hold different bytes. A byte past the
# end of the shorter input has no partner, so it counts too.

import Base
import ./numbers.bend as N
import ./words.bend as W

def one_if(b: Bool) -> Nat:
  match b:
    case False{}:
      0n
    case True{}:
      1n

def len(xs: +List<U32>) -> Nat:
  List.length(&2, U32, xs)

def differences(a: +List<U32>, b: +List<U32>) -> Nat:
  match a b:
    case Nil{} b:
      len(b)
    case x <> s Nil{}:
      1n+len(s)
    case x <> s y <> t:
      Nat.add(one_if(U32.is_ne(x, y)), differences(s, t))

# how many bytes have no partner
def unpaired(+a: +List<U32>, +b: +List<U32>) -> Nat:
  Nat.add(Nat.sub(len(a), len(b)), Nat.sub(len(b), len(a)))

def longer(a: +List<U32>, b: +List<U32>) -> Nat:
  Nat.max(len(a), len(b))

# every shared position holds the same byte
def all_equal(a: +List<U32>, b: +List<U32>) -> Bool:
  match a b:
    case x <> s y <> t:
      U32.is_eq(x, y) && all_equal(s, t)
    case _ _:
      True{}

# every shared position holds different bytes
def all_differ(a: +List<U32>, b: +List<U32>) -> Bool:
  match a b:
    case x <> s y <> t:
      U32.is_ne(x, y) && all_differ(s, t)
    case _ _:
      True{}

# LAW: an input does not differ from itself
law same_is_zero:
  for +a: +List<U32>
  {differences(a, a) == 0n : Nat}

# LAW: only equal inputs have no differences
law zero_is_same:
  for +a: +List<U32>
  for +b: +List<U32>
  for  e: {differences(a, b) == 0n : Nat}
  {a == b : +List<U32>}

# LAW: the count is at least the difference in length, and exactly that
# when the shared part matches and only then
law at_least:
  for +a: +List<U32>
  for +b: +List<U32>
  N.LE(unpaired(a, b), differences(a, b)) & {Nat.is_eq(differences(a, b), unpaired(a, b)) == all_equal(a, b) : Bool}

# LAW: the count is at most the longer length, and exactly that when no
# shared position matches and only then
law at_most:
  for +a: +List<U32>
  for +b: +List<U32>
  N.LE(differences(a, b), longer(a, b)) & {Nat.is_eq(differences(a, b), longer(a, b)) == all_differ(a, b) : Bool}

# LAW: the count for a block of up to 192 bytes fits in 8 bits
law block_fits:
  for +a: +List<U32>
  for +b: +List<U32>
  for  room: N.LE(longer(a, b), 192n)
  {Word.to_nat(8n, W.enc(8n, differences(a, b))) == differences(a, b) : Nat}

# proof
# -----

def same_is_zero(a):
  match a:
    case Nil{}:
      {==}
    case x <> s:
      %W.self_u32(x) : {Nat.add(one_if(Bool.not(_)), differences(s, s)) == 0n : Nat}
      same_is_zero(s)

def no_zero(-T: Type, -n: Nat, e: {1n+n == 0n : Nat}) -> T:
  N.clash(T, (%e : {True{} == Nat.is_lt(0n, _) : Bool}; {==}))

def zero_is_same.byte(+x: U32, +y: U32, -s: +List<U32>, -t: +List<U32>, -d: Nat, q: Bool, eq: {q == U32.is_eq(x, y) : Bool},
  e: {Nat.add(one_if(Bool.not(q)), d) == 0n : Nat}, ih: {d == 0n : Nat} -> {s == t : +List<U32>}) -> {x <> s == y <> t : +List<U32>}:
  match q:
    case True{}:
      %W.same_u32(x, y, eq) : {x <> s == _ <> t : +List<U32>}
      %ih(e) : {x <> s == x <> _ : +List<U32>}
      {==}
    case False{}:
      no_zero({x <> s == y <> t : +List<U32>}, d, e)

def zero_is_same(a, b, e):
  match a b:
    case Nil{} Nil{}:
      {==}
    case Nil{} y <> t:
      no_zero({Nil{} == y <> t : +List<U32>}, len(t), e)
    case x <> s Nil{}:
      no_zero({x <> s == Nil{} : +List<U32>}, len(s), e)
    case x <> s y <> t:
      zero_is_same.byte(x, y, s, t, differences(s, t), U32.is_eq(x, y), {==}, e, h => zero_is_same(s, t, h))

# all bounds at once: d differences, u without a partner, m in the longer one
def Bounds(d: Nat, u: Nat, m: Nat, same: Bool, other: Bool) -> Type:
  (N.LE(u, d) & {Nat.is_eq(d, u) == same : Bool}) & (N.LE(d, m) & {Nat.is_eq(d, m) == other : Bool})

def bounds.byte(q: Bool, +d: Nat, +u: Nat, +m: Nat, -same: Bool, -other: Bool, b: Bounds(d, u, m, same, other))
  -> Bounds(Nat.add(one_if(Bool.not(q)), d), u, 1n+m, q && same, Bool.not(q) && other):
  match q b:
    case True{} Tuple{l, Tuple{+dm, eo}}:
      (l, (N.le_trans(d, m, 1n+m, dm, N.le_succ(m)), (%N.is_eq_less(d, 1n+m, dm) : {_ == False{} : Bool}; {==})))
    case False{} Tuple{Tuple{+ud, es}, h}:
      ((N.le_trans(u, d, 1n+d, ud, N.le_succ(d)), (%N.is_eq_more(1n+d, u, ud) : {_ == False{} : Bool}; {==})), h)

# one input has ended, and the other has n more bytes
def bounds.end(+n: Nat) -> Bounds(n, n, n, True{}, True{}):
  +e = Equal.sym(Bool, True{}, Nat.is_eq(n, n), N.is_eq_self(n))
  ((N.le_refl(n), e), (N.le_refl(n), e))

def bounds(+a: +List<U32>, +b: +List<U32>) -> Bounds(differences(a, b), unpaired(a, b), longer(a, b), all_equal(a, b), all_differ(a, b)):
  match a b:
    case Nil{} b:
      +n = len(b)
      %N.sub_zero(n) : Bounds(n, _, n, True{}, True{})
      bounds.end(n)
    case x <> s Nil{}:
      +n = len(s)
      %N.add_zero(n) : Bounds(1n+n, 1n+_, 1n+n, True{}, True{})
      bounds.end(1n+n)
    case x <> s y <> t:
      bounds.byte(U32.is_eq(x, y), differences(s, t), unpaired(s, t), longer(s, t), all_equal(s, t), all_differ(s, t), bounds(s, t))

def at_least(a, b):
  Pair.fst(N.LE(unpaired(a, b), differences(a, b)) & {Nat.is_eq(differences(a, b), unpaired(a, b)) == all_equal(a, b) : Bool},
    N.LE(differences(a, b), longer(a, b)) & {Nat.is_eq(differences(a, b), longer(a, b)) == all_differ(a, b) : Bool}, bounds(a, b))

def at_most(a, b):
  Pair.snd(N.LE(unpaired(a, b), differences(a, b)) & {Nat.is_eq(differences(a, b), unpaired(a, b)) == all_equal(a, b) : Bool},
    N.LE(differences(a, b), longer(a, b)) & {Nat.is_eq(differences(a, b), longer(a, b)) == all_differ(a, b) : Bool}, bounds(a, b))

def block_fits(a, b, room):
  +d = differences(a, b)
  +m = longer(a, b)
  W.to_nat_enc(8n, d, N.le_trans(1n+d, 1n+m, 256n,
    Pair.fst(N.LE(d, m), {Nat.is_eq(d, m) == all_differ(a, b) : Bool}, at_most(a, b)), N.le_trans(1n+m, 193n, 256n, room, Unit{})))
