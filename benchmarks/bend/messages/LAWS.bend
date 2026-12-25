import Base
import ./postage.bend as Postage

# LAW: picking a parcel up is free.
law pickup_is_free:
  for grams: U32
  {Postage.fee(Postage.Pickup{}, grams) == 0 : U32}

# LAW: no more parcels are heavy than there are.
law heavy_fits:
  for +grams: List<&2, U32>
  for +limit: U32
  {Nat.is_le(Postage.heavy(grams, limit), List.length(&2, U32, grams)) == True{} : Bool}
