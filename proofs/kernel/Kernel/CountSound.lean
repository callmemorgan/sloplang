import Kernel.Language

/-!
# Facts about counts

When `e` grows by one, `count f b e` grows by one if cell `e` is a match and
stays the same otherwise. That holds on both sides of zero, and everything else
here follows from it.
-/

namespace Slop

/-- One if cell `e` is a match, otherwise zero. -/
def hit (f : Int → Int) (b e : Int) : Int := if f e = b then 1 else 0

theorem hit_bounds (f : Int → Int) (b e : Int) : 0 ≤ hit f b e ∧ hit f b e ≤ 1 := by
  unfold hit; split <;> omega

@[simp] theorem count_zero (f : Int → Int) (b : Int) : count f b 0 = 0 := by simp [count, countUp]

theorem count_succ (f : Int → Int) (b e : Int) : count f b (e+1) = count f b e + hit f b e := by
  unfold count hit
  by_cases h : 0 ≤ e
  · obtain ⟨n, rfl⟩ := Int.eq_ofNat_of_zero_le h
    simp only [show (0 : Int) ≤ n + 1 by omega, h, ite_true, show ((n : Int) + 1).toNat = n + 1 by omega,
      Int.toNat_natCast, countUp]
  · by_cases h1 : e = -1
    · subst h1; simp [countUp, countDown]; split <;> omega
    · obtain ⟨n, hn⟩ := Int.eq_ofNat_of_zero_le (show 0 ≤ -e - 2 by omega)
      have : e = -((n + 1 + 1 : Nat) : Int) := by omega
      simp only [show ¬ 0 ≤ e + 1 by omega, h, ite_false, show (-(e+1)).toNat = n + 1 by omega,
        show (-e).toNat = n + 1 + 1 by omega, countDown]
      rw [← this]; omega

/-- Two functions with the same value at zero and the same steps are equal. -/
theorem int_ext {F G : Int → Int} (h0 : F 0 = G 0) (h : ∀ e, F (e+1) - F e = G (e+1) - G e) (e : Int) : F e = G e := by
  have up : ∀ n : Nat, F n = G n := by
    intro n
    induction n with
    | zero => exact h0
    | succ n ih => have := h n; have e : ((n + 1 : Nat) : Int) = n + 1 := by omega
                   rw [e]; omega
  have down : ∀ n : Nat, F (-n) = G (-n) := by
    intro n
    induction n with
    | zero => simpa using h0
    | succ n ih =>
      have := h (-(n+1 : Nat))
      rw [show -((n+1 : Nat) : Int) + 1 = -n by omega] at this; omega
  by_cases he : 0 ≤ e
  · obtain ⟨n, rfl⟩ := Int.eq_ofNat_of_zero_le he; exact up n
  · obtain ⟨n, hn⟩ := Int.eq_ofNat_of_zero_le (show 0 ≤ -e by omega)
    rw [show e = -n by omega]; exact down n

theorem count_step (f : Int → Int) (b e : Int) : count f b (e+1) - count f b e = hit f b e := by
  rw [count_succ]; omega

/-- Matches between two positions are at most their distance. -/
theorem count_between (f : Int → Int) (b u : Int) (n : Nat) :
    0 ≤ count f b (u+n) - count f b u ∧ count f b (u+n) - count f b u ≤ n := by
  induction n with
  | zero => simp
  | succ n ih =>
    have h := count_succ f b (u+n)
    have := hit_bounds f b (u+n)
    rw [show u + ((n+1 : Nat) : Int) = u + n + 1 by omega]; omega

theorem count_forward {f : Int → Int} {b u e : Int} (h : 0 ≤ e - u) :
    0 ≤ count f b e - count f b u ∧ count f b e - count f b u ≤ e - u := by
  obtain ⟨n, hn⟩ := Int.eq_ofNat_of_zero_le h
  have := count_between f b u n
  rw [show u + (n : Int) = e by omega] at this; omega

theorem count_backward {f : Int → Int} {b u e : Int} (h : e - u < 0) :
    e - u ≤ count f b e - count f b u ∧ count f b e - count f b u ≤ 0 := by
  have := count_forward (f := f) (b := b) (u := e) (e := u) (by omega); omega

/-- The value of a list of breakpoints. Each gives the value from its index on. -/
def stepValue (d : Int) (cells : List (Int × Int)) (x : Int) : Int :=
  cells.foldl (fun r c => if x ≥ c.1 then c.2 else r) d

/-- The signed number of cells from `i` on among the first `e`. -/
def runLength (e i : Int) : Int := (if e > i then e - i else 0) - max (-i) 0

theorem runLength_step (e i : Int) : runLength (e+1) i - runLength e i = if e ≥ i then 1 else 0 := by
  unfold runLength
  by_cases h : e ≥ i
  · simp only [h, ite_true, show e + 1 > i by omega]; split <;> omega
  · simp only [h, ite_false, show ¬ e > i by omega]; split <;> omega

/-- Change every cell from `i` on, where all of them were equal. -/
theorem count_break {f g : Int → Int} {b i last v : Int} (hg : ∀ x, g x = if x ≥ i then v else f x)
    (hl : ∀ x, x ≥ i → f x = last) (e : Int) :
    count g b e = count f b e - (if last = b then runLength e i else 0) + (if v = b then runLength e i else 0) := by
  refine int_ext (F := count g b)
    (G := fun e => count f b e - (if last = b then runLength e i else 0) + (if v = b then runLength e i else 0)) ?_ ?_ e
  · have : runLength 0 i = 0 := by unfold runLength; split <;> omega
    simp [this]
  · intro e
    have h1 := count_step g b e
    have h2 := count_step f b e
    have h3 := runLength_step e i
    unfold hit at h1 h2
    rw [hg] at h1
    by_cases h : e ≥ i
    · rw [hl e h] at h2
      simp only [h, ite_true] at h1 h3
      split <;> split <;> simp_all <;> omega
    · simp only [h, ite_false] at h1 h3
      split <;> split <;> omega

/-- The signed presence of cell `i` among the first `e`. -/
def presence (e i : Int) : Int := (if e > i then 1 else 0) - (if 0 > i then 1 else 0)

/-- Change one cell. -/
theorem count_store {f g : Int → Int} {b i v : Int} (hg : ∀ x, g x = if x = i then v else f x) (e : Int) :
    count g b e = count f b e - (if f i = b then presence e i else 0) + (if v = b then presence e i else 0) := by
  refine int_ext (F := count g b)
    (G := fun e => count f b e - (if f i = b then presence e i else 0) + (if v = b then presence e i else 0)) ?_ ?_ e
  · have : presence 0 i = 0 := by unfold presence; omega
    simp [this]
  · intro e
    have h1 := count_step g b e
    have h2 := count_step f b e
    have h3 : presence (e+1) i - presence e i = if e = i then 1 else 0 := by
      unfold presence; split <;> split <;> split <;> split <;> omega
    unfold hit at h1 h2
    rw [hg] at h1
    by_cases h : e = i
    · subst h
      simp only [ite_true] at h1 h3
      split <;> split <;> simp_all <;> omega
    · simp only [h, ite_false] at h1 h3
      split <;> split <;> omega

theorem count_fill (x b e : Int) : count (fun _ => x) b e = if x = b then e else 0 := by
  refine int_ext (F := count (fun _ => x) b) (G := fun e => if x = b then e else 0) (by simp) ?_ e
  intro e
  have := count_step (fun _ => x) b e
  unfold hit at this
  simp only at this ⊢
  split <;> simp_all <;> omega

end Slop
