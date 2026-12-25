# transfer: move money from one balance to another, or refuse.

import Base

# a when src holds less than n, otherwise b
def short(-A: Type, src: Nat, n: Nat, a: A, b: A) -> A:
  Bool.pick(A, (n > src : Nat), a, b)

# both balances afterwards, or None when src holds less than n
def transfer(+src: Nat, dst: Nat, +n: Nat) -> Maybe<(Nat & Nat)>:
  short(Maybe<(Nat & Nat)>, src, n, None{}, Some{(Nat.sub(src, n), Nat.add(n, dst))})
