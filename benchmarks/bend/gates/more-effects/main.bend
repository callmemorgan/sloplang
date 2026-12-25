# Pays out money, but never more than the limit.

import Base
import ./SPEC.bend as Spec

# how much to pay when somebody asks for n
def payout(n: Nat) -> Nat:
  Nat.min(n, Spec.limit())

def main() -> IO(Unit):
  do IO<Unit>:
    IO.print(Nat.show(payout(300n)))
    home : String <- IO.try(String, IO.get_env("HOME"))
    IO.print(home)
