# What the laws are about. A person owns this file and LAWS.bend.

import Base

# an amount that somebody may ask for: at most 100000
type Amount is Data:
  Amount{n: Nat, ok: {Nat.is_le(n, 100000n) == True{} : Bool}}
