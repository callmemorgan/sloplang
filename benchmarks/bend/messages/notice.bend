import Base

# Print a line and return its length.
def show(+line: String) -> IO(Nat):
  do IO<Nat>:
    IO.print(line)
    return String.length(line)

def main() -> IO(Unit):
  do IO<Unit>:
    size : Nat <- show("hello")
    IO.print("done")
