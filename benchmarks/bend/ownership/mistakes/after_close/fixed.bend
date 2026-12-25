import Base

def finish.close(wrote: File & Result<&1, &1, U32 & String, Unit>) -> IO(Unit):
  (file, result) = wrote
  do IO<Unit>:
    File.close(file)
    IO.pass(Unit, result)

# Add one more line, then finish the file.
def finish(file: File) -> IO(Unit):
  do IO<Unit>:
    wrote : File & Result<&1, &1, U32 & String, Unit> <- File.write(file, "late\n")
    finish.close(wrote)

def main() -> IO(Unit):
  do IO<Unit>:
    args : List<String> <- IO.args()
    path : String = Maybe.default(&1, String, List.last(&1, String, args), "")
    file : File <- IO.try(File, File.open(path, "x"))
    finish(file)
