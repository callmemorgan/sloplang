# Facts about Nat that Base does not prove. LE(a, b) says a <= b. It
# computes, so Unit{} is all the evidence that two known numbers need.

import Base

# Sums
# ----

def add_zero(a: Nat) -> {a == Nat.add(a, 0n) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %add_zero(p) : {1n+p == 1n+_ : Nat}
      {==}

def add_succ(a: Nat, -b: Nat) -> {1n+Nat.add(a, b) == Nat.add(a, 1n+b) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %add_succ(p, b) : {2n+Nat.add(p, b) == 1n+_ : Nat}
      {==}

def add_comm(a: Nat, +b: Nat) -> {Nat.add(a, b) == Nat.add(b, a) : Nat}:
  match a:
    case 0n:
      add_zero(b)
    case 1n+p:
      %add_succ(b, p) : {1n+Nat.add(p, b) == _ : Nat}
      %add_comm(p, b) : {1n+Nat.add(p, b) == 1n+_ : Nat}
      {==}

def add_assoc(a: Nat, -b: Nat, -c: Nat) -> {Nat.add(a, Nat.add(b, c)) == Nat.add(Nat.add(a, b), c) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %add_assoc(p, b, c) : {1n+Nat.add(p, Nat.add(b, c)) == 1n+_ : Nat}
      {==}

def add_swap(a: Nat, +b: Nat, +c: Nat) -> {Nat.add(b, Nat.add(a, c)) == Nat.add(a, Nat.add(b, c)) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %add_succ(b, Nat.add(p, c)) : {_ == 1n+Nat.add(p, Nat.add(b, c)) : Nat}
      %add_swap(p, b, c) : {1n+Nat.add(b, Nat.add(p, c)) == 1n+_ : Nat}
      {==}

def double_self(b: Nat) -> {Nat.add(b, b) == Nat.double(b) : Nat}:
  match b:
    case 0n:
      {==}
    case 1n++p:
      %add_succ(p, p) : {1n+_ == 2n+Nat.double(p) : Nat}
      %double_self(p) : {2n+Nat.add(p, p) == 2n+_ : Nat}
      {==}

def add_double(+b: Nat, -x: Nat) -> {Nat.add(b, Nat.add(b, x)) == Nat.add(Nat.double(b), x) : Nat}:
  %double_self(b) : {Nat.add(b, Nat.add(b, x)) == Nat.add(_, x) : Nat}
  add_assoc(b, b, x)

def mul_add(a: Nat, -b: Nat, +c: Nat) -> {Nat.add(Nat.mul(a, c), Nat.mul(b, c)) == Nat.mul(Nat.add(a, b), c) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n++p:
      %mul_add(p, b, c) : {Nat.add(Nat.add(c, Nat.mul(p, c)), Nat.mul(b, c)) == Nat.add(c, _) : Nat}
      %add_assoc(c, Nat.mul(p, c), Nat.mul(b, c)) : {_ == Nat.add(c, Nat.add(Nat.mul(p, c), Nat.mul(b, c))) : Nat}
      {==}

def sub_zero(n: Nat) -> {n == Nat.sub(n, 0n) : Nat}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      {==}

# Order
# -----

def LE(a: Nat, b: Nat) -> Data:
  match a b:
    case 0n _:
      Unit
    case 1n+p 0n:
      Empty
    case 1n+p 1n+q:
      LE(p, q)

def le_refl(a: Nat) -> LE(a, a):
  match a:
    case 0n:
      Unit{}
    case 1n+p:
      le_refl(p)

def le_succ(a: Nat) -> LE(a, 1n+a):
  match a:
    case 0n:
      Unit{}
    case 1n+p:
      le_succ(p)

def le_trans(a: Nat, b: Nat, c: Nat, ab: LE(a, b), bc: LE(b, c)) -> LE(a, c):
  match a b c:
    case 0n _ _:
      Unit{}
    case 1n+p 0n _:
      match ab:
    case 1n+p 1n+q 0n:
      match bc:
    case 1n+p 1n+q 1n+r:
      le_trans(p, q, r, ab, bc)

def lt_self(a: Nat, e: LE(1n+a, a)) -> Empty:
  match a:
    case 0n:
      e
    case 1n+p:
      lt_self(p, e)

# two numbers are in order or the second is smaller
def le_or_gt(a: Nat, b: Nat) -> Or(LE(a, b), LE(1n+b, a)):
  match a b:
    case 0n _:
      Inl{Unit{}}
    case 1n+p 0n:
      Inr{Unit{}}
    case 1n+p 1n+q:
      le_or_gt(p, q)

def le_add(a: Nat, -b: Nat) -> LE(a, Nat.add(a, b)):
  match a:
    case 0n:
      Unit{}
    case 1n+p:
      le_add(p, b)

def le_add_left(a: Nat, -b: Nat, -c: Nat, e: LE(b, c)) -> LE(Nat.add(a, b), Nat.add(a, c)):
  match a:
    case 0n:
      e
    case 1n+p:
      le_add_left(p, b, c, e)

def le_add_right(+a: Nat, +b: Nat, +c: Nat, e: LE(a, b)) -> LE(Nat.add(a, c), Nat.add(b, c)):
  %add_comm(c, a) : LE(_, Nat.add(b, c))
  %add_comm(c, b) : LE(Nat.add(c, a), _)
  le_add_left(c, a, b, e)

def le_mul_right(a: Nat, b: Nat, +c: Nat, e: LE(a, b)) -> LE(Nat.mul(a, c), Nat.mul(b, c)):
  match a b:
    case 0n _:
      Unit{}
    case 1n+p 0n:
      match e:
    case 1n++p 1n++q:
      le_add_left(c, Nat.mul(p, c), Nat.mul(q, c), le_mul_right(p, q, c, e))

def le_mul_left(a: Nat, +b: Nat, +c: Nat, +e: LE(b, c)) -> LE(Nat.mul(a, b), Nat.mul(a, c)):
  match a:
    case 0n:
      Unit{}
    case 1n++p:
      le_trans(Nat.add(b, Nat.mul(p, b)), Nat.add(b, Nat.mul(p, c)), Nat.add(c, Nat.mul(p, c)),
        le_add_left(b, Nat.mul(p, b), Nat.mul(p, c), le_mul_left(p, b, c, e)), le_add_right(b, c, Nat.mul(p, c), e))

def sub_le(a: Nat, b: Nat) -> LE(Nat.sub(a, b), a):
  match a b:
    case 0n _:
      Unit{}
    case 1n+p 0n:
      le_refl(p)
    case 1n++p 1n++q:
      le_trans(Nat.sub(p, q), p, 1n+p, sub_le(p, q), le_succ(p))

# taking b away and adding it again
def add_sub(a: Nat, b: Nat, e: LE(b, a)) -> {Nat.add(b, Nat.sub(a, b)) == a : Nat}:
  match a b:
    case 0n 0n:
      {==}
    case 0n 1n+q:
      match e:
    case 1n+p 0n:
      {==}
    case 1n+p 1n+q:
      %add_sub(p, q, e) : {1n+Nat.add(q, Nat.sub(p, q)) == 1n+_ : Nat}
      {==}

# a below b + c leaves less than c without b
def sub_lt(b: Nat, a: Nat, -c: Nat, lt: LE(1n+a, Nat.add(b, c)), ge: LE(b, a)) -> LE(1n+Nat.sub(a, b), c):
  match b a:
    case 0n +a:
      %sub_zero(a) : LE(1n+_, c)
      lt
    case 1n+p 0n:
      match ge:
    case 1n+p 1n+q:
      sub_lt(p, q, c, lt, ge)

# Tests
# -----

def IsTrue(b: Bool) -> Data:
  match b:
    case False{}:
      Empty
    case True{}:
      Unit

# True is not False, so an equation between them proves anything
def clash(-T: Type, e: {True{} == False{} : Bool}) -> T:
  Empty.absurd(T, (%e : IsTrue(_); Unit{}))

# both halves of a test that said True
def and_l(a: Bool, -b: Bool, e: {True{} == a && b : Bool}) -> {True{} == a : Bool}:
  match a:
    case True{}:
      {==}
    case False{}:
      e

def and_r(a: Bool, -b: Bool, e: {True{} == a && b : Bool}) -> {True{} == b : Bool}:
  match a:
    case True{}:
      e
    case False{}:
      clash({True{} == b : Bool}, e)

def is_ge_not_lt(c: Cmp) -> {Bool.not(Cmp.is_lt(c)) == Cmp.is_ge(c) : Bool}:
  match c:
    case LT{}:
      {==}
    case EQ{}:
      {==}
    case GT{}:
      {==}

def not_lt(a: Nat, b: Nat) -> {Bool.not(Nat.is_lt(a, b)) == Nat.is_ge(a, b) : Bool}:
  is_ge_not_lt(Nat.cmp(a, b))

def is_eq_self(n: Nat) -> {True{} == Nat.is_eq(n, n) : Bool}:
  match n:
    case 0n:
      {==}
    case 1n+p:
      is_eq_self(p)

def is_eq_sound(a: Nat, b: Nat, e: {True{} == Nat.is_eq(a, b) : Bool}) -> {a == b : Nat}:
  match a b:
    case 0n 0n:
      {==}
    case 0n 1n+q:
      clash({0n == 1n+q : Nat}, e)
    case 1n+p 0n:
      clash({1n+p == 0n : Nat}, e)
    case 1n+p 1n+q:
      %is_eq_sound(p, q, e) : {1n+p == 1n+_ : Nat}
      {==}

def is_eq_sub(q: Nat, a: Nat, b: Nat, qa: LE(q, a), qb: LE(q, b)) -> {Nat.is_eq(Nat.sub(a, q), Nat.sub(b, q)) == Nat.is_eq(a, b) : Bool}:
  match q a b:
    case 0n +a +b:
      %sub_zero(a) : {Nat.is_eq(_, Nat.sub(b, 0n)) == Nat.is_eq(a, b) : Bool}
      %sub_zero(b) : {Nat.is_eq(a, _) == Nat.is_eq(a, b) : Bool}
      {==}
    case 1n+p 0n _:
      match qa:
    case 1n+p 1n+x 0n:
      match qb:
    case 1n+p 1n+x 1n+y:
      is_eq_sub(p, x, y, qa, qb)

def is_eq_less(a: Nat, b: Nat, e: LE(1n+a, b)) -> {False{} == Nat.is_eq(a, b) : Bool}:
  match a b:
    case _ 0n:
      match e:
    case 0n 1n+q:
      {==}
    case 1n+p 1n+q:
      is_eq_less(p, q, e)

def is_eq_more(a: Nat, b: Nat, e: LE(1n+b, a)) -> {False{} == Nat.is_eq(a, b) : Bool}:
  match a b:
    case 0n _:
      match e:
    case 1n+p 0n:
      {==}
    case 1n+p 1n+q:
      is_eq_more(p, q, e)

def is_lt_true(a: Nat, b: Nat, e: LE(1n+a, b)) -> {True{} == Nat.is_lt(a, b) : Bool}:
  match a b:
    case _ 0n:
      match e:
    case 0n 1n+q:
      {==}
    case 1n+p 1n+q:
      is_lt_true(p, q, e)

def is_lt_false(a: Nat, b: Nat, e: LE(b, a)) -> {False{} == Nat.is_lt(a, b) : Bool}:
  match a b:
    case 0n 0n:
      {==}
    case 1n+p 0n:
      {==}
    case 0n 1n+q:
      match e:
    case 1n+p 1n+q:
      is_lt_false(p, q, e)

def is_lt_sound(a: Nat, b: Nat, e: {True{} == Nat.is_lt(a, b) : Bool}) -> LE(1n+a, b):
  match a b:
    case 0n 0n:
      clash(Empty, e)
    case 1n+p 0n:
      clash(Empty, e)
    case 0n 1n+q:
      Unit{}
    case 1n+p 1n+q:
      is_lt_sound(p, q, e)

def is_lt_other(a: Nat, b: Nat, e: {False{} == Nat.is_lt(a, b) : Bool}) -> LE(b, a):
  match a b:
    case _ 0n:
      Unit{}
    case 0n 1n+q:
      clash(Empty, Equal.sym(Bool, False{}, True{}, e))
    case 1n+p 1n+q:
      is_lt_other(p, q, e)

def is_le_sound(a: Nat, b: Nat, e: {True{} == Nat.is_le(a, b) : Bool}) -> LE(a, b):
  match a b:
    case 0n _:
      Unit{}
    case 1n+p 0n:
      clash(Empty, e)
    case 1n+p 1n+q:
      is_le_sound(p, q, e)

def is_le_true(a: Nat, b: Nat, e: LE(a, b)) -> {True{} == Nat.is_le(a, b) : Bool}:
  match a b:
    case 0n 0n:
      {==}
    case 0n 1n+q:
      {==}
    case 1n+p 0n:
      match e:
    case 1n+p 1n+q:
      is_le_true(p, q, e)

def is_le_false(a: Nat, b: Nat, e: LE(1n+b, a)) -> {False{} == Nat.is_le(a, b) : Bool}:
  match a b:
    case 0n b:
      match e:
    case 1n+p 0n:
      {==}
    case 1n+p 1n+q:
      is_le_false(p, q, e)

def is_le_lt(a: Nat, b: Nat) -> {Nat.is_le(a, b) == Nat.is_lt(a, 1n+b) : Bool}:
  match a b:
    case 0n 0n:
      {==}
    case 0n 1n+q:
      {==}
    case 1n+p 0n:
      is_lt_false(p, 0n, Unit{})
    case 1n+p 1n+q:
      is_le_lt(p, q)

# Division
# --------

# r + q * b is a, with r below b
def Euclid(a: Nat, b: Nat, qr: Nat & Nat) -> Type:
  (q, r) = qr
  {a == Nat.add(r, Nat.mul(q, b)) : Nat} & LE(1n+r, b)

# Base counts n down, with room m left before the remainder r wraps at 1 + b
def euclid.go(n: Nat, m: Nat, +d: Nat, +r: Nat, +b: Nat, +e: {b == Nat.add(m, r) : Nat})
  -> Euclid(Nat.add(n, Nat.add(r, Nat.mul(d, 1n+b))), 1n+b, Nat.divmod.go(n, m, d, r)):
  match n m:
    case 0n +m:
      ({==}, (%Equal.sym(Nat, b, Nat.add(m, r), e) : LE(r, _); %add_comm(r, m) : LE(r, _); le_add(r, m)))
    case 1n++p 0n:
      +x = Nat.mul(d, 1n+b)
      -qr = Nat.divmod.go(p, r, 1n+d, 0n)
      %e : Euclid(1n+Nat.add(p, Nat.add(_, x)), 1n+b, qr)
      %Equal.sym(Nat, 1n+Nat.add(p, Nat.add(b, x)), Nat.add(p, 1n+Nat.add(b, x)), add_succ(p, Nat.add(b, x))) : Euclid(_, 1n+b, qr)
      euclid.go(p, r, 1n+d, 0n, b, (%add_zero(r) : {b == _ : Nat}; e))
    case 1n++p 1n++q:
      +x = Nat.mul(d, 1n+b)
      -qr = Nat.divmod.go(p, q, d, 1n+r)
      %Equal.sym(Nat, 1n+Nat.add(p, Nat.add(r, x)), Nat.add(p, 1n+Nat.add(r, x)), add_succ(p, Nat.add(r, x))) : Euclid(_, 1n+b, qr)
      euclid.go(p, q, d, 1n+r, b, (%add_succ(q, r) : {b == _ : Nat}; e))

# LAW: Nat.divmod is Euclid's division
law euclid:
  for +a: Nat
  for +b: Nat
  Euclid(a, 1n+b, Nat.divmod(a, 1n+b))

def euclid(a, b):
  %Equal.sym(Nat, a, Nat.add(a, 0n), add_zero(a)) : Euclid(_, 1n+b, Nat.divmod(a, 1n+b))
  euclid.go(a, b, 0n, 0n, b, add_zero(b))

def lt_cancel(b: Nat, -x: Nat, -y: Nat) -> {Nat.is_lt(x, y) == Nat.is_lt(Nat.add(b, x), Nat.add(b, y)) : Bool}:
  match b:
    case 0n:
      {==}
    case 1n+p:
      lt_cancel(p, x, y)

def floor.go(q: Nat, k: Nat, +r: Nat, +b: Nat, +lt: LE(1n+r, b))
  -> {Nat.is_lt(q, k) == Nat.is_lt(Nat.add(r, Nat.mul(q, b)), Nat.mul(k, b)) : Bool}:
  match q k:
    case +q 0n:
      %is_lt_false(q, 0n, Unit{}) : {_ == Nat.is_lt(Nat.add(r, Nat.mul(q, b)), 0n) : Bool}
      is_lt_false(Nat.add(r, Nat.mul(q, b)), 0n, Unit{})
    case 0n 1n++j:
      %add_zero(r) : {True{} == Nat.is_lt(_, Nat.add(b, Nat.mul(j, b))) : Bool}
      is_lt_true(r, Nat.add(b, Nat.mul(j, b)), le_trans(1n+r, b, Nat.add(b, Nat.mul(j, b)), lt, le_add(b, Nat.mul(j, b))))
    case 1n++p 1n++j:
      %add_swap(r, b, Nat.mul(p, b)) : {Nat.is_lt(p, j) == Nat.is_lt(_, Nat.add(b, Nat.mul(j, b))) : Bool}
      %lt_cancel(b, Nat.add(r, Nat.mul(p, b)), Nat.mul(j, b)) : {Nat.is_lt(p, j) == _ : Bool}
      floor.go(p, j, r, b, lt)

def floor.use(+a: Nat, +k: Nat, +b: Nat, qr: Nat & Nat, e: Euclid(a, b, qr))
  -> {Nat.is_lt(Nat.div.go(qr), k) == Nat.is_lt(a, Nat.mul(k, b)) : Bool}:
  match qr:
    case Tuple{+q, +r}:
      (eq, lt) = e
      %Equal.sym(Nat, a, Nat.add(r, Nat.mul(q, b)), eq) : {Nat.is_lt(q, k) == Nat.is_lt(_, Nat.mul(k, b)) : Bool}
      floor.go(q, k, r, b, lt)

# LAW: a / b is below k exactly when a is below k * b
law floor:
  for +a: Nat
  for +k: Nat
  for +b: Nat
  {Nat.is_lt(Nat.div(a, 1n+b), k) == Nat.is_lt(a, Nat.mul(k, 1n+b)) : Bool}

def floor(a, k, b):
  floor.use(a, k, 1n+b, Nat.divmod(a, 1n+b), euclid(a, b))
