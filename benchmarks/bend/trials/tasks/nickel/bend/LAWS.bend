import Base
import ./main.bend as Main
import ./SPEC.bend as Spec

# LAW: five-cent coins can pay the rounded price
law fives:
  for +price: Nat
  Spec.Fives(Main.nickel(price))

# LAW: the rounded price is at most two cents higher
law little_more:
  for +price: Nat
  Spec.LE(Main.nickel(price), 2n+price)

# LAW: the rounded price is at most two cents lower
law little_less:
  for +price: Nat
  Spec.LE(price, 2n+Main.nickel(price))
