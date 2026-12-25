# Refused: up needs an argument below 255, and no evidence says that of 255.

import Base
import ./routes.bend as R

def main() -> Nat:
  R.call(R.up_action(), 255n, Unit{})
