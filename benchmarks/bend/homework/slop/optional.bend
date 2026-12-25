# The first element of a list, if there is one.

import Base

def first(xs: +List<U32>) -> +Maybe<U32>:
  match xs:
    case Nil{}:
      None{}
    case x <> rest:
      Some{x}

# LAW: an empty list has no first element. Any other list has its element 0.
law first_spec:
  for xs: +List<U32>
  {first(xs) == List.get(&2, U32, xs, 0n) : +Maybe<U32>}

# LAW: only an empty list answers None
law first_none:
  for x: U32
  for rest: +List<U32>
  {first(x <> rest) == Some{x} : +Maybe<U32>} & {first(Nil{}) == None{} : +Maybe<U32>}

# proof
# -----

def first_spec(xs):
  match xs:
    case Nil{}:
      {==}
    case x <> rest:
      {==}

def first_none(x, rest):
  ({==}, {==})
