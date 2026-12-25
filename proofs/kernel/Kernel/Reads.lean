import Kernel.Language
import Std.Data.HashMap

/-!
# Array reads

This follows `lab/slice_terms.py`. Each read becomes an integer. Two reads of
one array at equal positions agree.
-/

namespace Slop

/-- An index as a base node plus a literal. The base must come before the index. -/
def address (nodes : Array Node) (i : Nat) : Option Nat × Int :=
  match nodes[i]? with
  | some (.int n) => (none, n)
  | some (.bin op x y) =>
    if (op = .add ∨ op = .sub) ∧ x < i ∧ y < i then
      match nodes[y]?, nodes[x]? with
      | some (.int n), _ => (some x, if op = .add then n else -n)
      | _, some (.int n) => if op = .add then (some y, n) else (some i, 0)
      | _, _ => (some i, 0)
    else (some i, 0)
  | _ => (some i, 0)

/-- For one array: base, then offset, then the reads there. All in order of first use. -/
abbrev Seen := List (Option Nat × List (Int × List Nat))

def Seen.pairs (base : Option Nat) (offset : Int) (b : Nat) : Seen → List (Nat × Nat)
  | [] => []
  | (other, groups) :: rest =>
    (groups.flatMap fun (o, reads) =>
      if other = base ∧ o ≠ offset then [] else reads.map fun a => (a, b)) ++ Seen.pairs base offset b rest

def addOffset (offset : Int) (b : Nat) : List (Int × List Nat) → List (Int × List Nat)
  | [] => [(offset, [b])]
  | (o, reads) :: rest => if o = offset then (o, reads ++ [b]) :: rest else (o, reads) :: addOffset offset b rest

def Seen.add (base : Option Nat) (offset : Int) (b : Nat) : Seen → Seen
  | [] => [(base, [(offset, [b])])]
  | (other, groups) :: rest =>
    if other = base then (other, addOffset offset b groups) :: rest else (other, groups) :: Seen.add base offset b rest

def readArray : Option Node → Option (String × Nat)
  | some (.read a i) => some (a, i)
  | _ => none

/-- Every pair of reads that could use the same cell. -/
def allPairs (nodes : Array Node) : List Node → Nat → List (String × Seen) → List (Nat × Nat)
  | [], _, _ => []
  | .read a i :: rest, b, seen =>
    let (base, offset) := address nodes i
    let old := (seen.lookup a).getD []
    old.pairs base offset b ++ allPairs nodes rest (b+1) ((a, old.add base offset b) :: seen.filter (·.1 ≠ a))
  | _ :: rest, b, seen => allPairs nodes rest (b+1) seen

def orderedPairs : List (Nat × Nat) → Bool
  | p :: q :: l => (p.1 < q.1 || (p.1 = q.1 && p.2 < q.2)) && orderedPairs (q :: l)
  | _ => true

/-- Nodes that `lowerReads` understands: no binders, no array expressions and no name of its own. -/
def Node.plain : Node → Bool
  | .int _ | .bool _ | .and _ | .or _ | .not _ | .imp .. | .ite .. | .bin .. | .neg _ | .read .. => true
  | .ivar (.cell _) | .bvar (.cell _) => false
  | .ivar _ | .bvar _ => true
  | _ => false

def cellNode (i : Nat) : Node → Node
  | .read _ _ => .ivar (.cell i)
  | n => n

/-- Three nodes for one pair, placed at position `at'`. -/
def pairNodes (nodes : Array Node) (at' : Nat) (p : Nat × Nat) : Option (List Node) :=
  match readArray nodes[p.1]?, readArray nodes[p.2]? with
  | some (a, i), some (b, j) =>
    if a = b ∧ p.1 < p.2 ∧ i < p.1 ∧ j < p.2 then some [.bin .eq j i, .bin .eq p.2 p.1, .imp at' (at'+1)] else none
  | _, _ => none

def pairRules (nodes : Array Node) (start : Nat) : List (Nat × Nat) → Option (List Node)
  | [] => some []
  | p :: ps =>
    match pairNodes nodes start p, pairRules nodes (start+3) ps with
    | some ns, some rest => some (ns ++ rest)
    | _, _ => none

/-- Replace all reads. Without `chosen` every pair gets its rule. -/
def lowerReads (nodes : Array Node) (chosen : Option (List (Nat × Nat))) : Option (Array Node) :=
  let pairs := chosen.getD (allPairs nodes nodes.toList 0 [])
  if !nodes.all Node.plain ∨ nodes.size = 0 ∨ (chosen.isSome ∧ !orderedPairs pairs) then none else
  let cells := nodes.toList.mapIdx cellNode
  if pairs = [] then some cells.toArray else
  match pairRules nodes nodes.size pairs with
  | none => none
  | some rules =>
    let root := Node.and ((nodes.size - 1) :: (List.range pairs.length).map fun k => nodes.size + 3*k + 2)
    if nodes.size + rules.length + 1 ≤ maxNodes then some (cells ++ rules ++ [root]).toArray else none

end Slop
