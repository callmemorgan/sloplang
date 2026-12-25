import Base
import ../program.bend as Program

# Put n numbers in front of a list.
def build(n: Nat, +x: U32, xs: +List<U32>) -> +List<U32>:
  match n:
    case 0n:
      xs
    case 1n+p:
      build(p, (x * 5 + 1 : U32), x <> xs)

def sum(xs: +List<U32>, total: U32) -> U32:
  match xs:
    case []:
      total
    case x <> rest:
      sum(rest, (total + x : U32))

# Build and add up a list of 1000 numbers n times. Every value is used once.
def rounds(n: Nat, +total: U32) -> U32:
  match n:
    case 0n:
      total
    case 1n+p:
      rounds(p, sum(build(1000n, total, []), total))

def score(+xs: +List<U32>) -> U32:
  sum(xs, U32.from_nat(List.length(&2, U32, xs)))

# The same loop, but it reads every list twice.
def scores(n: Nat, +total: U32) -> U32:
  match n:
    case 0n:
      total
    case 1n+p:
      scores(p, score(build(1000n, total, [])))

# The loops above never use what follows. A test adds one line to main that does.
def measured(+xs: +List<U32>) -> Nat:
  Nat.add(List.length(&2, U32, xs), List.length(&2, U32, xs))

def summed(+xs: +List<U32>) -> Nat:
  U32.to_nat((sum(xs, 0) + sum(xs, 1) : U32))

def doubled(+xs: +List<U32>) -> Nat:
  List.length(&2, U32, List.append(&2, U32, xs, xs))

def doubled_nats(+xs: +List<Nat>) -> Nat:
  List.length(&2, Nat, List.append(&2, Nat, xs, xs))

def never(n: Nat, xs: +List<U32>) -> Nat:
  match n:
    case 5n:
      doubled(xs)
    case _:
      0n

def second(read: Array<+List<U32>> & +List<U32>) -> Nat:
  (rows, row) = read
  List.length(&2, U32, row)

def copied.put(+x: U32, both: +List<U32> & +List<U32>) -> +List<U32> & +List<U32>:
  (xs, ys) = both
  (x <> xs, x <> ys)

# Copy a list instead of sharing it.
def copied(xs: +List<U32>) -> +List<U32> & +List<U32>:
  match xs:
    case []:
      ([], [])
    case x <> rest:
      copied.put(x, copied(rest))

def joined(both: +List<U32> & +List<U32>) -> Nat:
  (xs, ys) = both
  List.length(&2, U32, List.append(&2, U32, xs, ys))

def main() -> IO(Unit):
  do IO<Unit>:
    +n : Nat <- Program.number()
    IO.print(U32.show(rounds(n, 1)))
