import Kernel.Json
import Kernel.Check

/-!
# The program around the check

It reads files of questions and prints a verdict for each one. A file is a JSON
object. Its field `questions` lists objects with three fields:

* `checker` names the rules, such as `scalar`.
* `nodes` holds the question. A node is a list with an operator and its
  arguments, such as `["<",0,1]`.
* `witness` or `refutation` holds the evidence, spelled as in a saved proof.

No theorem covers this file or `Kernel/Json.lean`. A mistake here could hand the
check another question than the one in the file, so read both.
-/

open Json Slop

/-- `none` means that a part of the file has the wrong shape. -/
abbrev R := Option

/-! ## Values -/

def J.nat? : J → R Nat
  | .num n => if 0 ≤ n then some n.toNat else none
  | _ => none
def J.int? : J → R Int
  | .num n => some n
  | _ => none
def J.bool? : J → R Bool
  | .bool b => some b
  | _ => none
def J.str? : J → R String
  | .str s => some s
  | _ => none
def J.list? : J → R (List J)
  | .arr a => some a.toList
  | _ => none
def J.listOf (f : J → R α) (j : J) : R (List α) := do (← J.list? j).mapM f

/-! ## Nodes -/

def binOf : String → R Bin
  | "=" => some .eq | "!=" => some .ne | "<=" => some .le | "<" => some .lt | ">=" => some .ge | ">" => some .gt
  | "+" => some .add | "-" => some .sub | "*" => some .mul | "div" => some .div | "mod" => some .mod
  | "quot" => some .quot | _ => none

def nodeOf (j : J) : R Node := do
  match ← J.list? j with
  | [] => none
  | op :: args =>
    let op ← J.str? op
    match op, args with
    | "int", [.num n] => return .int n
    | "bool", [.bool b] => return .bool b
    | "Int", [.str x] => return .ivar (.src x)
    | "Bool", [.str x] => return .bvar (.src x)
    | "read", [.str a, i] => return .read a (← J.nat? i)
    | "array", [.str a] => return .array a
    | "bound", [k] => return .bound (← J.nat? k)
    | "and", ps => return .and (← ps.mapM J.nat?)
    | "or", ps => return .or (← ps.mapM J.nat?)
    | op, args =>
      match op, ← args.mapM J.nat? with
      | "not", [p] => return .not p
      | "=>", [p, q] => return .imp p q
      | "if", [p, x, y] => return .ite p x y
      | "neg", [x] => return .neg x
      | "fill", [x] => return .fill x
      | "store", [s, i, x] => return .store s i x
      | "array_if", [p, s, t] => return .arrayIf p s t
      | "lambda", [x] => return .lam x
      | "select", [s, i] => return .select s i
      | "prefix", [s, b, e] => return .prefix s b e
      | "forall", [p] => return .all p
      | op, [x, y] => return .bin (← binOf op) x y
      | _, _ => none

/-! ## Evidence -/

def stepOf (j : J) : R (Nat × Nat × Nat) := do
  match ← J.listOf J.nat? j with
  | [a, b, c] => return (a, b, c)
  | _ => none

/-- Arithmetic steps for one case. -/
partial def rowsOf (j : J) : R Rows := do
  match ← J.list? j with
  | [.str "cut", x, k, l, r] => return .cut (← J.nat? x) (← J.int? k) (← rowsOf l) (← rowsOf r)
  | [.str "ordered", r] => return .ordered (← rowsOf r)
  | steps => return .combine (← steps.mapM stepOf)

/-- A tree of cases. A number at the start is the atom of a split. -/
partial def treeOf (j : J) : R Tree := do
  match ← J.list? j with
  | [.num n, l, r] => return .split (← J.nat? (.num n)) (← treeOf l) (← treeOf r)
  | _ => return .rows (← rowsOf j)

/-- One resolution step. A literal is written as a signed number, so 0 is not one. -/
def pivotOf (j : J) : R (Nat × Nat × Lit) := do
  match ← J.list? j with
  | [a, b, .num p] => if p = 0 then none else return (← J.nat? a, ← J.nat? b, Lit.ofInt p)
  | _ => none

def proofOf (j : J) : R Proof := do
  match ← J.list? j with
  | .str "resolve" :: steps => return .resolve (← steps.mapM pivotOf)
  | _ => return .tree (← treeOf j)

