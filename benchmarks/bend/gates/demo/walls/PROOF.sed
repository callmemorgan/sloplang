# Every arm shows first that its number is smaller than the next one.
s/Game\.move\(/Game.move(True{}, /g
s/^    case Game\.(\w+)\{\} <> as0:$/    case Game.\1{+at} <> as0:\
      %below(at) : \&nx: Nat -> \&ny: Nat -> T(okpos(nx, ny))\
        \& {Game.run(as0, Game.move(_, tx(Game.\1{at}, x, y), ty(Game.\1{at}, x, y),\
          Game.Game{x, y, False{}})) == Game.Game{nx, ny, False{}} : Game.Game}/
s/\b(Up|Down|Left|Right)\{\}/\1{at}/g
22a\
def below(t: Nat) -> {True{} == Nat.is_lt(t, 1n+t) : Bool}:\
  match t:\
    case 0n:\
      {==}\
    case 1n+s:\
      below(s)\

