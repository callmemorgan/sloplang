import Kernel.Language
import Kernel.Logic
import Std.Data.HashMap

/-!
# Ranges, computed arrays and byte counts

This follows `lab/range_kernel.py` and `lab/count_kernel.py`. It copies a
question into a list of ground nodes. Those have no quantifiers, binders or
computed arrays. The log `defs` says what each new symbol stands for.
-/

namespace Slop
open Std (HashMap)

/-! ## Sorts -/

inductive Srt where
  | int | bool | arr
  deriving DecidableEq, Repr, Inhabited

def Bin.arith : Bin → Bool
  | .add | .sub | .mul | .div | .mod | .quot => true
  | _ => false

/-- The sort of a node, or nothing if its children have the wrong sorts. -/
def Node.sort (s : Nat → Option Srt) : Node → Option Srt
  | .int _ | .ivar _ | .bound _ => some .int
  | .bool _ | .bvar _ => some .bool
  | .array _ => some .arr
  | .and ps | .or ps => if ps.all fun p => s p = some .bool then some .bool else none
  | .not p | .all p => if s p = some .bool then some .bool else none
  | .imp p q => if s p = some .bool ∧ s q = some .bool then some .bool else none
  | .ite p x y => if s p = some .bool ∧ s x = s y ∧ s x ≠ some .arr then s x else none
  | .bin op x y =>
    if op = .eq ∨ op = .ne then (if s x = s y ∧ (s x = some .int ∨ s x = some .bool) then some .bool else none)
    else if s x = some .int ∧ s y = some .int then some (if op.arith then .int else .bool) else none
  | .neg x => if s x = some .int then some .int else none
  | .read _ i => if s i = some .int then some .int else none
  | .fill x | .lam x => if s x = some .int then some .arr else none
  | .store a i x => if s a = some .arr ∧ s i = some .int ∧ s x = some .int then some .arr else none
  | .arrayIf p a b => if s p = some .bool ∧ s a = some .arr ∧ s b = some .arr then some .arr else none
  | .select a i => if s a = some .arr ∧ s i = some .int then some .int else none
  | .prefix a b e => if s a = some .arr ∧ s b = some .int ∧ s e = some .int then some .int else none

def sortsOf : List Node → Array Srt → Option (Array Srt)
  | [], sorts => some sorts
  | n :: ns, sorts =>
    match n.sort fun i => sorts[i]? with
    | some t => sortsOf ns (sorts.push t)
    | none => none

/-! ## State -/

/-- What a ground node stands for. Scopes list the ground nodes of the enclosing indices. -/
inductive GDef where
  | plain
  | claim (body : Nat) (scope : List Nat)
  | index (body : Nat) (scope : List Nat)
  | tally (array byte stop : Nat) (scope : List Nat)
  deriving Inhabited

/-- Fixed inputs of a witness. An array holds its default and then the value from each index on. -/
structure Fixed where
  ints : List (String × Int) := []
  bools : List (String × Bool) := []
  arrays : List (String × Int × List (Int × Int)) := []

def increasingCells : List (Int × Int) → Bool
  | a :: b :: l => a.1 < b.1 && increasingCells (b :: l)
  | _ => true

structure Env where
  src : Array Node
  sorts : Array Srt
  fixed : Option Fixed
  span : Nat

structure GSt where
  nodes : Array Node := #[]
  defs : Array GDef := #[]
  ints : Array Bool := #[]
  ids : HashMap Node Nat := {}
  visits : HashMap (Nat × List Nat) Nat := {}
  selects : HashMap (Nat × List Nat × Nat) Nat := {}
  prefixes : HashMap (Nat × List Nat × Nat × Nat) Nat := {}
  claims : HashMap Nat (Nat × List Nat) := {}
  counts : HashMap (Nat × List Nat × Nat) (List (Nat × Nat)) := {}
  rules : Array Nat := #[]
  deriving Inhabited

abbrev G := K GSt

def Name.fromSource : Name → Bool
  | .src _ => true
  | _ => false

/-- A ground node may only use earlier nodes and names of the source. -/
def Node.groundBelow (n : Nat) : Node → Bool
  | .int _ | .bool _ => true
  | .ivar x | .bvar x => x.fromSource
  | .and ps | .or ps => ps.all (· < n)
  | .not p | .neg p | .read _ p => p < n
  | .imp p q | .bin _ p q => p < n && q < n
  | .ite p x y => p < n && x < n && y < n
  | _ => false

def Node.isInt (ints : Array Bool) : Node → Bool
  | .int _ | .ivar _ | .neg _ | .read .. => true
  | .bin op _ _ => op.arith
  | .ite _ x y => ints.getD x false && ints.getD y false
  | _ => false

