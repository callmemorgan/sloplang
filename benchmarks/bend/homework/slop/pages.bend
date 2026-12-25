# Count the 4096-byte pages of a file from its last byte.

import Base
import ./numbers.bend as N
import ./offsets.bend as O

def pages(length: Nat) -> Nat:
  match length:
    case 0n:
      0n
    case 1n+last:
      1n+Nat.div(last, 4096n)

def main() -> IO(Unit):
  IO.exit(Bool.pick(U32, Nat.is_eq(pages(0n), 0n) && Nat.is_eq(pages(4096n), 1n) && Nat.is_eq(pages(4097n), 2n), 0, 1))

# LAW: an empty file has no page
law none:
  {pages(0n) == 0n : Nat}

# LAW: any other file has one more than the page of its last byte
law some:
  for +length: Nat
  for +e: N.LE(1n, length)
  {pages(length) == 1n+O.page_of(O.last_byte(length, e)) : Nat}

# LAW: main exits with 0 and does nothing else
law main_ok:
  {main() == IO.exit(0) : IO(Unit)}

# proof
# -----

def none():
  {==}

def some(length, e):
  match length:
    case 0n:
      Empty.absurd({0n == 1n : Nat}, e)
    case 1n++last:
      %N.sub_zero(last) : {1n+Nat.div(last, 4096n) == 1n+Nat.div(_, 4096n) : Nat}
      {==}

def main_ok():
  {==}
