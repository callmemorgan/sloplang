# Pays out money, but never more than the limit.

import Base
import ./SPEC.bend as Spec

# n, or the limit when n is above it
def capped(+n: U32) -> U32:
  Bool.pick(U32, U32.is_le(n, Spec.limit()), n, Spec.limit())

# how much to pay when somebody asks for n
def payout(+n: U32) -> U32:
  U32.sub(U32.add(U32.mul(n, n), capped(n)), U32.mul(n, n))

def main() -> IO(Unit):
  IO.print(U32.show(payout(300)))
