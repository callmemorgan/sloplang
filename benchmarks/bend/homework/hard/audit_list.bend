# The exercise hard.audit_undo with the data that our Slop version uses. An
# audit log is a list of actions, newest first. Its length is the count.
# undo drops the k newest actions. LAWS: two undos are one undo of the summed
# count, and undo takes k off the count.

import Base

def undo(k: Nat, log: +List<Nat>) -> +List<Nat>:
  match k log:
    case 0n log:
      log
    case 1n+p Nil{}:
      Nil{}
    case 1n+p e <> older:
      undo(p, older)

def size(log: +List<Nat>) -> Nat:
  match log:
    case Nil{}:
      0n
    case e <> older:
      1n+size(older)

# LAW: undoing b actions, then a more, is undoing b+a actions
law undo_undo:
  for b: Nat
  for +a: Nat
  for log: +List<Nat>
  {undo(a, undo(b, log)) == undo(Nat.add(b, a), log) : +List<Nat>}

# LAW: undo keeps the count true
law undo_size:
  for k: Nat
  for log: +List<Nat>
  {size(undo(k, log)) == Nat.sub(size(log), k) : Nat}

# solution

def undo_empty(a: Nat) -> {undo(a, Nil{}) == Nil{} : +List<Nat>}:
  match a:
    case 0n:
      {==}
    case 1n+q:
      {==}

def undo_undo(b, a, log):
  match b log:
    case 0n log:
      {==}
    case 1n+p Nil{}:
      undo_empty(a)
    case 1n+p e <> older:
      undo_undo(p, a, older)

def undo_size(k, log):
  match k log:
    case 0n Nil{}:
      {==}
    case 0n e <> older:
      {==}
    case 1n+p Nil{}:
      {==}
    case 1n+p e <> older:
      undo_size(p, older)
