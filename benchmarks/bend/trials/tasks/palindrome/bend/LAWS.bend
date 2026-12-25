import Base
import ./main.bend as Main

# LAW: a list that gets True is its own reverse
law sound:
  for +xs: List<&2, Nat>
  for e: {Main.palindrome(xs) == True{} : Bool}
  {List.reverse(&2, Nat, xs) == xs : List<&2, Nat>}

# LAW: a list that is its own reverse gets True
law complete:
  for +xs: List<&2, Nat>
  for e: {List.reverse(&2, Nat, xs) == xs : List<&2, Nat>}
  {Main.palindrome(xs) == True{} : Bool}
