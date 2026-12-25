import Base
import ./split.bend as Split

# Postage in cents. Weights are in grams.
type Zone is Data:
  Near{}
  Far{km: U32}
  Pickup{}

type Parcel is Data:
  Parcel{zone: Zone, grams: U32}

# Far carries the distance in kilometers. Picking a parcel up is free.
def fee(zone: Zone, grams: U32) -> U32:
  match zone:
    case Near{}:
      (300 + grams / 100 : U32)
    case Far{km}:
      (300 + km / 10 + grams / 100 : U32)
    case Pickup{}:
      0

# A parcel over two kilograms costs more.
def extra(heavy: Bool) -> U32:
  match heavy:
    case True{}:
      400
    case False{}:
      0

def price(parcel: Parcel) -> U32:
  match parcel:
    case Parcel{zone, +grams}:
      more = extra((grams > 2000 : U32))
      (fee(zone, grams) + more : U32)

# The price for each of several people who share a parcel.
def each(parcel: Parcel, people: Nat) -> Nat:
  Split.share(U32.to_nat(price(parcel)), people)

def letter() -> Parcel:
  Parcel{Near{}, 20}

def insured(label: String) -> Bool:
  String.starts_with(label, "INS")

# Count the spaces at the start of a label.
def indent(label: String) -> Nat:
  match label:
    case SNil{}:
      0n
    case SCon{' ', rest}:
      1n+indent(rest)
    case SCon{c, rest}:
      0n

# Count the parcels above a limit.
def one(over: Bool) -> Nat:
  match over:
    case True{}:
      1n
    case False{}:
      0n

def heavy(grams: List<&2, U32>, +limit: U32) -> Nat:
  match grams:
    case Nil{}:
      0n
    case Con{g, rest}:
      Nat.add(one((g > limit : U32)), heavy(rest, limit))
