# transfer: move money from one balance to another, or refuse.

import Base

# both balances afterwards, or None when src holds less than n
def transfer(+src: Nat, dst: Nat, +n: Nat) -> Maybe<(Nat & Nat)>:
  Bool.pick(Maybe<(Nat & Nat)>, (n > src : Nat), None{}, Some{(Nat.sub(src, n), Nat.add(n, dst))})
