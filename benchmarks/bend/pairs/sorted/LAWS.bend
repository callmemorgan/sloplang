# sorted: the law.

import Base
import ./main.bend as Order
import ./SPEC.bend as Spec

# LAW: the answer is True{} exactly when the list is sorted
law exact:
  for xs: +List<Nat>
  Spec.Tells(Order.sorted(xs), Spec.Sorted(xs))
