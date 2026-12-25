import Base
import ../program.bend as Program

# Make a text of n small letters.
def build(n: Nat, +x: U32, text: String) -> String:
  match n:
    case 0n:
      text
    case 1n+p:
      build(p, (x * 5 + 1 : U32), SCon{Char.from_u32((97 + x % 26 : U32)), text})

def letters(text: String, total: U32) -> U32:
  match text:
    case SNil{}:
      total
    case SCon{c, rest}:
      letters(rest, (total + Bool.to_u32(Char.is_eq(c, 'a')) : U32))

# Build a text of 1000 letters and count each a in it, n times.
def rounds(n: Nat, +total: U32) -> U32:
  match n:
    case 0n:
      total
    case 1n+p:
      rounds(p, letters(build(1000n, total, ""), total))

# The loop above never uses what follows. A test adds one line to main that does.
def described(+name: String) -> String:
  name ++ " has " ++ Nat.show(String.length(name)) ++ " letters"

def described_in_steps(+name: String) -> IO(Unit):
  do IO<Unit>:
    IO.print(name)
    IO.print(Nat.show(String.length(name)))

def main() -> IO(Unit):
  do IO<Unit>:
    +n : Nat <- Program.number()
    IO.print(U32.show(rounds(n, 1)))
