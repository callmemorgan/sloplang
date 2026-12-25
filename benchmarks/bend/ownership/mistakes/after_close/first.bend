import Base

# Finish the file, then add one more line.
def finish(file: File) -> IO(File & Result<&1, &1, U32 & String, Unit>):
  do IO<File & Result<&1, &1, U32 & String, Unit>>:
    File.close(file)
    File.write(file, "late\n")

def ignore(wrote: File & Result<&1, &1, U32 & String, Unit>) -> IO(Unit):
  IO.pure(Unit, Unit{})

def main() -> IO(Unit):
  do IO<Unit>:
    args : List<String> <- IO.args()
    path : String = Maybe.default(&1, String, List.last(&1, String, args), "")
    file : File <- IO.try(File, File.open(path, "x"))
    wrote : File & Result<&1, &1, U32 & String, Unit> <- finish(file)
    ignore(wrote)
