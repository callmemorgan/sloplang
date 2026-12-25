import Kernel.Check
import Kernel.RefuteSound
import Kernel.GroundSound

/-!
# Accepted refutations rule out every assignment

The parts come together here. Suppose that `M` makes the question true. Then
the ground question is true, then the one without reads, and then the tables
have a solution. No refutation can be accepted.
-/

set_option linter.unusedSimpArgs false

namespace Slop
open Std (HashMap)

/-- An accepted refutation of a scalar question rules out every assignment. -/
theorem refuteScalars_sound {level : Level} {nodes : Array Node} {keep : Option (List Nat)} {learned : List (List Lit × Rows)}
    {p : Proof} (h : refuteScalars level nodes keep learned p = true) (M : Model) : ¬ Holds M nodes := by
  intro hM
  unfold refuteScalars at h
  split at h
  · cases h
  rename_i s hs
  obtain ⟨w, f⟩ := problem_ok hs (by simpa using hM)
  split at h
  · cases h
  rename_i s1 h1
  have f1 : Facts M s1 w := by
    split at h1
    · cases h1; exact f
    · exact keepOnly_ok f h1
  split at h
  · cases h
  rename_i s2 h2
  rw [refute_ok (conflicts_ok f1 h2)] at h
  cases h

/-- The values of all symbols as one assignment. -/
def symbolModel (M : Model) (w : Vals) : Model :=
  { M with
    int := fun x => match x with | .index k | .count k => (w k).toInt | x => M.int x
    bool := fun x => match x with | .claim k => (w k).toBool | x => M.bool x }

theorem Node.eval_ground {M N : Model} (h : SameDiv M N) {d e : Nat → List Int → Val} {n : Node} {k : Nat} (hn : n.groundBelow k = true)
    (hd : ∀ j < k, d j [] = e j []) (hi : ∀ x : Name, x.fromSource = true → M.int x = N.int x)
    (hb : ∀ x : Name, x.fromSource = true → M.bool x = N.bool x) (ha : M.arr = N.arr) : n.eval M d [] = n.eval N e [] := by
  cases n <;> simp only [Node.groundBelow, Bool.false_eq_true, Bool.and_eq_true, decide_eq_true_eq, List.all_eq_true] at hn <;>
    simp only [Node.eval, ha]
  case ivar x => rw [hi x hn]
  case bvar x => rw [hb x hn]
  case and ps | or ps =>
    congr 1
    rw [Bool.eq_iff_iff]
    simp only [List.all_eq_true, List.any_eq_true]
    first
      | exact forall_congr' fun p => imp_congr_right fun hp => by rw [hd p (hn p hp)]
      | exact exists_congr fun p => and_congr_right fun hp => by rw [hd p (hn p hp)]
  case bin op x y => rw [hd _ hn.1, hd _ hn.2, Bin.eval_congr h]
  all_goals first
    | rw [hd _ hn]
    | rw [hd _ hn.1, hd _ hn.2]
    | rw [hd _ hn.1.1, hd _ hn.1.2, hd _ hn.2]

theorem den_ground {M : Model} {src : Array Node} {s : GSt} (g : GGood M src s) {w : Vals} (h : GSat M src s w) {out : Array Node}
    (ho : ∀ (i : Nat) (n : Node), s.nodes[i]? = some n → out[i]? = some n) (i : Nat) (hi : i < s.nodes.size) :
    den (symbolModel M w) out i [] = w i := by
  induction i using Nat.strongRecOn with
  | _ i ih =>
    have hn := Array.getElem?_eq_getElem hi
    generalize s.nodes[i] = n at hn
    have hd := Array.getElem?_eq_getElem (xs := s.defs) (i := i) (by rw [g.defs]; exact hi)
    generalize s.defs[i]'_ = d at hd
    have hb := g.below i n d hn hd
    have hv := h i n d hn hd
    rw [den_some _ (ho i n hn)]
    cases d with
    | plain =>
      rw [hv]
      refine Node.eval_ground (M := symbolModel M w) (N := M) (d := fun j e => if j < i then den (symbolModel M w) out j e else .int 0)
        (e := fun j _ => w j) ⟨rfl, rfl, rfl⟩ hb (fun j hj => ?_) ?_ ?_ rfl
      · rw [ite_eq_left hj]; exact ih j hj (by omega)
      · intro x hx; cases x <;> simp only [Name.fromSource, Bool.false_eq_true] at hx <;> rfl
      · intro x hx; cases x <;> simp only [Name.fromSource, Bool.false_eq_true] at hx <;> rfl
    | claim => rw [hb.1]; simp only [Node.eval, symbolModel]; rw [hv]; rfl
    | index => rw [hb.1]; simp only [Node.eval, symbolModel]; rw [hv]; rfl
    | tally => rw [hb.1]; simp only [Node.eval, symbolModel]; rw [hv]; rfl

