# Refused: a request for one place too many. The expected type names the
# problem and shows its numbers.

import Base
import ./reserve.bend as R

def main() -> IO(Nat):
  R.reserve(60n, 5n, 64n, Unit{})
