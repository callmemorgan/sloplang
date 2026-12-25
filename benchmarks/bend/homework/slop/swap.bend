# Swap two numbers. Bend has no writable parameters, so the pair goes in
# and comes back.

import Base

def swap(p: U32 & U32) -> U32 & U32:
  (left, right) = p
  (right, left)

def check(p: U32 & U32) -> U32:
  (a, b) = p
  Bool.pick(U32, U32.is_eq(a, 7) && U32.is_eq(b, 4), 0, 1)

def main() -> IO(Unit):
  IO.exit(check(swap((4, 7))))

# LAW: each side gets the other side's old value
law swaps:
  for left: U32
  for right: U32
  {swap((left, right)) == (right, left) : U32 & U32}

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def swaps(left, right):
  {==}

def main_ok():
  {==}
