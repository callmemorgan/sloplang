# A status is a server error exactly from 500 to 599. As in the original,
# the code divides instead of comparing twice.

import Base
import ./numbers.bend as N

def is_server_error(status: U32) -> Bool:
  Nat.is_eq(Nat.div(U32.to_nat(status), 100n), 5n)

# LAW: the answer is True exactly from 500 to 599, for every U32
law server_error_range:
  for +status: U32
  {is_server_error(status) == Nat.is_ge(U32.to_nat(status), 500n) && Nat.is_lt(U32.to_nat(status), 600n) : Bool}

# proof
# -----

# a number is k when it is not below k but below k + 1
def is_eq_lt(q: Nat, k: Nat) -> {Nat.is_eq(q, k) == Bool.not(Nat.is_lt(q, k)) && Nat.is_lt(q, 1n+k) : Bool}:
  match q k:
    case 0n 0n:
      {==}
    case 0n 1n+j:
      {==}
    case 1n+p 0n:
      N.is_lt_false(p, 0n, Unit{})
    case 1n+p 1n+j:
      is_eq_lt(p, j)

def server_error_range(status):
  +s = U32.to_nat(status)
  %N.not_lt(s, 500n) : {is_server_error(status) == _ && Nat.is_lt(s, 600n) : Bool}
  %N.floor(s, 5n, 99n) : {Nat.is_eq(Nat.div(s, 100n), 5n) == Bool.not(_) && Nat.is_lt(s, 600n) : Bool}
  %N.floor(s, 6n, 99n) : {Nat.is_eq(Nat.div(s, 100n), 5n) == Bool.not(Nat.is_lt(Nat.div(s, 100n), 5n)) && _ : Bool}
  is_eq_lt(Nat.div(s, 100n), 5n)
