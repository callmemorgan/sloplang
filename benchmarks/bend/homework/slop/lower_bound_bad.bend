# Refused: "ba" is not sorted, so there is no evidence for the search.

import Base
import ./arrays.bend as A
import ./lower_bound.bend as L

def main() -> Nat:
  L.found(ANode{ALeaf{98}, ALeaf{97}}, 2n, 98n, 1n, A.Both{Unit{}, Unit{}}, Unit{}, Unit{}, L.Rises{Unit{}, Unit{}})