/-- Add a node or return the number of an equal one. -/
def put (n : Node) : G Nat := fun s =>
  match s.ids[n]? with
  | some i => .ok (i, s)
  | none =>
    let k := s.nodes.size
    if k < maxNodes ∧ n.groundBelow k = true then
      .ok (k, { s with nodes := s.nodes.push n, defs := s.defs.push .plain, ints := s.ints.push (n.isInt s.ints),
                       ids := s.ids.insert n k })
    else .error "node limit, or a ground node uses a later node"

/-- Add a symbol with a meaning. Its name is its own position. -/
def fresh (mk : Nat → Node) (d : GDef) (used : List Nat) (isInt : Bool) : G Nat := fun s =>
  let k := s.nodes.size
  if k < maxNodes ∧ used.all (· < k) = true then
    .ok (k, { s with nodes := s.nodes.push (mk k), defs := s.defs.push d, ints := s.ints.push isInt })
  else .error "node limit, or a symbol uses a later node"

def rule (i : Nat) : G Unit := modify fun s => { s with rules := s.rules.push i }

/-! ## Values that a witness fixes -/

inductive Const where
  | int (n : Int)
  | bool (b : Bool)
  deriving DecidableEq, Repr, Inhabited

def Bin.apply : Bin → Const → Const → Option Const
  | .eq, x, y => some (.bool (x = y))
  | .ne, x, y => some (.bool (x ≠ y))
  | .le, .int x, .int y => some (.bool (x ≤ y))
  | .lt, .int x, .int y => some (.bool (x < y))
  | .ge, .int x, .int y => some (.bool (x ≥ y))
  | .gt, .int x, .int y => some (.bool (x > y))
  | .add, .int x, .int y => some (.int (x + y))
  | .sub, .int x, .int y => some (.int (x - y))
  | .mul, .int x, .int y => some (.int (x * y))
  | .div, .int x, .int y => if 0 < y then some (.int (x / y)) else none
  | .mod, .int x, .int y => if 0 < y then some (.int (x % y)) else none
  | .quot, .int x, .int y => if y = 0 then none else some (.int (x.tdiv y))
  | _, _, _ => none

/-- The value of a node without unknowns. `none` stands for an undefined division,
an unknown or a wrong sort. -/
def Node.known (v : Nat → Option Const) : Node → Option Const
  | .int n => some (.int n)
  | .bool b => some (.bool b)
  | .and ps =>
    if ps.any fun p => v p = some (.bool false) then some (.bool false)
    else if ps.all fun p => v p = some (.bool true) then some (.bool true) else none
  | .or ps =>
    if ps.any fun p => v p = some (.bool true) then some (.bool true)
    else if ps.all fun p => v p = some (.bool false) then some (.bool false) else none
  | .not p => match v p with | some (.bool b) => some (.bool !b) | _ => none
  | .imp p q =>
    if v p = some (.bool false) ∨ v q = some (.bool true) then some (.bool true)
    else if v p = some (.bool true) ∧ v q = some (.bool false) then some (.bool false) else none
  | .ite p x y => match v p with | some (.bool b) => if b then v x else v y | _ => none
  | .neg x => match v x with | some (.int n) => some (.int (-n)) | _ => none
  | .bin op x y => match v x, v y with | some a, some b => op.apply a b | _, _ => none
  | _ => none

def Const.fits : Const → Bool
  | .int n => small n
  | .bool _ => true

def knownAll : List Node → Array (Option Const) → Array (Option Const)
  | [], vals => vals
  | n :: ns, vals => knownAll ns (vals.push (n.known fun i => (vals[i]?).join))

/-! ## The copy -/

def nought : Node := .int 0

/-- Read a free array. Fixed cells become a chain of conditionals. -/
def readCell (E : Env) (a : String) (index : Nat) : G Nat := do
  match E.fixed with
  | none => put (.read a index)
  | some f =>
    let (default, cells) ← orElse (f.arrays.lookup a) "missing array"
    foldK cells (← put (.int default)) fun result (i, v) => do
      let test ← put (.bin .ge index (← put (.int i)))
      put (.ite test (← put (.int v)) result)

/-- The functions that call each other. -/
structure Rec where
  visit : Nat → List Nat → G Nat
  select : Nat → Nat → List Nat → G Nat
  count : Nat → Nat → Nat → List Nat → G Nat

def maxBinders : Nat := 16

def visitList (r : Rec) (scope : List Nat) : List Nat → G (List Nat)
  | [] => return []
  | i :: is => do
    let g ← r.visit i scope
    return g :: (← visitList r scope is)

