# Remove an optional "S:" in front of a message. The rest is the same list
# of characters, so nothing is copied. The program accepts "hi" either way.

import Base
import ./words.bend as W

def strip.if(s: String, marked: Bool) -> String:
  match marked:
    case True{}:
      String.drop(s, 2n)
    case False{}:
      s

def strip(+s: String) -> String:
  strip.if(s, String.starts_with(s, "S:"))

def run(s: String) -> IO(Unit):
  IO.exit(Bool.pick(U32, String.eq(strip(s), "hi"), 0, 1))

def received(m: File & Result<&1, &1, U32 & String, String>) -> IO(String):
  (file, r) = m
  do IO<String>:
    File.close(file)
    IO.pass(String, r)

def stdin() -> IO(String):
  do IO<String>:
    file : File <- IO.try(File, File.open("/dev/stdin", "r"))
    m    : File & Result<&1, &1, U32 & String, String> <- File.read(file, 16777216)
    received(m)

def main() -> IO(Unit):
  IO.bind(String, Unit, stdin(), run)

# LAW: strip takes the mark off and leaves any other text alone
law strip_spec:
  for +s: String
  {strip(s) == Bool.pick(String, String.starts_with(s, "S:"), String.drop(s, 2n), s) : String}

# LAW: the exit status is 0 for S:hi and hi and 1 for every other text
law exit_spec:
  for +s: String
  {run(s) == IO.exit(Bool.pick(U32, String.eq(s, "S:hi") || String.eq(s, "hi"), 0, 1)) : IO(Unit)}

# proof
# -----

def strip_spec.if(-s: String, b: Bool) -> {strip.if(s, b) == Bool.pick(String, b, String.drop(s, 2n), s) : String}:
  match b:
    case True{}:
      {==}
    case False{}:
      {==}

def strip_spec(s):
  strip_spec.if(s, String.starts_with(s, "S:"))

def or_false(b: Bool) -> {b == b || False{} : Bool}:
  match b:
    case True{}:
      {==}
    case False{}:
      {==}

# behind an S: a colon decides, and then the rest has to be hi
def marked(t: String, colon: Bool, -d: Char)
  -> {String.eq(strip.if(SCon{'S', SCon{d, t}}, String.starts_with.go.if("", t, colon)), "hi")
    == String.eq.go(t, "hi", colon) || False{} : Bool}:
  match t colon:
    case SNil{} False{}:
      {==}
    case SNil{} True{}:
      {==}
    case SCon{h, r} False{}:
      {==}
    case SCon{+h, +r} True{}:
      or_false(String.eq(SCon{h, r}, "hi"))

def two(+c: Char, +d: Char, +t: String, b: Bool, eb: {b == Char.is_eq(c, 'S') : Bool})
  -> {String.eq(strip.if(SCon{c, SCon{d, t}}, String.starts_with.go.if(":", SCon{d, t}, b)), "hi")
    == String.eq.go(SCon{d, t}, ":hi", b) || String.eq(SCon{c, SCon{d, t}}, "hi") : Bool}:
  match b:
    case False{}:
      {==}
    case True{}:
      +colon = Char.is_eq(d, ':')
      %Equal.sym(Char, c, 'S', W.same_char(c, 'S', eb))
        : {String.eq(strip.if(SCon{_, SCon{d, t}}, String.starts_with.go.if("", t, colon)), "hi")
          == String.eq.go(t, "hi", colon) || String.eq(SCon{_, SCon{d, t}}, "hi") : Bool}
      marked(t, colon, d)

def one(-c: Char, b: Bool)
  -> {String.eq(strip.if(SCon{c, ""}, String.starts_with.go.if(":", "", b)), "hi")
    == String.eq.go("", ":hi", b) || String.eq(SCon{c, ""}, "hi") : Bool}:
  match b:
    case True{}:
      {==}
    case False{}:
      {==}

def accepted(s: String) -> {String.eq(strip(s), "hi") == String.eq(s, "S:hi") || String.eq(s, "hi") : Bool}:
  match s:
    case SNil{}:
      {==}
    case SCon{+c, SNil{}}:
      one(c, Char.is_eq(c, 'S'))
    case SCon{+c, SCon{+d, +t}}:
      two(c, d, t, Char.is_eq(c, 'S'), {==})

def exit_spec(s):
  %accepted(s) : {run(s) == IO.exit(Bool.pick(U32, _, 0, 1)) : IO(Unit)}
  {==}