theorem gGood_empty (M : Model) (src : Array Node) : GGood M src {} := by
  refine ⟨rfl, rfl, fun i n d h => by simp at h, ⟨fun _ => .int 0, fun i n d h => by simp at h⟩, fun w _ => ?_⟩
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩ <;> intros <;> simp_all

/-- The same with reads. -/
theorem refuteReads_sound {level : Level} {nodes : Array Node} {p : Proof} (h : refuteReads level nodes p = true) (M : Model) :
    ¬ Holds M nodes := by
  unfold refuteReads at h
  split at h
  · cases h
  · rename_i lowered hl
    exact fun hM => refuteScalars_sound h _ (lowerReads_ok hl hM)

/-- An accepted refutation of the ground question fixes the truth of the original. -/
theorem refuteRanges_sound {nodes : Array Node} {sorts : Array Srt} {fixed : Option Fixed} {p : RangeProof}
    (h : refuteRanges nodes sorts fixed p = true) {M : Model} (hs : SrcOk M nodes sorts) (hf : ∀ f, fixed = some f → Fits M f) :
    (den M nodes (nodes.size - 1) []).toBool = fixed.isSome := by
  unfold refuteRanges at h
  dsimp only at h
  split at h
  · cases h
  split at h
  · cases h
  rename_i root s hg
  split at h
  · cases h
  rename_i hr
  split at h
  · cases h
  rename_i lowered hl
  have hE : EnvOk M ⟨nodes, sorts, fixed, p.span.getD 0⟩ := ⟨hs, hf⟩
  obtain ⟨g, -, hroot⟩ := ground_spec hE _ _ _ _ _ _ hg (gGood_empty M nodes) fun _ _ => trivial
  obtain ⟨w, hw⟩ := g.model
  have hroot := hroot w hw
  have hrules := (g.facts w hw).rules
  simp only [Bool.not_eq_true', Bool.not_eq_false, List.all_eq_true, decide_eq_true_eq] at hr
  have hden := den_ground g hw (out := s.nodes.push (.and (root :: s.rules.toList))) fun i n h => by
    have := (Array.getElem?_eq_some_iff.1 h).1
    rw [Array.getElem?_push, ite_eq_right (by omega)]; exact h
  -- If the ground question held, its refutation would be wrong.
  have : (w root).toBool = false := by
    refine Bool.eq_false_iff.2 fun e => refuteScalars_sound h _ (lowerReads_ok hl (M := symbolModel M w) ?_)
    unfold Holds
    rw [Array.size_push, Nat.add_sub_cancel, den_some _ (n := .and (root :: s.rules.toList)) (by simp)]
    simp only [Node.eval, Val.bool.injEq, List.all_eq_true]
    intro i hi
    rw [ite_eq_left (hr i hi), hden i (hr i hi)]
    rcases List.mem_cons.1 hi with rfl | hi
    · exact e
    · rw [hrules i (by simpa using hi)]; rfl
  dsimp only at hroot
  rw [this] at hroot
  cases fixed with
  | none => simpa using hroot.symm
  | some f => simpa using hroot

theorem wellFormed_ok {nodes : Array Node} {sorts : Array Srt} (h : wellFormed nodes = some sorts) (M : Model) :
    SrcOk M nodes sorts ∧ sorts[nodes.size - 1]? = some .bool := by
  unfold wellFormed at h
  split at h
  · cases h
  split at h
  · rename_i out e
    split at h
    · rename_i hb
      cases h
      exact ⟨sortsOf_ok M nodes (done := []) (by simp) e rfl (fun i n hi => by simp at hi) (fun i t hi => by simp at hi)
        (fun i a j hi => by simp at hi), hb⟩
    · cases h
  · cases h

/-- **Refutations.** If the check accepts one, no assignment makes the question true. -/
theorem checkRefutation_sound {checker : Checker} {nodes : Array Node} {evidence : Refutation}
    (h : checkRefutation checker nodes evidence = true) (M : Model) : ¬ Holds M nodes := by
  unfold checkRefutation at h
  split at h
  · cases h
  rename_i sorts hw
  split at h
  · exact refuteScalars_sound h M
  · exact refuteScalars_sound h M
  · exact refuteReads_sound h M
  · exact refuteReads_sound h M
  · exact refuteReads_sound h M
  · rw [Bool.and_eq_true] at h
    have := refuteRanges_sound h.2 (wellFormed_ok hw M).1 fun f h => by cases h
    intro hM
    unfold Holds at hM
    rw [hM] at this
    cases this
  · cases h

end Slop