def needSort (E : Env) (i : Nat) (t : Srt) : G Unit := need (E.sorts[i]? = some t) "wrong sort"

def copy (E : Env) (r : Rec) (i : Nat) (scope : List Nat) : G Nat := do
  match ← orElse E.src[i]? "a child must come first" with
  | .int n => put (.int n)
  | .bool b => put (.bool b)
  | .ivar x => do
    need x.fromSource "expected a source name"
    match E.fixed, x with
    | some f, .src x => put (.int (← orElse (f.ints.lookup x) "missing value"))
    | _, x => put (.ivar x)
  | .bvar x => do
    need x.fromSource "expected a source name"
    match E.fixed, x with
    | some f, .src x => put (.bool (← orElse (f.bools.lookup x) "missing value"))
    | _, x => put (.bvar x)
  | .and ps => do put (.and (← visitList r scope ps))
  | .or ps => do put (.or (← visitList r scope ps))
  | .not p => do put (.not (← r.visit p scope))
  | .neg x => do put (.neg (← r.visit x scope))
  | .imp p q => do
    let p ← r.visit p scope
    put (.imp p (← r.visit q scope))
  | .bin op x y => do
    let x ← r.visit x scope
    put (.bin op x (← r.visit y scope))
  | .ite p x y => do
    let p ← r.visit p scope
    let x ← r.visit x scope
    put (.ite p x (← r.visit y scope))
  | .read a i => do
    needSort E i .int
    readCell E a (← r.visit i scope)
  | .select s i => do
    needSort E i .int
    r.select s (← r.visit i scope) scope
  | .prefix s b e => do
    needSort E b .int
    needSort E e .int
    let b ← r.visit b scope
    r.count s b (← r.visit e scope) scope
  | .bound k => orElse scope[k]? "unbound index"
  | .all p => do
    need (scope.length < maxBinders) "too many binders"
    let q ← fresh (fun k => .bvar (.claim k)) (.claim p scope) scope false
    modify fun s => { s with claims := s.claims.insert q (p, scope) }
    return q
  | _ => throw "an array is not a scalar"

def cell (E : Env) (r : Rec) (array index : Nat) (scope : List Nat) : G Nat := do
  match ← orElse E.src[array]? "a child must come first" with
  | .array a => readCell E a index
  | .fill x => do
    needSort E x .int
    r.visit x scope
  | .lam x => do
    needSort E x .int
    need (scope.length < maxBinders) "too many binders"
    r.visit x (index :: scope)
  | .store s i x => do
    needSort E i .int
    needSort E x .int
    let test ← put (.bin .eq index (← r.visit i scope))
    let x ← r.visit x scope
    put (.ite test x (← r.select s index scope))
  | .arrayIf p s t => do
    let test ← r.visit p scope
    let yes ← r.select s index scope
    put (.ite test yes (← r.select t index scope))
  | _ => throw "expected an array"

/-! ## Counts -/

def spanIndex (start i : Nat) : G Nat :=
  if i = 0 then pure start else do put (.bin .add start (← put (.int i)))

/-- `total` counts the matches in the first `i` cells from `start`. Relate them to `amount`. -/
def spanRules (r : Rec) (array byte start length amount : Nat) (scope : List Nat) : Nat → Nat → Nat → G Unit
  | 0, _, _ => pure ()
  | left+1, i, total => do
    let index ← spanIndex start i
    let hit ← put (.bin .eq (← r.select array index scope) byte)
    let total ← put (.bin .add total (← put (.ite hit (← put (.int 1)) (← put nought))))
    let test ← put (.bin .eq length (← put (.int (i+1 : Nat))))
    rule (← put (.imp test (← put (.bin .eq amount total))))
    spanRules r array byte start length amount scope left (i+1) total

