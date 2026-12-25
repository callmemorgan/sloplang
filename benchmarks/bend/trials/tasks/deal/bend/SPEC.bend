# What the words in LAWS.bend mean.

import Base

type Hands is Data:
  Hands{first: List<&2, Nat>, second: List<&2, Nat>}

def first(h: Hands) -> List<&2, Nat>:
  match h:
    case Hands{first, second}:
      first

def second(h: Hands) -> List<&2, Nat>:
  match h:
    case Hands{first, second}:
      second

# card(xs, i): card i of a list, counted from 0n, or None past the end
def card(xs: List<&2, Nat>, i: Nat) -> Maybe<&2, Nat>:
  List.get(&2, Nat, xs, i)
