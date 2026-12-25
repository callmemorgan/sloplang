import Kernel.Soundness
import Kernel.WitnessSound

/-!
# Small questions

They show that the theorems are not empty. The check accepts some evidence, and
a theorem then says something about the question. Lean's kernel runs the witness
checks itself. It can't run hash tables, so `#guard` runs the refutations as
compiled code while this file is built.
-/

namespace Slop.Examples

/-- "x < 0 and x ≥ 5". -/
def never : Array Node := #[.ivar (.src "x"), .int 0, .int 5, .bin .lt 0 1, .bin .ge 0 2, .and [3, 4]]

/-- One step adds row 0 and row 1. -/
def proof : Refutation := .plain (.tree (.rows (.combine [(0, 1, 1)])))

#guard checkRefutation .scalar never proof

example (h : checkRefutation .scalar never proof = true) (M : Model) : ¬ Holds M never := checkRefutation_sound h M

-- The same step does not refute "x < 0 and x ≥ -5".
#guard !checkRefutation .scalar #[.ivar (.src "x"), .int 0, .int (-5), .bin .lt 0 1, .bin .ge 0 2, .and [3, 4]] proof

/-- "x = 1 and x = 2" with one node for each `x`. -/
def twice : Array Node :=
  #[.ivar (.src "x"), .ivar (.src "x"), .int 1, .int 2, .bin .eq 0 2, .bin .eq 1 3, .and [4, 5]]

/-- No assignment makes it true. -/
theorem twice_never (M : Model) : ¬ Holds M twice := by
  have e (i : Nat) (n : Node) (h : twice[i]? = some n) := den_some (M := M) [] h
  unfold Holds
  rw [show twice.size - 1 = 6 from rfl, e 6 (.and [4, 5]) rfl]
  simp [Node.eval, e 0 (.ivar (.src "x")) rfl, e 1 (.ivar (.src "x")) rfl, e 2 (.int 1) rfl, e 3 (.int 2) rfl, e 4 (.bin .eq 0 2) rfl, e 5 (.bin .eq 1 3) rfl, Bin.eval, Val.toBool]
  omega

/-- Two values for one name would prove it, so the check refuses a second node for a name. -/
example : checkWitness .scalar twice (.plain [.int 1, .int 2]) = false := by decide +kernel

/-- "x = 1" and its witness. -/
example : checkWitness .scalar #[.ivar (.src "x"), .int 1, .bin .eq 0 1] (.plain [.int 1]) = true := by decide +kernel

/-- "a[x / 0 + 1] = 5 and a[x / 0 + 2] = 6". -/
def undefined : Array Node :=
  #[.ivar (.src "x"), .int 0, .bin .div 0 1, .int 1, .bin .add 2 3, .int 2, .bin .add 2 5, .read "a" 4, .read "a" 6,
    .int 5, .int 6, .bin .eq 7 9, .bin .eq 8 10, .and [11, 12]]

/-- The values are those of `x` and of the two cells. -/
theorem undefined_witness : checkWitness .slices undefined (.plain [.int 1, .int 5, .int 6]) = true := by decide +kernel

/-- So for each meaning of `x / 0` there is an array. -/
example (d : Int → Int → Int) : ∃ M : Model, M.div0 = d ∧ Holds M undefined := by
  obtain ⟨M, h, -, -, hM⟩ := checkWitness_sound undefined_witness d (fun _ _ => 0) (fun _ _ => 0)
  exact ⟨M, h, hM⟩

/-- But no single array works for every meaning. -/
example : ¬ ∃ (I : Name → Int) (B : Name → Bool) (A : String → Int → Int),
    ∀ d, Holds ⟨I, B, A, d, fun _ _ => 0, fun _ _ => 0⟩ undefined := by
  rintro ⟨I, B, A, h⟩
  -- With `x / 0 = r` the question says that cell `r + 1` holds 5 and cell `r + 2` holds 6.
  have cells (r : Int) : A "a" (r + 1) = 5 ∧ A "a" (r + 2) = 6 := by
    have h := h fun _ _ => r
    have e (i : Nat) (n : Node) (h : undefined[i]? = some n) := den_some (M := ⟨I, B, A, fun _ _ => r, fun _ _ => 0, fun _ _ => 0⟩) [] h
    unfold Holds at h
    rw [show undefined.size - 1 = 13 from rfl, e 13 (.and [11, 12]) rfl] at h
    simpa [Node.eval, e 0 (.ivar (.src "x")) rfl, e 1 (.int 0) rfl, e 2 (.bin .div 0 1) rfl, e 3 (.int 1) rfl, e 4 (.bin .add 2 3) rfl, e 5 (.int 2) rfl, e 6 (.bin .add 2 5) rfl, e 7 (.read "a" 4) rfl, e 8 (.read "a" 6) rfl, e 9 (.int 5) rfl, e 10 (.int 6) rfl, e 11 (.bin .eq 7 9) rfl, e 12 (.bin .eq 8 10) rfl,
      Bin.eval, Val.toBool, Val.toInt, Model.div] using h
  have h0 := (cells 0).2
  have h1 := (cells 1).1
  rw [show (0 : Int) + 2 = 1 + 1 from rfl, h1] at h0
  cases h0

end Slop.Examples
