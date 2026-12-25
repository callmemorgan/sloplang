# Print a text one character at a time, as Slop's echo.slop does. Two writes
# are not the same term as one write of the joined text. So the laws say that
# the program is a row of writes and that its texts join to the input.

import Base

def echo(s: String) -> IO(Unit):
  match s:
    case SNil{}:
      IO.pure(Unit, Unit{})
    case SCon{c, t}:
      do IO<Unit>:
        IO.write(SCon{c, SNil{}})
        echo(t)

def main() -> IO(Unit):
  echo("one by one\n")

# write these texts in order and do nothing else
def writes(texts: List<&2, String>) -> IO(Unit):
  match texts:
    case Nil{}:
      IO.pure(Unit, Unit{})
    case text <> rest:
      do IO<Unit>:
        IO.write(text)
        writes(rest)

# one text for each character
def letters(s: String) -> List<&2, String>:
  match s:
    case SNil{}:
      Nil{}
    case SCon{c, t}:
      SCon{c, SNil{}} <> letters(t)

# LAW: echo writes the letters in order and does nothing else
law echo_writes:
  for s: String
  {echo(s) == writes(letters(s)) : IO(Unit)}

# LAW: the letters join to the whole text
law letters_join:
  for s: String
  {String.concat(letters(s)) == s : String}

# proof
# -----

def echo_writes(s):
  match s:
    case SNil{}:
      {==}
    case SCon{+c, t}:
      %echo_writes(t) : {echo(SCon{c, t}) == IO.bind(Unit, Unit, IO.write(SCon{c, SNil{}}), u => _) : IO(Unit)}
      {==}

def letters_join(s):
  match s:
    case SNil{}:
      {==}
    case SCon{+c, t}:
      %letters_join(t) : {SCon{c, String.concat(letters(t))} == SCon{c, _} : String}
      {==}
