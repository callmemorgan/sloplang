# Refused: an array of two bytes has no room for a run of three.

import Base
import ./arrays.bend as A
import ./lower_bound.bend as L

def main() -> Nat:
  L.found(ANode{ALeaf{97}, ALeaf{98}}, 3n, 98n, 1n, A.Both{Unit{}, Unit{}}, Unit{}, Unit{}, L.Rises{Unit{}, L.Rises{Unit{}, Unit{}}})
