import Base
import ../program.bend as Program

type State is Data:
  State{count: U32}

def step(s: State) -> State:
  State{count} = s
  State{(count + 1 : U32)}

# Visit every node of a full binary tree and count them.
def walk(+d: Nat, s: State) -> State:
  match d:
    case 0n:
      step(s)
    case 1n+p:
      walk(p, walk(p, step(s)))

def total(s: State) -> U32:
  State{count} = s
  count

def main() -> IO(Unit):
  do IO<Unit>:
    d : Nat <- Program.number()
    IO.print(U32.show(total(walk(d, State{0}))))
