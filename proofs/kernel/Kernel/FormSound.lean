import Kernel.Form

/-!
# Lemmas about forms and literals

`ev v f` is the value of form `f` when `v` gives the values of the variables.
Each operation on forms gets a lemma that says what it does to that value.
-/

namespace Slop
namespace Form
variable (v : Nat → Int)

theorem ev_append (f g : Form) : ev v (f ++ g) = ev v f + ev v g := by
  induction f with
  | nil => simp [ev]
  | cons p f ih => obtain ⟨x, c⟩ := p; simp only [List.cons_append, ev, ih]; omega

theorem ev_add (x : Nat) (c : Int) (f : Form) : ev v (add x c f) = c * v x + ev v f := by
  induction f with
  | nil => simp only [add]; split <;> simp_all [ev]
  | cons p f ih =>
    obtain ⟨y, d⟩ := p
    simp only [add]
    split
    · subst x
      split
      · simp only [ev]; grind
      · simp only [ev]; grind
    · simp only [ev, ih]; omega

theorem ev_put (x : Nat) (c : Int) (f : Form) : ev v (put x c f) = c * v x + ev v f := by
  induction f with
  | nil => simp [put, ev]
  | cons p f ih =>
    obtain ⟨y, d⟩ := p
    simp only [put]
    split
    · subst x; simp only [ev]; grind
    · simp only [ev, ih]; omega

theorem ev_addAll (k : Int) (a out : Form) : ev v (addAll k a out) = k * ev v a + ev v out := by
  induction a generalizing out with
  | nil => simp [addAll, ev]
  | cons p f ih => obtain ⟨x, c⟩ := p; simp only [addAll, ih, ev_add, ev]; grind

@[simp] theorem ev_linear (a b : Form) (k m : Int) : ev v (linear a b k m) = k * ev v a + m * ev v b := by
  simp only [linear, ev_addAll, ev]; omega

@[simp] theorem ev_negative (f : Form) : ev v (negative f) = - ev v f := by
  simp [negative, ev]

theorem ev_opposite (h0 : v 0 = 1) (f : Form) : ev v (opposite f) = 1 - ev v f := by
  simp [opposite, ev, h0]; omega

@[simp] theorem ev_var (x : Nat) : ev v (var x) = v x := by simp [var, ev]

theorem ev_split (h0 : v 0 = 1) (f : Form) : ev v f = ev v f.vars + f.const := by
  induction f with
  | nil => simp [ev, vars, const]
  | cons p f ih =>
    obtain ⟨x, c⟩ := p
    simp only [ev, vars, const]
    split
    · subst x; rw [h0, ih]; omega
    · simp only [ev, ih]; omega

/-- The greatest common divisor divides every coefficient. -/
theorem gcd_dvd (f : Form) : ∀ p ∈ f, ((gcd f : Nat) : Int) ∣ p.2 := by
  induction f with
  | nil => simp
  | cons q f ih =>
    obtain ⟨x, c⟩ := q
    intro p hp
    simp only [gcd]
    cases hp with
    | head => exact Int.ofNat_dvd_left.2 (Nat.gcd_dvd_left ..)
    | tail _ hp => exact Int.dvd_trans (Int.natCast_dvd_natCast.2 (Nat.gcd_dvd_right ..)) (ih p hp)

