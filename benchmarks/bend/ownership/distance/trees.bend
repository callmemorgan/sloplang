import Base
import ../program.bend as Program

type Tree is Data:
  Leaf{v: U32}
  Node{l: Tree, r: Tree}

def build(+d: Nat, +x: U32) -> Tree:
  match d:
    case 0n:
      Leaf{x}
    case 1n+p:
      Node{build(p, (x * 2 : U32)), build(p, (x * 2 + 1 : U32))}

def fold(t: Tree) -> U32:
  match t:
    case Leaf{v}:
      v
    case Node{l, r}:
      (fold(l) * 5 + fold(r) : U32)

# Build and fold a tree of 1024 leaves n times. Every value is used once.
def rounds(n: Nat, +total: U32) -> U32:
  match n:
    case 0n:
      total
    case 1n+p:
      rounds(p, fold(build(10n, total)))

# The loop above never uses what follows. A test adds one line to main that does.
def folded(+t: Tree) -> U32:
  (fold(t) + fold(t) : U32)

def fold_again(t: Tree) -> U32:
  match t:
    case Leaf{v}:
      v
    case Node{l, r}:
      (fold_again(l) * 5 + fold_again(r) : U32)

def folded_again(+t: Tree) -> U32:
  (fold_again(t) + fold_again(t) : U32)

def main() -> IO(Unit):
  do IO<Unit>:
    +n : Nat <- Program.number()
    IO.print(U32.show(rounds(n, 1)))
