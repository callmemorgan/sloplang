import Base
import ./SPEC.bend as Spec

# Deal a deck to two players in turn. The first player gets cards 0, 2, 4
# and so on. The second player gets cards 1, 3, 5 and so on.
def deal(+deck: List<&2, Nat>) -> Spec.Hands:
  Spec.Hands{Nil{}, Nil{}}
