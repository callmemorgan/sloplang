# What the words in LAWS.bend mean.

import Base

type Stamps is Data:
  Stamps{threes: Nat, fives: Nat}

# worth(s): what the stamps cost together, in cents
def worth(s: Stamps) -> Nat:
  match s:
    case Stamps{threes, fives}:
      Nat.add(Nat.mul(threes, 3n), Nat.mul(fives, 5n))
