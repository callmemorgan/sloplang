# What the words in LAWS.bend mean.

import Base

# Run(k, days): a proof that days starts with k days that all differ from zero
def Run(k: Nat, days: List<&2, Nat>) -> Data:
  match k:
    case 0n:
      Unit
    case 1n+p:
      match days:
        case Nil{}:
          Empty
        case Con{0n, t}:
          Empty
        case Con{1n+d, t}:
          Run(p, t)

# from(days, s): the days from position s on
def from(days: List<&2, Nat>, s: Nat) -> List<&2, Nat>:
  List.drop(&2, Nat, days, s)