/-- An instance of a range: at a new index, at an existing term or at a literal. -/
def instOf (j : J) : R Inst := do
  match ← J.list? j with
  | [q] => return .fresh (← J.nat? q)
  | [q, t] => return .term (← J.nat? q) (← J.nat? t)
  | [q, .str "int", .num n] => return .lit (← J.nat? q) n
  | _ => none

def pairOf (j : J) : R (Nat × Nat) := do
  match ← J.listOf J.nat? j with
  | [a, b] => return (a, b)
  | _ => none

def conflictOf (j : J) : R (List Lit × Rows) := do
  match ← J.list? j with
  | [ls, rows] => return (← (← J.listOf J.int? ls).mapM fun n => if n = 0 then none else some (Lit.ofInt n), ← rowsOf rows)
  | _ => none

def constOf : J → R Const
  | .num n => some (.int n)
  | .bool b => some (.bool b)
  | _ => none

/-- An input that a witness fixes. An array is its default and the cells where its value changes. -/
def valueOf : J → R Value
  | .num n => some (.int n)
  | .bool b => some (.bool b)
  | .arr #[.num d, .arr cells] => do
    let cells ← cells.toList.mapM fun c => match c with
      | .arr #[.num i, .num v] => some (i, v)
      | _ => none
    return .arr d cells
  | _ => none

/-- An optional field. The outer `none` means that it has the wrong shape. -/
def field (j : J) (key : String) (f : J → R α) : R (Option α) :=
  match j.get? key with
  | none => some none
  | some v => (f v).map some

/-- Evidence for a question with ranges. An unknown field is an error. -/
def rangeOf (j : J) (witness : Bool) : R RangeProof := do
  let .obj fields := j | none
  let allowed := ["instances", "steps", "clauses", "conflicts"] ++ (if witness then ["values"] else ["pairs", "count_span"])
  if fields.any fun p => !allowed.contains p.1 then none
  let clauses ← field j "clauses" (J.listOf J.nat?)
  let conflicts ← field j "conflicts" (J.listOf conflictOf)
  let span ← field j "count_span" J.nat?
  if conflicts.isSome && clauses.isNone then none
  if span = some 0 then none
  return { instances := ← J.listOf instOf (← j.get? "instances"), steps := ← proofOf (← j.get? "steps"),
           pairs := ← field j "pairs" (J.listOf pairOf), span, clauses, conflicts := conflicts.getD [] }

/-! ## Questions -/

def checkerOf : String → R Checker
  | "scalar" => some .scalar | "slices" => some .slices | "ranges" => some .ranges
  | "model" => some .model | "operand" => some .operand | "linked" => some .linked
  | _ => none

/-- Hand one question to the check that the theorems are about. `none` means that
its nodes or its evidence do not have the right shape. -/
def decideQuestion (q : J) : R Bool := do
  let checker ← checkerOf (← J.str? (← q.get? "checker"))
  let nodes := (← J.listOf nodeOf (← q.get? "nodes")).toArray
  match q.get? "witness", q.get? "refutation" with
  | some w, none =>
    if checker = .ranges then
      return checkWitness checker nodes (.range (← J.listOf valueOf (← w.get? "values")) (← rangeOf w true))
    return checkWitness checker nodes (.plain (← J.listOf constOf w))
  | none, some r =>
    if checker = .ranges then return checkRefutation checker nodes (.range (← rangeOf r false))
    return checkRefutation checker nodes (.plain (← proofOf r))
  | _, _ => none

/-- Print one line for each question. End with 0 only if there is one and all are accepted. -/
def main (files : List String) : IO UInt32 := do
  let mut accepted := 0
  let mut rejected := 0
  for file in files do
    match Json.parse (← IO.FS.readBinFile file) with
    | .error e => IO.eprintln s!"{file}: {e}"; return 2
    | .ok doc =>
      let some (.arr questions) := doc.get? "questions" | IO.eprintln s!"{file}: no questions"; return 2
      let mut n := 0
      for q in questions do
        n := n + 1
        let ok := (decideQuestion q).getD false
        if ok then accepted := accepted + 1 else rejected := rejected + 1
        IO.println s!"{file} {n} {if ok then "accept" else "reject"}"
  IO.println s!"{accepted} accepted, {rejected} rejected"
  return if rejected = 0 ∧ 0 < accepted then 0 else 1
