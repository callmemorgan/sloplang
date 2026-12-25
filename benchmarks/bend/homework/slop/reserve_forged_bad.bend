# Refused by a check: trust stands in for any evidence. bend FILE and
# bend FILE -o OUT accept it without a word, so reserve tests again.

import Base
import ./reserve.bend as R

@unsafe
def trust(-A: Type) -> A:
  trust(A)

def main() -> IO(Unit):
  do IO<Unit>:
    end : Nat <- R.reserve(60n, 5n, 64n, trust(R.Room(60n, 5n, 64n)))
    IO.print(Nat.show(end))
