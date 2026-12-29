/- A finite model of the waiting hook's decision for well-formed events.
   The transcript parser, malformed JSON, time, and Python runtime are outside
   this model. test_babysat.py exhaustively compares the corresponding event
   states with the actual Python hook and checks when the fallback is called. -/

inductive Background where
  | absent
  | empty
  | live

def shouldBlock (reentry waiting : Bool) (background : Background)
    (cron legacyWake : Bool) : Bool :=
  if reentry || !waiting || cron then false
  else match background with
    | .live => false
    | .empty => true
    | .absent => !legacyWake

theorem live_cron_never_blocks (r w l : Bool) (b : Background) :
    shouldBlock r w b true l = false := by
  cases r <;> cases w <;> cases b <;> cases l <;> decide

theorem live_background_never_blocks (r w c l : Bool) :
    shouldBlock r w .live c l = false := by
  cases r <;> cases w <;> cases c <;> cases l <;> decide

theorem reentry_or_nonwaiting_never_blocks (b : Background) (c l : Bool) :
    shouldBlock true true b c l = false ∧
    shouldBlock true false b c l = false ∧
    shouldBlock false false b c l = false := by
  cases b <;> cases c <;> cases l <;> decide

theorem explicit_empty_background_ignores_legacy (l : Bool) :
    shouldBlock false true .empty false l = true := by
  cases l <;> decide

theorem missing_background_uses_legacy (l : Bool) :
    shouldBlock false true .absent false l = !l := by
  cases l <;> decide

#print axioms live_cron_never_blocks
#print axioms live_background_never_blocks
#print axioms reentry_or_nonwaiting_never_blocks
#print axioms explicit_empty_background_ignores_legacy
#print axioms missing_background_uses_legacy
