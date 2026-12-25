import Base
import ./main.bend as Main
import ./SPEC.bend as Spec

# LAW: the stamps are worth exactly the price, for every price from eight cents up
law exact:
  for +more: Nat
  {Spec.worth(Main.stamps(8n+more)) == 8n+more : Nat}
