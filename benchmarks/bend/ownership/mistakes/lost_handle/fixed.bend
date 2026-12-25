import Base

def save.done(wrote: File & Result<&1, &1, U32 & String, Unit>) -> IO(Unit):
  (file, result) = wrote
  do IO<Unit>:
    File.close(file)
    IO.pass(Unit, result)

# Write a note to a new file.
def save(path: String, note: String) -> IO(Unit):
  do IO<Unit>:
    file : File <- IO.try(File, File.open(path, "x"))
    wrote : File & Result<&1, &1, U32 & String, Unit> <- File.write(file, note)
    save.done(wrote)

def main() -> IO(Unit):
  do IO<Unit>:
    args : List<String> <- IO.args()
    save(Maybe.default(&1, String, List.last(&1, String, args), ""), "hello\n")
