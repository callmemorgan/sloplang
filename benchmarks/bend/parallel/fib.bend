# Two calls and one addition, so almost all of the work is splitting.
#
#   bend fib.bend -o fib && ./fib N
import Base

def fib(n: Nat) -> U32:
  match n:
    case 0n:
      0
    case 1n:
      1
    case 2n+p:
      +q = p
      a b = fib(1n+q) fib(q)
      U32.add(a, b)

def number(words: List<String>) -> U32:
  match words:
    case Con{name, Con{w, rest}}:
      Maybe.default(&2, U32, U32.read(w), 0)
    case _:
      0

def main() -> IO(Unit):
  do IO<Unit>:
    words : List<String> <- IO.args()
    IO.print(U32.show(fib(U32.to_nat(number(words)))))
