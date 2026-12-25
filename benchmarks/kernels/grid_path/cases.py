"""Find the fewest moves through a grid. The search grows two vectors of its own by pushing."""

NAMES = "Bad Ragged Blocked NoPath visit steps cells width at moves distances queue goal next column".split()
ALLOCATES = True  # The search keeps its distances and its queue in two new vectors.


def text(*rows):
    return "".join(row + "\n" for row in rows).encode()


SNAKE = text(*["....", "###.", "....", ".###"] * 3, "....")

CASES = {
    "nothing": b"",
    "one free cell": b".\n",
    "one wall": b"#\n",
    "one row": text("......"),
    "one column": text(*"......"),
    "no final newline": b"...\n.#.\n...",
    "open square": text(*["....."] * 5),
    "around a wall": text(".#.", ".#.", "..."),
    "back up and left": text(".#...", ".#.#.", "...#.", "###..", "###.#", "###.."),
    "long way round": SNAKE,
    "no way around the edge": text("...#", "#...", "...#", "#..."),
    "other bytes are free": b". x\r\n#\0\xff#\n##..\n",
    "no path from the start": text(".#.", "#..", "..."),
    "no path to the goal": text("....", "...#", "..#."),
    "row cut in half": text(".....", "#####", "....."),
    "one row with a wall": text("..#."),
    "wall at the start": text("#.", ".."),
    "wall at the goal": text("..", ".#"),
    "short last row": text("...", "...", ".."),
    "long second row": text("..", "..."),
    "empty first row": text("", "..", ".."),
    "only newlines": b"\n\n",
    "ragged wins over blocked": text("#..", ".#"),
    "blocked wins over no path": text(".#.", "##.", "..#"),
    "uneven rows that fill the grid": text("...", "#", ".."),
}


def model(data):
    width = len(data.split(b"\n")[0])
    cells = data.replace(b"\n", b"")
    if not cells or not width or len(cells) % width:
        return "ragged grid\n", 1
    free = {divmod(i, width) for i, c in enumerate(cells) if c != ord("#")}
    start, goal = (0, 0), divmod(len(cells) - 1, width)
    if start not in free or goal not in free:
        return "blocked\n", 1
    # Move a whole front one step at a time.
    front, reached, moves = {start}, {start}, 0
    while front:
        if goal in front:
            return f"{moves}\n", 0
        near = {(y + down, x + right) for y, x in front for down, right in ((-1, 0), (1, 0), (0, -1), (0, 1))}
        front = {at for at in near if at in free and at not in reached}
        reached |= front
        moves += 1
    return f"no path, {len(reached)} cells reached\n", 1


def grid(rng, height, width, walls):
    return ["".join("#" if rng.random() < walls else "." for _ in range(width)) for _ in range(height)]


def random_case(rng):
    rows = grid(rng, rng.randrange(1, 9), rng.randrange(1, 9), rng.choice([0, 0.2, 0.3, 0.4]))
    if rng.random() < 0.8:
        # Most random grids would otherwise stop at a blocked corner.
        rows[0] = "." + rows[0][1:]
        rows[-1] = rows[-1][:-1] + "."
    if rng.random() < 0.1:
        i = rng.randrange(len(rows))
        rows[i] = rows[i][1:]
    # Every byte except # is free, even one that differs from it only in the top bit.
    return text(*rows).replace(b".", rng.choice([b".", b".", b"\xa3"]))


def solvable(rng):
    while True:
        rows = grid(rng, 500, 500, 0.25)
        if model(text(*rows))[1] == 0:
            return rows


def workload(rng):
    return text(*solvable(rng))


def failing_workload(rng):
    rows = solvable(rng)
    rows[480] = "#" * 500
    return text(*rows)