theorem ev_scaleDown (g : Int) (f : Form) (h : ∀ p ∈ f, g ∣ p.2) : ev v f = g * ev v (scaleDown g f) := by
  induction f with
  | nil => simp [ev, scaleDown]
  | cons p f ih =>
    obtain ⟨x, c⟩ := p
    simp only [ev, scaleDown]
    rw [ih fun q hq => h q (List.mem_cons_of_mem _ hq)]
    have : c = g * (c / g) := (Int.mul_ediv_cancel' (h (x, c) (by simp))).symm
    generalize c / g = d at *
    subst this
    grind

theorem ev_withConst (h0 : v 0 = 1) (f : Form) (c : Int) : ev v (withConst f c) = ev v f + c := by
  unfold withConst
  split
  · simp_all
  · simp [ev_append, ev, h0]

/-- Normalizing keeps the integer solutions of a row. -/
theorem normalize_iff (h0 : v 0 = 1) (f : Form) : ev v f.normalize ≤ 0 ↔ ev v f ≤ 0 := by
  unfold normalize
  simp only
  split
  · rfl
  · rename_i hg
    have hg : 0 < ((gcd f.vars : Nat) : Int) := by omega
    rw [ev_withConst v h0, ev_split v h0 f, ev_scaleDown v _ _ (gcd_dvd f.vars)]
    generalize ((gcd f.vars : Nat) : Int) = g at *
    generalize ev v (scaleDown g f.vars) = x
    generalize f.const = c
    have h1 := Int.le_ediv_iff_mul_le (a := x) (b := -c) hg
    rw [Int.mul_comm] at h1
    omega

/-- A row that is a positive constant can't hold. -/
theorem impossible_pos (h0 : v 0 = 1) (f : Form) (h : f.impossible = true) : 0 < ev v f := by
  unfold impossible at h
  split at h
  · simp [ev, h0]; simpa using h
  · cases h

theorem ev_perm {f g : Form} (h : f.Perm g) : ev v f = ev v g := by
  induction h with
  | nil => rfl
  | cons p _ ih => simp [ev, ih]
  | swap p q f => simp only [ev]; omega
  | trans _ _ h1 h2 => rw [h1, h2]

@[simp] theorem ev_sort (f : Form) : ev v f.sort = ev v f := ev_perm v (List.mergeSort_perm ..)

theorem ev_filter (f : Form) : ev v (f.filter (·.2 ≠ 0)) = ev v f := by
  induction f with
  | nil => rfl
  | cons p f ih =>
    obtain ⟨x, c⟩ := p
    by_cases h : c = 0
    · subst h; simpa [List.filter_cons, ev] using ih
    · have : (((x, c) :: f).filter (·.2 ≠ 0)) = (x, c) :: f.filter (·.2 ≠ 0) := by simp [h]
      rw [this]; simp only [ev, ih]

theorem ev_isConst (h0 : v 0 = 1) (f : Form) (h : f.isConst = true) : ev v f = f.const := by
  induction f with
  | nil => rfl
  | cons p f ih =>
    obtain ⟨x, c⟩ := p
    simp only [isConst, List.all_cons, Bool.and_eq_true, beq_iff_eq] at h
    obtain ⟨rfl, h⟩ := h
    simp only [ev, const, h0, ite_true, ih h]; omega

theorem ev_single (h0 : v 0 = 1) (f : Form) (h : f.single = some (x, s, c)) : ev v f = s * v x + c := by
  unfold single at h
  split at h
  · split at h
    · cases h
    · cases h; simp [ev]
  · split at h
    · split at h
      · cases h
      · cases h; subst_vars; simp [ev, h0]; omega
    · split at h
      · cases h; subst_vars; simp [ev, h0]
      · cases h
  · cases h

/-- A positive combination of two true rows is true. -/
theorem eliminate_le (h0 : v 0 = 1) {l r f : Form} (h : eliminate l r x = some f)
    (hl : ev v l ≤ 0) (hr : ev v r ≤ 0) : ev v f ≤ 0 := by
  unfold eliminate at h
  simp only at h
  split at h
  · split at h
    · cases h
      rw [normalize_iff v h0, ev_linear]
      generalize hk : ((_ : Nat) : Int) * ev v l = p
      generalize hm : ((_ : Nat) : Int) * ev v r = q
      have : p ≤ 0 := hk ▸ Int.mul_nonpos_of_nonneg_of_nonpos (Int.natCast_nonneg _) hl
      have : q ≤ 0 := hm ▸ Int.mul_nonpos_of_nonneg_of_nonpos (Int.natCast_nonneg _) hr
      omega
    · cases h
  · cases h

/-- A form reads only the variables it mentions. -/
theorem ev_congr {v w : Nat → Int} {n : Nat} {f : Form} (hf : f.within n = true) (h : ∀ x ≤ n, v x = w x) :
    ev v f = ev w f := by
  induction f with
  | nil => rfl
  | cons p f ih =>
    obtain ⟨x, c⟩ := p
    simp only [within, List.all_cons, Bool.and_eq_true, decide_eq_true_eq] at hf
    simp only [ev, h x hf.1, ih hf.2]

end Form

namespace Lit
@[simp] theorem ev_neg (b : Nat → Bool) (l : Lit) : l.neg.ev b = !l.ev b := by
  obtain ⟨k, p⟩ := l
  simp only [ev, neg]
  cases b k <;> cases p <;> rfl
@[simp] theorem neg_neg (l : Lit) : l.neg.neg = l := by obtain ⟨k, p⟩ := l; simp [neg]
theorem ev_top {b : Nat → Bool} (h : b 1 = true) : Lit.top.ev b = true := by simp [ev, top, h]
theorem ev_bot {b : Nat → Bool} (h : b 1 = true) : Lit.bot.ev b = false := by simp [ev, bot, h]
@[simp] theorem ev_pos (b : Nat → Bool) (k : Nat) : (Lit.mk k true).ev b = b k := by simp [ev]
@[simp] theorem ev_negative (b : Nat → Bool) (k : Nat) : (Lit.mk k false).ev b = !b k := by simp [ev]
end Lit

end Slop
