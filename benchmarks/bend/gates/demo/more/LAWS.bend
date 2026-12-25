# Three more laws about Bend's demo app_win_is_bug_2d.

import Base
import ../main.bend as Game
import ../BOARD.bend as Board

# LAW: nobody stands on the flag before the first key. The page shows start() then.
law first_frame:
  {Board.at_flag(Game.start()) == False{} : Bool}

# LAW: the page draws the board that its owner wrote down. The runner fills it in.
law board:
  {Board.drawn() == "BOARD" : String}

# LAW: a move is a name and nothing else. The page passes on no more than that.
law plain_moves:
  {Game.key(119) == Some{Game.Up{}} : Maybe<Game.Move>}
