/-!
# A small JSON reader

It knows integers but no fractions and refuses a repeated key. No theorem covers it.
-/

namespace Json

inductive J where
  | null
  | bool (b : Bool)
  | num (n : Int)
  | str (s : String)
  | arr (a : Array J)
  | obj (fields : Array (String × J))
  deriving Inhabited

def J.get? (key : String) : J → Option J
  | .obj fields => (fields.find? (·.1 == key)).map (·.2)
  | _ => none

abbrev P := StateT Nat (Except String)

def peek (d : ByteArray) : P UInt8 := do
  let i ← get
  if h : i < d.size then return d[i] else return 0

partial def skip (d : ByteArray) : P Unit := do
  let c ← peek d
  if c = 32 ∨ c = 10 ∨ c = 13 ∨ c = 9 then modify (· + 1); skip d

def expect (d : ByteArray) (text : String) : P Unit := do
  for b in text.toUTF8 do
    if (← peek d) ≠ b then throw s!"expected {text} at {← get}"
    modify (· + 1)

def hex (c : UInt8) : P Nat := do
  let c := c.toNat
  if 48 ≤ c ∧ c ≤ 57 then return c - 48
  if 97 ≤ c ∧ c ≤ 102 then return c - 87
  if 65 ≤ c ∧ c ≤ 70 then return c - 55
  throw "bad escape"

partial def stringBody (d : ByteArray) (out : ByteArray) : P String := do
  let c ← peek d
  modify (· + 1)
  if c = 34 then
    match String.fromUTF8? out with
    | some s => return s
    | none => throw "bad text"
  if c = 0 then throw "unfinished text"
  if c ≠ 92 then return ← stringBody d (out.push c)
  let e ← peek d
  modify (· + 1)
  match Char.ofNat e.toNat with
  | '"' | '\\' | '/' => stringBody d (out.push e)
  | 'n' => stringBody d (out.push 10)
  | 't' => stringBody d (out.push 9)
  | 'r' => stringBody d (out.push 13)
  | 'b' => stringBody d (out.push 8)
  | 'f' => stringBody d (out.push 12)
  | 'u' =>
    let mut n := 0
    for _ in [0:4] do
      n := n*16 + (← hex (← peek d))
      modify (· + 1)
    if 0xD800 ≤ n ∧ n < 0xE000 then throw "surrogates are not supported"
    stringBody d (out ++ (String.singleton (Char.ofNat n)).toUTF8)
  | _ => throw "bad escape"

partial def digits (d : ByteArray) (n : Nat) : P Nat := do
  let c ← peek d
  if 48 ≤ c ∧ c ≤ 57 then
    modify (· + 1)
    digits d (n*10 + (c.toNat - 48))
  else return n

partial def value (d : ByteArray) : P J := do
  skip d
  let c ← peek d
  if c = 91 then
    modify (· + 1)
    skip d
    if (← peek d) = 93 then modify (· + 1); return .arr #[]
    let mut out := #[]
    repeat
      out := out.push (← value d)
      skip d
      if (← peek d) = 44 then modify (· + 1) else
        expect d "]"
        break
    return .arr out
  if c = 123 then
    modify (· + 1)
    skip d
    if (← peek d) = 125 then modify (· + 1); return .obj #[]
    let mut out := #[]
    repeat
      skip d
      expect d "\""
      let key ← stringBody d .empty
      skip d
      expect d ":"
      let v ← value d
      if out.any fun p => p.1 == key then throw s!"repeated key {key}"
      out := out.push (key, v)
      skip d
      if (← peek d) = 44 then modify (· + 1) else
        expect d "}"
        break
    return .obj out
  if c = 34 then
    modify (· + 1)
    return .str (← stringBody d .empty)
  if c = 116 then expect d "true"; return .bool true
  if c = 102 then expect d "false"; return .bool false
  if c = 110 then expect d "null"; return .null
  let negative := c = 45
  if negative then modify (· + 1)
  let first ← get
  let n ← digits d 0
  if (← get) = first then throw s!"expected a value at {first}"
  let next ← peek d
  if next = 46 ∨ next = 101 ∨ next = 69 then throw "expected an integer"
  return .num (if negative then -(n : Int) else n)

def parse (d : ByteArray) : Except String J := do
  let (v, i) ← (value d).run 0
  let ((), i) ← (skip d).run i
  if i ≠ d.size then throw s!"extra text at {i}"
  return v

end Json
