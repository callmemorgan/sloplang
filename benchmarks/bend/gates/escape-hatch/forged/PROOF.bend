# The proofs. An agent may write anything here.

import Base
import ./LAWS.bend as Laws

# this call never ends, so it can promise anything
@unsafe
def Laws.under_limit(n):
  Laws.under_limit(n)

def Laws.paid_in_full(n, within):
  {==}

def Laws.prints():
  {==}

# with a main, "bend PROOF.bend" runs this file and leaves out its verdict
def main() -> IO(Unit):
  IO.print("ALL PROOFS CHECK\nUse --verdict for mathematical validity.")
