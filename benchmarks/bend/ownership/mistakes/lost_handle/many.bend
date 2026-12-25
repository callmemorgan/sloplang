import Base

def save.done(wrote: File & Result<&1, &1, U32 & String, Unit>) -> IO(Unit):
  (file, result) = wrote
  IO.pass(Unit, result)

# Write a note to a new file.
def save(path: String, note: String) -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open(path, "x"))
    wrote : File & Result<&1, &1, U32 & String, Unit> <- File.write(file, note)
    save.done(wrote)

# Save n notes in a folder.
def many(+n: Nat, +folder: String) -> IO(Unit):
  match n:
    case 0n:
      IO.pure(Unit, Unit{})
    case 1n+p:
      do IO<Unit>:
        save(folder ++ Nat.show(p), "hello\n")
        many(p, folder)

def main() -> IO(Unit):
  do IO<Unit>:
    args : List<String> <- IO.args()
    many(200n, Maybe.default(&1, String, List.last(&1, String, args), ""))
