import Base
import ./main.bend as Main
import ./SPEC.bend as Spec

# LAW: card i of the first hand is card 2i of the deck. Both are None past the end
law first_hand:
  for +deck: List<&2, Nat>
  for +i: Nat
  {Spec.card(Spec.first(Main.deal(deck)), i) == Spec.card(deck, Nat.double(i)) : Maybe<&2, Nat>}

# LAW: card i of the second hand is card 2i+1 of the deck. Both are None past the end
law second_hand:
  for +deck: List<&2, Nat>
  for +i: Nat
  {Spec.card(Spec.second(Main.deal(deck)), i) == Spec.card(deck, 1n+Nat.double(i)) : Maybe<&2, Nat>}
