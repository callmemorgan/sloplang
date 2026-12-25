# clamp: the laws.

import Base
import ./main.bend as Clamp

# LAW: a value below the lower limit becomes that limit
law below:
  for x: Nat
  for lo: Nat
  for hi: Nat
  for ok: {True{} == (lo <= hi : Nat) : Bool}
  for b: {True{} == (x < lo : Nat) : Bool}
  {Clamp.clamp(x, lo, hi) == lo : Nat}

# LAW: a value above the upper limit becomes that limit
law above:
  for +x: Nat
  for +lo: Nat
  for +hi: Nat
  for ok: {True{} == (lo <= hi : Nat) : Bool}
  for +a: {True{} == (x > hi : Nat) : Bool}
  {Clamp.clamp(x, lo, hi) == hi : Nat}

# LAW: any other value stays the same
law inside:
  for x: Nat
  for lo: Nat
  for hi: Nat
  for b: {False{} == (x < lo : Nat) : Bool}
  for a: {False{} == (x > hi : Nat) : Bool}
  {Clamp.clamp(x, lo, hi) == x : Nat}
