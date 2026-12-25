# Offsets of 4096-byte pages in a file. A Nat is one machine word when it
# runs. It never wraps and stops the program past 2^48 - 1.

import Base
import ./numbers.bend as N

# the evidence -e says that the file is not empty
def last_byte(length: Nat, -e: N.LE(1n, length)) -> Nat:
  Nat.sub(length, 1n)

def page_of(offset: Nat) -> Nat:
  Nat.div(offset, 4096n)

# LAW: the last byte is right before the end, so nothing stops at 0
law last_byte_spec:
  for length: Nat
  for e: N.LE(1n, length)
  {1n+last_byte(length, e) == length : Nat}

# LAW: the page is the offset divided by 4096
law page_of_spec:
  for offset: Nat
  {page_of(offset) == Nat.div(offset, 4096n) : Nat}

# proof
# -----

def last_byte_spec(length, e):
  N.add_sub(length, 1n, e)

def page_of_spec(offset):
  {==}
