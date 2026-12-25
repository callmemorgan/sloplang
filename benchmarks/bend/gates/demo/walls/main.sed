# Give every move a number. A wall holds while that number is smaller than the next one.
12,15s/\{\}/{at: Nat}/
/case/s/\b(Up|Down|Left|Right)\{\}/\1{+at}/g
s/\b(Up|Down|Left|Right)\{\}/\1{0n}/g
117,131s/move\(/move(ticks(at), /
113s/\(/(solid: Bool, /
115s/wall\(/solid \&\& wall(/
112a\
# the clock moved on since this press\
def ticks(+at: Nat) -> Bool:\
  Nat.is_lt(at, 1n+at)\

