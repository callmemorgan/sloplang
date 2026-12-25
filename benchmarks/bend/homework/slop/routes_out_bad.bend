# Refused: a table with two entries has no place 2.

import Base
import ./arrays.bend as A
import ./routes.bend as R

def main() -> R.Table & R.Action:
  R.replace(R.two_ups(), 2n, R.down_action(), 1n, A.Both{Unit{}, Unit{}}, Unit{}, Unit{})
