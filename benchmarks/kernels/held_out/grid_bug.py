"""Two planted bugs in grid_path: the search leaves the grid on the right, and it visits the first cell twice."""

from ..grid_path.cases import grid, model, text

KERNEL = "grid_path"

TASK = """
Two people report wrong numbers from this program. It should print the fewest moves from the first cell of a map to the last one. A move goes one cell up, down, left or right, never through a wall and never off the map.

One of them says that the program sometimes prints fewer moves than the shortest route that she can find by hand. For some maps it even prints a number of moves although there is no route at all.

The other one looks at maps without a route. For those, the program should print how many cells can be reached from the first one. The first cell counts too, and every cell counts once. Sometimes the number is higher than it should be, often by one.

Find and fix both bugs. The error messages and the maps that lead to `ragged grid` or `blocked` are right and stay the same.
"""

PLANTED = {
    "slop": r'''
<<<<<<<
  for i in 0..cells.len { distances.push(4294967295) }
=======
  for i in 0..cells.len { distances.push(0) }
>>>>>>>
<<<<<<<
    if column+1<width { visit(cells,at+1,moves,mut distances,mut queue) }
=======
    if at+1<cells.len { visit(cells,at+1,moves,mut distances,mut queue) }
>>>>>>>
<<<<<<<
  if cells[at]!=35 && distances[at]==4294967295 {
=======
  if cells[at]!=35 && distances[at]==0 {
>>>>>>>
''',
}

SOLUTION = {
    "slop": r'''
<<<<<<<
  for i in 0..cells.len { distances.push(0) }
=======
  for i in 0..cells.len { distances.push(4294967295) }
>>>>>>>
<<<<<<<
    if at+1<cells.len { visit(cells,at+1,moves,mut distances,mut queue) }
=======
    if column+1<width { visit(cells,at+1,moves,mut distances,mut queue) }
>>>>>>>
<<<<<<<
  if cells[at]!=35 && distances[at]==0 {
=======
  if cells[at]!=35 && distances[at]==4294967295 {
>>>>>>>
''',
}

CASES = {
    "open map": text("....", "....", "...."),
    "down the left side": text("...", ".##", "..."),
    "back to the left": text("....", "###.", "....", ".###", "...."),
    "a wall below the first row": text("....", "####", "...."),
    "the rows only touch at the edge": text("..", "#.", ".#", ".."),
    "first cell shut in": text(".#..", "#...", "...."),
    "one neighbor": text("..#.", "##..", "...."),
    "a room of four cells": text("..#.", "..#.", "##.."),
    "last cell shut in": text("....", "...#", "..#."),
    "one row with a wall": text("...#.."),
    "one column with a wall": text(".", ".", "#", "."),
    "two cells": text(".."),
    "one cell": text("."),
    "a dead end on the right": text("...", "##.", "#..", "#.#", "#.."),
    "wall in the first cell": text("#..", "..."),
    "wall in the last cell": text("...", "..#"),
    "short row": text("...", "..", "..."),
}


def random_case(rng):
    height, width = rng.randrange(2, 7), rng.randrange(2, 7)
    rows = grid(rng, height, width, rng.choice([0.2, 0.3, 0.4]))
    kind = rng.randrange(8)
    if kind > 4:
        # Long walls with a few gaps make routes that go back to the left.
        height, gaps = rng.choice([3, 5, 7]), rng.choice([1, 1, 2])
        rows = ["." * width for _ in range(height)]
        for i in range(1, height, 2):
            free = rng.sample(range(width), min(gaps, width))
            rows[i] = "".join("." if x in free and rng.random() < 0.9 else "#" for x in range(width))
            rows[i + 1] = grid(rng, 1, width, 0.1)[0]
    if kind > 0:
        rows[0] = "." + rows[0][1:]
        rows[-1] = rows[-1][:-1] + "."
    else:
        i = rng.choice([0, -1])
        rows[i] = "#" * len(rows[i])
    if kind == 1:
        i = rng.randrange(1, len(rows))
        rows[i] = rows[i][1:]
    return text(*rows)
