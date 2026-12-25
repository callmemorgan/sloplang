import Base

# Split an amount over several parcels. Round down.
def share(cents: Nat, count: Nat) -> Nat:
  Nat.div(cents, count)