/-- Relate two unknown counts for the same bytes. -/
def relate (E : Env) (r : Rec) (array byte stop value : Nat) (scope : List Nat) (earlier : Nat × Nat) : G Unit := do
  let (at', prior) := earlier
  let nil ← put nought
  let delta ← put (.bin .sub stop at')
  let change ← put (.bin .sub value prior)
  let test ← put (.bin .ge delta nil)
  let low ← put (.bin .ge change nil)
  let up ← put (.imp test (← put (.and [low, ← put (.bin .le change delta)])))
  let test ← put (.bin .lt delta nil)
  let low ← put (.bin .ge change delta)
  let down ← put (.imp test (← put (.and [low, ← put (.bin .le change nil)])))
  rule up
  rule down
  let back ← put (.neg delta)
  let less ← put (.neg change)
  spanRules r array byte at' delta change scope E.span 0 nil
  spanRules r array byte stop back less scope E.span 0 nil

/-- A count that nothing is known about, apart from its relation to earlier ones. -/
def newCount (E : Env) (r : Rec) (array byte stop nil : Nat) (scope : List Nat) : G Nat := do
  let value ← fresh (fun k => .ivar (.count k)) (.tally array byte stop scope) (byte :: stop :: scope) true
  let earlier := ((← get).counts[(array, scope, byte)]?).getD [(nil, nil)]
  modify fun s => { s with counts := s.counts.insert (array, scope, byte) (earlier ++ [(stop, value)]) }
  onlyIf (E.span ≠ 0) do
    let _ ← put (.int 1)
    each earlier (relate E r array byte stop value scope)
  return value

def unknownCount (E : Env) (r : Rec) (array byte stop : Nat) (scope : List Nat) : G Nat := do
  let nil ← put nought
  if stop = nil then return nil else newCount E r array byte stop nil scope

/-- How to shorten an end position. -/
inductive Shorter where
  | choice (p x y : Nat)
  /-- The same position as node `x`. -/
  | same (x : Nat)
  /-- The same position as `x + y`. -/
  | sum (x y : Nat)
  /-- `a + (if p then y else z)`. -/
  | inner (a p y z : Nat)
  /-- `(a + y) + one`. -/
  | carry (a y one : Nat)
  /-- `a + one`. -/
  | next (a one : Nat)
  | stuck

def shorten (nodes : Array Node) (stop : Nat) : Shorter :=
  match nodes[stop]? with
  | some (.ite p x y) => .choice p x y
  | some (.bin .add a b) =>
    match nodes[b]? with
    | some (.bin .sub y x) =>
      if a = x then .same y else
      match nodes[a]? with
      | some (.bin .add u v) => if v = x then .sum u y else .stuck
      | _ => .stuck
    | some (.ite p y z) => .inner a p y z
    | some (.bin .add y one) => if nodes[one]? = some (.int 1) then .carry a y one else .stuck
    | some (.int n) => if n = 0 then .same a else if n = 1 then .next a b else .stuck
    | _ => .stuck
  | _ => .stuck

/-- The parts that must be integers before a rule can use them. -/
def Shorter.parts : Shorter → List Nat
  | .choice _ x y => [x, y]
  | .same x | .next x _ => [x]
  | _ => []

def shortened (s : GSt) (stop : Nat) : Shorter :=
  let short := shorten s.nodes stop
  if short.parts.all fun i => s.ints.getD i false then short else .stuck

/-- Shorten the end position of a count. -/
def reducedCount (E : Env) (r : Rec) (array byte stop : Nat) (scope : List Nat) : G Nat := do
  match shortened (← get) stop with
  | .choice p x y => do
    let yes ← r.count array byte x scope
    put (.ite p yes (← r.count array byte y scope))
  | .same x => r.count array byte x scope
  | .sum x y => do r.count array byte (← put (.bin .add x y)) scope
  | .inner a p y z => do
    let yes ← r.count array byte (← put (.bin .add a y)) scope
    put (.ite p yes (← r.count array byte (← put (.bin .add a z)) scope))
  | .carry a y one => do r.count array byte (← put (.bin .add (← put (.bin .add a y)) one)) scope
  | .next a one => do
    let item ← r.select array a scope
    let before ← r.count array byte a scope
    put (.bin .add before (← put (.ite (← put (.bin .eq item byte)) one (← put nought))))
  | .stuck => unknownCount E r array byte stop scope

/-- `amount` if a cell with this value counts, otherwise zero. -/
def matching (byte value amount : Nat) : G Nat := do
  let test ← put (.bin .eq value byte)
  put (.ite test amount (← put nought))

/-- Add up the cells `from'` to `from' + n - 1`. -/
def sumCells (r : Rec) (array byte : Nat) (scope : List Nat) (from' : Int) : Nat → Nat → Nat → G Nat
  | 0, _, total => return total
  | n+1, i, total => do
    let item ← r.select array (← put (.int (from' + i))) scope
    let total ← put (.bin .add total (← matching byte item (← put (.int 1))))
    sumCells r array byte scope from' n (i+1) total

def maxComputed : Nat := 128

/-- Count with fixed inputs. A run of equal cells has a signed length. -/
def exactCount (E : Env) (f : Fixed) (r : Rec) (array byte stop : Nat) (scope : List Nat) : G Nat := do
  let nil ← put nought
  match ← orElse E.src[array]? "a child must come first" with
  | .array a => do
    let (default, cells) ← orElse (f.arrays.lookup a) "missing array"
    let last ← put (.int default)
    let total ← matching byte last stop
    let (total, _) ← foldK cells (total, last) fun (total, last) (i, v) => do
      let start ← put (.int i)
      let test ← put (.bin .gt stop start)
      let length ← put (.ite test (← put (.bin .sub stop start)) nil)
      let length ← put (.bin .sub length (← put (.int (max (-i) 0))))
      let value ← put (.int v)
      let total ← put (.bin .sub total (← matching byte last length))
      let total ← put (.bin .add total (← matching byte value length))
      return (total, value)
    return total
  | .fill x => do
    needSort E x .int
    matching byte (← r.visit x scope) stop
  | .store s i x => do
    needSort E i .int
    needSort E x .int
    let index ← r.visit i scope
    let one ← put (.int 1)
    let above ← put (.ite (← put (.bin .gt stop index)) one nil)
    let below ← put (.ite (← put (.bin .gt nil index)) one nil)
    let length ← put (.bin .sub above below)
    let prior ← r.count s byte stop scope
    let removed ← matching byte (← r.select s index scope) length
    let rest ← put (.bin .sub prior removed)
    put (.bin .add rest (← matching byte (← r.visit x scope) length))
  | .arrayIf p s t => do
    let test ← r.visit p scope
    let yes ← r.count s byte stop scope
    put (.ite test yes (← r.count t byte stop scope))
  | .lam _ => do
    let vals := knownAll ((← get).nodes.toList.take (stop+1)) #[]
    match vals[stop]? with
    | some (some (.int n)) =>
      need (n.natAbs ≤ maxComputed) "too many computed cells"
      let total ← sumCells r array byte scope (min 0 n) n.natAbs 0 nil
      if n < 0 then put (.neg total) else pure total
    | _ => throw "the end position is not known"
  | _ => throw "expected an array"

/-! ## Tying the knot -/

def countAny (E : Env) (r : Rec) (array byte stop : Nat) (scope : List Nat) : G Nat :=
  match E.fixed with
  | none => reducedCount E r array byte stop scope
  | some f => exactCount E f r array byte stop scope

def recStep (E : Env) (r : Rec) : Rec where
  visit i scope := do
    match (← get).visits[(i, scope)]? with
    | some g => return g
    | none =>
      let g ← copy E r i scope
      modify fun s => { s with visits := s.visits.insert (i, scope) g }
      return g
  select array index scope := do
    match (← get).selects[(array, scope, index)]? with
    | some g => return g
    | none =>
      let g ← cell E r array index scope
      modify fun s => { s with selects := s.selects.insert (array, scope, index) g }
      return g
  count array byte stop scope := do
    match (← get).prefixes[(array, scope, byte, stop)]? with
    | some g => return g
    | none =>
      let g ← countAny E r array byte stop scope
      modify fun s => { s with prefixes := s.prefixes.insert (array, scope, byte, stop) g }
      return g

/-- The first argument limits the depth of the recursion. -/
def recs (E : Env) : Nat → Rec
  | 0 => ⟨fun _ _ => throw "too deep", fun _ _ _ => throw "too deep", fun _ _ _ _ => throw "too deep"⟩
  | n+1 => recStep E (recs E n)

/-! ## Instances -/

inductive Inst where
  | fresh (q : Nat)
  | term (q t : Nat)
  | lit (q : Nat) (n : Int)
  deriving DecidableEq, Repr, Inhabited

def Inst.claim : Inst → Nat
  | .fresh q | .term q _ | .lit q _ => q

def instantiate (r : Rec) (step : Inst) : G Unit := do
  let (body, scope) ← orElse (← get).claims[step.claim]? "expected a claim"
  match step with
  | .fresh q => do
    let k ← fresh (fun k => .ivar (.index k)) (.index body scope) scope true
    let g ← r.visit body (k :: scope)
    rule (← put (.imp g q))
  | .term q t => do
    need ((← get).ints.getD t false) "expected an integer term"
    let g ← r.visit body (t :: scope)
    rule (← put (.imp q g))
  | .lit q n => do
    need (small n) "expected a bounded integer"
    let t ← put (.int n)
    let g ← r.visit body (t :: scope)
    rule (← put (.imp q g))

def negate (negated : Bool) (root : Nat) : G Nat := if negated then put (.not root) else pure root

/-- The ground question. With `negated` it asks for the opposite. -/
def ground (E : Env) (fuel : Nat) (negated : Bool) (steps : List Inst) : G Nat := do
  let r := recs E fuel
  let _ ← put nought
  let root ← r.visit (E.src.size - 1) []
  let root ← negate negated root
  each steps (instantiate r)
  return root

end Slop
