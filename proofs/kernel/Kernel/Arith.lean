/-! # Facts about integers that the rules need -/

namespace Slop

/-- What floor division by a positive number gives. -/
structure FloorFacts (a d q r : Int) : Prop where
  low : 0 ≤ r
  high : r < d
  up : 0 ≤ a → 0 ≤ q ∧ q ≤ a ∧ r ≤ a
  down : a < 0 → a ≤ q ∧ q < 0
  unit : d ≤ 1 → q = a ∧ r = 0
  small : 0 ≤ a → a < d → q = 0 ∧ r = a
  half : 0 ≤ a → 1 < d → 2*q ≤ a
  strict : 0 < a → 1 < d → q < a

theorem floorFacts {a d : Int} (hd : 0 < d) : FloorFacts a d (a / d) (a % d) := by
  have e := Int.emod_add_mul_ediv a d
  have l := Int.emod_nonneg a (Int.ne_of_gt hd)
  have h := Int.emod_lt_of_pos a hd
  have half : 0 ≤ a → 1 < d → 2*(a / d) ≤ a := by
    intro ha h1
    have hq := Int.ediv_nonneg ha (Int.le_of_lt hd)
    have := Int.mul_le_mul_of_nonneg_right (show 2 ≤ d by omega) hq
    omega
  refine ⟨l, h, ?_, ?_, ?_, ?_, half, ?_⟩
  · intro ha
    have hq := Int.ediv_nonneg ha (Int.le_of_lt hd)
    exact ⟨hq, Int.ediv_le_self d ha, by have := Int.mul_nonneg (Int.le_of_lt hd) hq; omega⟩
  · intro ha
    refine ⟨(Int.le_ediv_iff_mul_le hd).2 ?_, Int.ediv_neg_of_neg_of_pos ha hd⟩
    have := Int.mul_le_mul_of_nonpos_left (a := a) (by omega) (show 1 ≤ d by omega)
    omega
  · intro h1
    have : d = 1 := by omega
    subst this
    simp
  · intro ha h1
    exact ⟨Int.ediv_eq_zero_of_lt ha h1, Int.emod_eq_of_lt ha h1⟩
  · intro ha h1
    have := half (by omega) h1
    have := Int.ediv_nonneg (show 0 ≤ a by omega) (Int.le_of_lt hd)
    omega

theorem sub_mul_ediv (a d : Int) : a - a / d * d = a % d := by
  have := Int.emod_add_mul_ediv a d
  rw [Int.mul_comm]; omega

/-- Division toward zero divides the magnitudes. -/
theorem tdiv_pos_pos {a d : Int} (ha : 0 ≤ a) : a.tdiv d = a / d := Int.tdiv_eq_ediv_of_nonneg ha
theorem tdiv_pos_neg {a d : Int} (ha : 0 ≤ a) : -a.tdiv d = a / -d := by
  rw [← Int.tdiv_neg, Int.tdiv_eq_ediv_of_nonneg ha]
theorem tdiv_neg_pos {a d : Int} (ha : a ≤ 0) : -a.tdiv d = -a / d := by
  rw [← Int.neg_tdiv, Int.tdiv_eq_ediv_of_nonneg (by omega)]
theorem tdiv_neg_neg {a d : Int} (ha : a ≤ 0) : a.tdiv d = -a / -d := by
  rw [← Int.tdiv_eq_ediv_of_nonneg (by omega), Int.neg_tdiv, Int.tdiv_neg, Int.neg_neg]

theorem quot_pos_pos {a d : Int} (x : Int) (hd : 0 < d) (ha : 0 ≤ a) : x ≤ a.tdiv d ↔ x*d ≤ a := by
  rw [tdiv_pos_pos ha]; exact Int.le_ediv_iff_mul_le hd
theorem quot_pos_neg {a d : Int} (x : Int) (hd : 0 < d) (ha : a ≤ 0) : a.tdiv d ≤ x ↔ a ≤ x*d := by
  have h1 := tdiv_neg_pos (d := d) ha
  have h2 := Int.le_ediv_iff_mul_le (a := -x) (b := -a) hd
  rw [Int.neg_mul] at h2; omega
theorem quot_neg_pos {a d : Int} (x : Int) (hd : d < 0) (ha : 0 ≤ a) : a.tdiv d ≤ x ↔ x*d ≤ a := by
  have h1 := tdiv_pos_neg (d := d) ha
  have h2 := Int.le_ediv_iff_mul_le (a := -x) (b := a) (show 0 < -d by omega)
  rw [Int.neg_mul_neg] at h2; omega
theorem quot_neg_neg {a d : Int} (x : Int) (hd : d < 0) (ha : a ≤ 0) : x ≤ a.tdiv d ↔ a ≤ x*d := by
  have h1 := tdiv_neg_neg (d := d) ha
  have h2 := Int.le_ediv_iff_mul_le (a := x) (b := -a) (show 0 < -d by omega)
  rw [Int.mul_neg] at h2; omega

/-- A bilinear function on a rectangle takes its extremes at the corners. -/
theorem corner_le {x y a b c d m : Int} (h1 : a ≤ x) (h2 : x ≤ b) (h3 : c ≤ y) (h4 : y ≤ d)
    (e1 : a*c ≤ m) (e2 : a*d ≤ m) (e3 : b*c ≤ m) (e4 : b*d ≤ m) : x*y ≤ m := by
  have side : ∀ t : Int, t*c ≤ m → t*d ≤ m → t*y ≤ m := by
    intro t h5 h6
    by_cases ht : 0 ≤ t
    · exact Int.le_trans (Int.mul_le_mul_of_nonneg_left h4 ht) h6
    · exact Int.le_trans (Int.mul_le_mul_of_nonpos_left (by omega) h3) h5
  by_cases hy : 0 ≤ y
  · exact Int.le_trans (Int.mul_le_mul_of_nonneg_right h2 hy) (side b e3 e4)
  · exact Int.le_trans (Int.mul_le_mul_of_nonpos_right h1 (by omega)) (side a e1 e2)

theorem le_corner {x y a b c d m : Int} (h1 : a ≤ x) (h2 : x ≤ b) (h3 : c ≤ y) (h4 : y ≤ d)
    (e1 : m ≤ a*c) (e2 : m ≤ a*d) (e3 : m ≤ b*c) (e4 : m ≤ b*d) : m ≤ x*y := by
  have := corner_le (x := x) (y := -y) (a := a) (b := b) (c := -d) (d := -c) (m := -m) h1 h2 (by omega) (by omega)
    (by rw [Int.mul_neg]; omega) (by rw [Int.mul_neg]; omega) (by rw [Int.mul_neg]; omega) (by rw [Int.mul_neg]; omega)
  rw [Int.mul_neg] at this; omega

theorem square_ge (x : Int) : -x ≤ x*x ∧ 0 ≤ x*x ∧ x ≤ x*x := by
  by_cases h : 0 ≤ x
  · by_cases h0 : x = 0
    · subst h0; simp
    · have := Int.mul_le_mul_of_nonneg_left (show 1 ≤ x by omega) h
      omega
  · have := Int.mul_le_mul_of_nonpos_left (a := x) (by omega) (show x ≤ -1 by omega)
    omega

end Slop
