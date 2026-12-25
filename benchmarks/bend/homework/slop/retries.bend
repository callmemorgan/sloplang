# How often a client may try again after an HTTP answer.

import Base
import ./numbers.bend as N

def retries(+code: Nat) -> Nat:
  Bool.pick(Nat, Nat.is_le(500n, code) && Nat.is_lt(code, 600n), 2n, 0n)

# main exits with 0 when a 503 gives two retries
def main() -> IO(Unit):
  IO.exit(Bool.pick(U32, Nat.is_eq(retries(503n), 2n), 0, 1))

# LAW: no answer allows more than two retries
law at_most_two:
  for +code: Nat
  N.LE(retries(code), 2n)

# LAW: 503 allows two
law two_for_503:
  {retries(503n) == 2n : Nat}

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def pick_le(b: Bool) -> N.LE(Bool.pick(Nat, b, 2n, 0n), 2n):
  match b:
    case True{}:
      Unit{}
    case False{}:
      Unit{}

def at_most_two(code):
  pick_le(Nat.is_le(500n, code) && Nat.is_lt(code, 600n))

def two_for_503():
  {==}

def main_ok():
  {==}
