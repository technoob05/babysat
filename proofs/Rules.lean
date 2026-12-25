section Words

variable {W : Type} (nudge : List W → Bool) (filler : W → Bool)

def onlyNudges : List W → Bool
  | [] => true
  | [a] => nudge [a] || filler a
  | [a, b] => nudge [a, b] || ((nudge [a] || filler a) && onlyNudges [b])
  | a :: b :: c :: r =>
    (nudge [a, b, c] && onlyNudges r) || (nudge [a, b] && onlyNudges (c :: r)) || ((nudge [a] || filler a) && onlyNudges (b :: c :: r))

inductive Built : List W → Prop
  | nil : Built []
  | skip {a r} : filler a = true → Built r → Built (a :: r)
  | one {a r} : nudge [a] = true → Built r → Built (a :: r)
  | two {a b r} : nudge [a, b] = true → Built r → Built (a :: b :: r)
  | three {a b c r} : nudge [a, b, c] = true → Built r → Built (a :: b :: c :: r)

theorem found_means_built (ws : List W) : onlyNudges nudge filler ws = true → Built nudge filler ws := by
  induction ws using onlyNudges.induct with
  | case1 => intro _; exact .nil
  | case2 a =>
    intro h
    simp only [onlyNudges, Bool.or_eq_true] at h
    rcases h with h | h
    · exact .one h .nil
    · exact .skip h .nil
  | case3 a b ih =>
    intro h
    simp only [onlyNudges, Bool.or_eq_true, Bool.and_eq_true] at h ih
    rcases h with h | ⟨h | h, t⟩
    · exact .two h .nil
    · exact .one h (ih t)
    · exact .skip h (ih t)
  | case4 a b c r ih3 ih2 ih1 =>
    intro h
    rw [onlyNudges] at h
    simp only [Bool.or_eq_true, Bool.and_eq_true] at h
    rcases h with (⟨h, t⟩ | ⟨h, t⟩) | ⟨h | h, t⟩
    · exact .three h (ih3 t)
    · exact .two h (ih2 t)
    · exact .one h (ih1 t)
    · exact .skip h (ih1 t)

theorem built_means_found (ws : List W) (b : Built nudge filler ws) : onlyNudges nudge filler ws = true := by
  induction b with
  | nil => rfl
  | @skip a r h _ ih => match r with
    | [] => simp [onlyNudges, h]
    | [_] => simp [onlyNudges, h] at ih ⊢; simp [ih]
    | _ :: _ :: _ => rw [onlyNudges]; simp [h, ih]
  | @one a r h _ ih => match r with
    | [] => simp [onlyNudges, h]
    | [_] => simp [onlyNudges, h] at ih ⊢; simp [ih]
    | _ :: _ :: _ => rw [onlyNudges]; simp [h, ih]
  | @two a b r h _ ih => match r with
    | [] => simp [onlyNudges, h]
    | _ :: _ => rw [onlyNudges]; simp [h, ih]
  | three h _ ih => rw [onlyNudges]; simp [h, ih]

theorem one_real_word_is_enough (ws : List W) (w : W) (here : w ∈ ws) (real : filler w = false)
    (unknown : ∀ p, nudge p = true → w ∉ p) : onlyNudges nudge filler ws = false := by
  cases found : onlyNudges nudge filler ws with
  | false => rfl
  | true =>
    exfalso
    have b := found_means_built nudge filler ws found
    clear found
    induction b with
    | nil => cases here
    | skip h _ ih =>
      rcases List.mem_cons.mp here with e | t
      · rw [e, h] at real; cases real
      · exact ih t
    | one h _ ih =>
      have no := unknown _ h
      simp at no here
      exact ih (here.resolve_left no)
    | two h _ ih =>
      have no := unknown _ h
      simp at no here
      exact ih ((here.resolve_left no.1).resolve_left no.2)
    | three h _ ih =>
      have no := unknown _ h
      simp at no here
      exact ih (((here.resolve_left no.1).resolve_left no.2.1).resolve_left no.2.2)

end Words

section Copies

structure Row where
  chat : Nat
  text : Nat
  time : Nat
  nudge : Bool

def copyOf (k r : Row) : Bool :=
  k.text == r.text && ((k.chat == r.chat && decide (r.time < k.time + 10)) || decide (r.time < k.time + 2))

def count (kept : List Row) : List Row → List Row
  | [] => kept
  | r :: rs => if (r.nudge && kept.any (copyOf · r)) = true then count kept rs else count (r :: kept) rs

theorem kept_stays (rs kept : List Row) (k : Row) (h : k ∈ kept) : k ∈ count kept rs := by
  induction rs generalizing kept with
  | nil => exact h
  | cons r rs ih =>
    unfold count
    split
    · exact ih kept h
    · exact ih (r :: kept) (List.mem_cons_of_mem r h)

theorem nothing_is_invented (rs kept : List Row) (k : Row) (h : k ∈ count kept rs) : k ∈ kept ∨ k ∈ rs := by
  induction rs generalizing kept with
  | nil => exact .inl h
  | cons r rs ih =>
    unfold count at h
    split at h
    · rcases ih kept h with a | a
      · exact .inl a
      · exact .inr (List.mem_cons_of_mem r a)
    · rcases ih (r :: kept) h with a | a
      · rcases List.mem_cons.mp a with e | t
        · exact .inr (e ▸ List.mem_cons_self)
        · exact .inl t
      · exact .inr (List.mem_cons_of_mem r a)

theorem real_messages_always_count (rs kept : List Row) (r : Row) (h : r ∈ rs) (real : r.nudge = false) : r ∈ count kept rs := by
  induction rs generalizing kept with
  | nil => cases h
  | cons x rs ih =>
    rcases List.mem_cons.mp h with e | t
    · subst e
      unfold count
      simp [real]
      exact kept_stays rs _ r List.mem_cons_self
    · unfold count
      split
      · exact ih kept t
      · exact ih _ t

theorem left_out_only_next_to_a_counted_copy (rs kept : List Row) (r : Row) (h : r ∈ rs) :
    r ∈ count kept rs ∨ ∃ k ∈ count kept rs, copyOf k r = true := by
  induction rs generalizing kept with
  | nil => cases h
  | cons x rs ih =>
    rcases List.mem_cons.mp h with e | t
    · subst e
      unfold count
      split
      · rename_i c
        simp only [Bool.and_eq_true, List.any_eq_true] at c
        obtain ⟨_, k, hk, near⟩ := c
        exact .inr ⟨k, kept_stays rs kept k hk, near⟩
      · exact .inl (kept_stays rs _ r List.mem_cons_self)
    · unfold count
      split
      · exact ih kept t
      · exact ih _ t

theorem no_copy_counts_twice (rs kept : List Row)
    (apart : kept.Pairwise (fun new old => new.nudge = true → copyOf old new = false)) :
    (count kept rs).Pairwise (fun new old => new.nudge = true → copyOf old new = false) := by
  induction rs generalizing kept with
  | nil => exact apart
  | cons r rs ih =>
    unfold count
    split
    · exact ih kept apart
    · rename_i c
      refine ih _ (List.pairwise_cons.mpr ⟨?_, apart⟩)
      intro k hk n
      cases near : copyOf k r with
      | false => rfl
      | true => exact absurd (by simp only [n, Bool.true_and, List.any_eq_true]; exact ⟨k, hk, near⟩) c

end Copies

#print axioms found_means_built
#print axioms built_means_found
#print axioms one_real_word_is_enough
#print axioms real_messages_always_count
#print axioms nothing_is_invented
#print axioms left_out_only_next_to_a_counted_copy
#print axioms no_copy_counts_twice
