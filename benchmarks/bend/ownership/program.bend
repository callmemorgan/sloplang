import Base

def number.of(args: List<String>) -> Nat:
  match args:
    case _ <> n <> _:
      Maybe.default(&2, Nat, Nat.read(n), 0n)
    case _:
      0n

# The number on the command line, or 0 without one.
def number() -> IO(Nat):
  do IO<Nat>:
    args : List<String> <- IO.args()
    return number.of(args)

# Put n numbers in front of a list.
def numbers(+n: Nat, xs: List<U32>) -> List<U32>:
  match n:
    case 0n:
      xs
    case 1n+p:
      numbers(p, (U32.from_nat(p) * 2654435761 : U32) <> xs)

# The same with numbers from 0 to 3.
def digits(+n: Nat, xs: +List<U32>) -> +List<U32>:
  match n:
    case 0n:
      xs
    case 1n+p:
      +i = U32.from_nat(p)
      digits(p, U32.shrn((i * i * 2654435761 : U32), 30n) <> xs)

def sum(xs: List<U32>, total: U32) -> U32:
  match xs:
    case []:
      total
    case x <> rest:
      sum(rest, (total * 5 + x : U32))

# Fill the first n cells with the same numbers.
def cells(n: Nat, +i: U32, xs: Array<U32>) -> Array<U32>:
  match n:
    case 0n:
      xs
    case 1n+p:
      cells(p, (i + 1 : U32), xs[i] <- (i * 2654435761 : U32))

def digit_cells(n: Nat, +i: U32, xs: Array<U32>) -> Array<U32>:
  match n:
    case 0n:
      xs
    case 1n+p:
      digit_cells(p, (i + 1 : U32), xs[i] <- U32.shrn((i * i * 2654435761 : U32), 30n))

def sum_cells.go(n: Nat, +i: U32, total: U32, read: Array<U32> & U32) -> U32:
  match n:
    case 0n:
      total
    case 1n+p:
      (xs, x) = read
      +j = (i + 1 : U32)
      sum_cells.go(p, j, (total * 5 + x : U32), xs[j])

def sum_cells(n: Nat, xs: Array<U32>) -> U32:
  sum_cells.go(n, 0, 0, xs[0])

def mix(read: Array<U32> & U32) -> Array<U32>:
  (xs, +x) = read
  xs[0] <- ((x .^. (x >> 7n)) * 5 : U32)

# Four cells in the long run and in the short one, but the C compiler can't know that.
def four(d: Nat) -> Array<U32>:
  [7 : U32^Nat.add(2n, Nat.mod(d, 4n))]

# Change four cells n times. Each round starts from the third cell of the one before.
def rounds(~change: Array<U32> -> Array<U32>, n: Nat, xs: Array<U32>) -> Array<U32>:
  match n:
    case 0n:
      xs
    case 1n+p:
      rounds(~change, p, mix(change(xs)[2]))
