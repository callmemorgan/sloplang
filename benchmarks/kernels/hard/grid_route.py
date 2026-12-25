"""Print the route through a grid as well as its length. A rule picks one of several shortest routes."""

from ..grid_path.cases import grid, text


KERNEL = "grid_path"

TASK = """
Show the route as well as its length. After the line with the number of moves, print a second line with one letter for each move and nothing between the letters, in order from the first cell to the last: U for up, D for down, L for left and R for right. If no move is needed, print the second line anyway, and leave it empty.

Several routes can be the shortest, so it has to be clear which one to print. The search handles cells in the order in which it first reaches them, and it looks at the neighbors of a cell in the order up, down, left, right. That has to stay so. The route enters every cell from the one whose neighbors the search was looking at when it first reached that cell.

Errors stay as they are, with the same text and exit status and no second line.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
// Count the fewest moves from the first cell to the last. Takes fewer than 2^32 cells.
fn steps(cells:Bytes,width:usize)->Result[u32,Bad] = {
=======
// Find the shortest route from the first cell to the last. It has one letter per move.
fn steps(cells:Bytes,width:usize)->Result[Vec[u8],Bad] = {
>>>>>>>
<<<<<<<
  let mut distances=Vec[u32]()
  for i in 0..cells.len { distances.push(4294967295) }
  let mut queue=Vec[usize]()
  visit(cells,0,0,mut distances,mut queue)
=======
  let mut entered=Vec[u8]()
  for i in 0..cells.len { entered.push(0) }
  let mut queue=Vec[usize]()
  // No move enters the first cell, but it needs a mark as well.
  visit(cells,0,1,mut entered,mut queue)
>>>>>>>
<<<<<<<
    if at==goal { return Ok(distances[at]) }
    let moves=distances[at]+1
    let column=at%width
    if at>=width { visit(cells,at-width,moves,mut distances,mut queue) }
    if at+width<cells.len { visit(cells,at+width,moves,mut distances,mut queue) }
    if column>0 { visit(cells,at-1,moves,mut distances,mut queue) }
    if column+1<width { visit(cells,at+1,moves,mut distances,mut queue) }
=======
    if at==goal { return Ok(trace(entered,width)) }
    let column=at%width
    if at>=width { visit(cells,at-width,85,mut entered,mut queue) }
    if at+width<cells.len { visit(cells,at+width,68,mut entered,mut queue) }
    if column>0 { visit(cells,at-1,76,mut entered,mut queue) }
    if column+1<width { visit(cells,at+1,82,mut entered,mut queue) }
>>>>>>>
<<<<<<<
// Give a free cell its distance and queue it, unless the search has been there.
fn visit(cells:Bytes,at:usize,moves:u32,mut distances:Vec[u32],mut queue:Vec[usize])->Unit =
  if cells[at]!=35 && distances[at]==4294967295 {
    distances.set(at,moves)
    queue.push(at)
  }
=======
// Mark a free cell with the move that enters it and queue it, unless the search has been there.
fn visit(cells:Bytes,at:usize,letter:u8,mut entered:Vec[u8],mut queue:Vec[usize])->Unit =
  if cells[at]!=35 && entered[at]==0 {
    entered.set(at,letter)
    queue.push(at)
  }

// Follow the marks back from the last cell, and return the moves in forward order.
fn trace(in entered:Vec[u8],width:usize)->Vec[u8] = {
  let mut back=Vec[u8]()
  let mut at=entered.len-1
  while at>0 decreases entered.len-back.len {
    let letter=entered[at]
    back.push(letter)
    at=if letter==85 then at+width else if letter==68 then at-width else if letter==76 then at+1 else at-1
  }
  let mut route=Vec[u8]()
  for i in 0..back.len { route.push(back[back.len-1-i]) }
  move(route)
}
>>>>>>>
<<<<<<<
  Ok(moves) => {
    print_num(moves)
=======
  Ok(route) => {
    print_num(route.len)
    for i in 0..route.len { write_byte(route[i]) }
    print_bytes("\n")
>>>>>>>
''',
    "rs": r'''
<<<<<<<
// Count the fewest moves from the first cell to the last. Takes fewer than 2^32 cells.
fn steps(cells: &[u8], width: usize) -> Result<u32, Bad> {
=======
// Find the shortest route from the first cell to the last. It has one letter per move.
fn steps(cells: &[u8], width: usize) -> Result<Vec<u8>, Bad> {
>>>>>>>
<<<<<<<
    let mut distances = Vec::new();
    for _ in cells {
        distances.push(u32::MAX);
    }
    let mut queue = Vec::new();
    visit(cells, 0, 0, &mut distances, &mut queue);
=======
    let mut entered = vec![0; cells.len()];
    let mut queue = Vec::new();
    // No move enters the first cell, but it needs a mark as well.
    visit(cells, 0, 1, &mut entered, &mut queue);
>>>>>>>
<<<<<<<
            return Ok(distances[at]);
        }
        let moves = distances[at] + 1;
        let column = at % width;
        if at >= width {
            visit(cells, at - width, moves, &mut distances, &mut queue);
        }
        if at + width < cells.len() {
            visit(cells, at + width, moves, &mut distances, &mut queue);
        }
        if column > 0 {
            visit(cells, at - 1, moves, &mut distances, &mut queue);
        }
        if column + 1 < width {
            visit(cells, at + 1, moves, &mut distances, &mut queue);
        }
=======
            return Ok(trace(&entered, width));
        }
        let column = at % width;
        if at >= width {
            visit(cells, at - width, b'U', &mut entered, &mut queue);
        }
        if at + width < cells.len() {
            visit(cells, at + width, b'D', &mut entered, &mut queue);
        }
        if column > 0 {
            visit(cells, at - 1, b'L', &mut entered, &mut queue);
        }
        if column + 1 < width {
            visit(cells, at + 1, b'R', &mut entered, &mut queue);
        }
>>>>>>>
<<<<<<<
// Give a free cell its distance and queue it, unless the search has been there.
fn visit(cells: &[u8], at: usize, moves: u32, distances: &mut [u32], queue: &mut Vec<usize>) {
    if cells[at] != b'#' && distances[at] == u32::MAX {
        distances[at] = moves;
        queue.push(at);
    }
}
=======
// Mark a free cell with the move that enters it and queue it, unless the search has been there.
fn visit(cells: &[u8], at: usize, letter: u8, entered: &mut [u8], queue: &mut Vec<usize>) {
    if cells[at] != b'#' && entered[at] == 0 {
        entered[at] = letter;
        queue.push(at);
    }
}

// Follow the marks back from the last cell, and return the moves in forward order.
fn trace(entered: &[u8], width: usize) -> Vec<u8> {
    let mut route = Vec::new();
    let mut at = entered.len() - 1;
    while at > 0 {
        route.push(entered[at]);
        at = match entered[at] {
            b'U' => at + width,
            b'D' => at - width,
            b'L' => at + 1,
            _ => at - 1,
        };
    }
    route.reverse();
    route
}
>>>>>>>
<<<<<<<
        Ok(moves) => return println!("{moves}"),
=======
        Ok(route) => {
            println!("{}", route.len());
            return println!("{}", str::from_utf8(&route).unwrap());
        }
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
#include <cstdint>
#include <expected>
#include <span>
#include <vector>
=======
#include <algorithm>
#include <cstdint>
#include <expected>
#include <span>
#include <string>
#include <vector>
>>>>>>>
<<<<<<<
// Count the fewest moves from the first cell to the last. Takes fewer than 2^32 cells.
static std::expected<std::uint32_t, Bad> steps(Bytes cells, std::size_t width) {
=======
// Follow the marks back from the last cell, and return the moves in forward order.
static std::string trace(const std::vector<char> &entered, std::size_t width) {
    std::string route;
    std::size_t at = entered.size() - 1;
    while (at > 0) {
        route.push_back(entered[at]);
        switch (entered[at]) {
        case 'U':
            at += width;
            break;
        case 'D':
            at -= width;
            break;
        case 'L':
            ++at;
            break;
        default:
            --at;
        }
    }
    std::ranges::reverse(route);
    return route;
}

// Find the shortest route from the first cell to the last. It has one letter per move.
static std::expected<std::string, Bad> steps(Bytes cells, std::size_t width) {
>>>>>>>
<<<<<<<
    std::vector<std::uint32_t> distances;
    for (std::size_t i = 0; i < cells.size(); ++i) {
        distances.push_back(UINT32_MAX);
    }
    std::vector<std::size_t> queue;
    // Give a free cell its distance and queue it, unless the search has been there.
    auto visit = [&] [[gnu::always_inline]] (std::size_t at, std::uint32_t moves) {
        if (cells[at] != '#' && distances[at] == UINT32_MAX) {
            distances[at] = moves;
            queue.push_back(at);
        }
    };
    visit(0, 0);
=======
    std::vector<char> entered(cells.size());
    std::vector<std::size_t> queue;
    // Mark a free cell with the move that enters it and queue it, unless the search has been there.
    auto visit = [&] [[gnu::always_inline]] (std::size_t at, char letter) {
        if (cells[at] != '#' && entered[at] == 0) {
            entered[at] = letter;
            queue.push_back(at);
        }
    };
    // No move enters the first cell, but it needs a mark as well.
    visit(0, 1);
>>>>>>>
<<<<<<<
            return distances[at];
        }
        std::uint32_t moves = distances[at] + 1;
        std::size_t column = at % width;
        if (at >= width) {
            visit(at - width, moves);
        }
        if (at + width < cells.size()) {
            visit(at + width, moves);
        }
        if (column > 0) {
            visit(at - 1, moves);
        }
        if (column + 1 < width) {
            visit(at + 1, moves);
        }
=======
            return trace(entered, width);
        }
        std::size_t column = at % width;
        if (at >= width) {
            visit(at - width, 'U');
        }
        if (at + width < cells.size()) {
            visit(at + width, 'D');
        }
        if (column > 0) {
            visit(at - 1, 'L');
        }
        if (column + 1 < width) {
            visit(at + 1, 'R');
        }
>>>>>>>
<<<<<<<
#include <algorithm>
#include <iostream>
=======
#include <iostream>
>>>>>>>
<<<<<<<
    auto moves = steps(cells, width);
    if (moves) {
        std::cout << *moves << '\n';
        return 0;
    }
    if (moves.error().kind == Bad::NoPath) {
        std::cout << "no path, " << moves.error().reached << " cells reached\n";
    } else {
        std::cout << (moves.error().kind == Bad::Ragged ? "ragged grid\n" : "blocked\n");
    }
=======
    auto route = steps(cells, width);
    if (route) {
        std::cout << route->size() << '\n' << *route << '\n';
        return 0;
    }
    if (route.error().kind == Bad::NoPath) {
        std::cout << "no path, " << route.error().reached << " cells reached\n";
    } else {
        std::cout << (route.error().kind == Bad::Ragged ? "ragged grid\n" : "blocked\n");
    }
>>>>>>>
''',
    "go": r'''
<<<<<<<
	"io"
	"math"
	"os"
)
=======
	"io"
	"os"
	"slices"
)
>>>>>>>
<<<<<<<
// Count the fewest moves from the first cell to the last. Takes fewer than 2^32 cells.
func steps(cells []byte, width int) (uint32, error) {
	if width == 0 || len(cells) == 0 || len(cells)%width != 0 {
		return 0, Bad{kind: Ragged}
	}
	goal := len(cells) - 1
	if cells[0] == '#' || cells[goal] == '#' {
		return 0, Bad{kind: Blocked}
	}
	var distances []uint32
	for range cells {
		distances = append(distances, math.MaxUint32)
	}
	var queue []int
	// Give a free cell its distance and queue it, unless the search has been there.
	visit := func(at int, moves uint32) {
		if cells[at] != '#' && distances[at] == math.MaxUint32 {
			distances[at] = moves
			queue = append(queue, at)
		}
	}
	visit(0, 0)
=======
// Find the shortest route from the first cell to the last. It has one letter per move.
func steps(cells []byte, width int) ([]byte, error) {
	if width == 0 || len(cells) == 0 || len(cells)%width != 0 {
		return nil, Bad{kind: Ragged}
	}
	goal := len(cells) - 1
	if cells[0] == '#' || cells[goal] == '#' {
		return nil, Bad{kind: Blocked}
	}
	entered := make([]byte, len(cells))
	var queue []int
	// Mark a free cell with the move that enters it and queue it, unless the search has been there.
	visit := func(at int, letter byte) {
		if cells[at] != '#' && entered[at] == 0 {
			entered[at] = letter
			queue = append(queue, at)
		}
	}
	// No move enters the first cell, but it needs a mark as well.
	visit(0, 1)
>>>>>>>
<<<<<<<
			return distances[at], nil
		}
		moves := distances[at] + 1
		column := at % width
		if at >= width {
			visit(at-width, moves)
		}
		if at+width < len(cells) {
			visit(at+width, moves)
		}
		if column > 0 {
			visit(at-1, moves)
		}
		if column+1 < width {
			visit(at+1, moves)
		}
	}
	return 0, Bad{NoPath, len(queue)}
}
=======
			return trace(entered, width), nil
		}
		column := at % width
		if at >= width {
			visit(at-width, 'U')
		}
		if at+width < len(cells) {
			visit(at+width, 'D')
		}
		if column > 0 {
			visit(at-1, 'L')
		}
		if column+1 < width {
			visit(at+1, 'R')
		}
	}
	return nil, Bad{NoPath, len(queue)}
}

// Follow the marks back from the last cell, and return the moves in forward order.
func trace(entered []byte, width int) []byte {
	var route []byte
	for at := len(entered) - 1; at > 0; {
		route = append(route, entered[at])
		switch entered[at] {
		case 'U':
			at += width
		case 'D':
			at -= width
		case 'L':
			at++
		default:
			at--
		}
	}
	slices.Reverse(route)
	return route
}
>>>>>>>
<<<<<<<
	moves, err := steps(bytes.ReplaceAll(src, []byte("\n"), nil), len(first))
=======
	route, err := steps(bytes.ReplaceAll(src, []byte("\n"), nil), len(first))
>>>>>>>
<<<<<<<
	fmt.Println(moves)
=======
	fmt.Printf("%d\n%s\n", len(route), route)
>>>>>>>
''',
}

CASES = {
    "one row": text("...."),
    "one column": text(*"...."),
    "no moves": b".\n",
    "down before right": text("..", ".."),
    "down or right around a wall": text("...", ".#.", "..."),
    "every route through an open grid ties": text(*["....."] * 4),
    "up": text(".#...", ".#.#.", ".#.#.", "...#."),
    "left": text("...", "##.", "...", ".##", "..."),
    "up before down": text(".######", ".#...##", "...#...", "##...#.", "######."),
    "left before right": text("...##", "##.##", "#...#", "#.#.#", "#...#", "##.##", "##..."),
    "down before left": text("....", "###.", "##..", "##..", "##.#", "##.."),
    "right before a tie further on": text("....", "#...", "....", "...."),
    "the last move doesn't decide a tie": text(".#...##", "...#...", "#....#."),
    "narrow grid": text("..", "#.", "..", ".#", ".."),
    "wide row": text("." * 300),
    "tall column": text(*"." * 300),
    "other bytes are free": b".\xa3x\n#\0\r\n#\xff.\n",
    "no final newline": b".#\n..",
    "no path": text("..#", "##.", "..."),
    "blocked": text("..", ".#"),
    "ragged": text("...", ".."),
}

MOVES = {"U": (-1, 0), "D": (1, 0), "L": (0, -1), "R": (0, 1)}


def near(at):
    return {letter: (at[0] + down, at[1] + right) for letter, (down, right) in MOVES.items()}


def distances(free, start):
    """Give every cell that can be reached its distance, one whole front at a time."""
    found, front, moves = {}, {start}, 0
    while front:
        found |= dict.fromkeys(front, moves)
        front = {cell for at in front for cell in near(at).values() if cell in free and cell not in found}
        moves += 1
    return found


def model(data):
    width = len(data.split(b"\n")[0])
    cells = data.replace(b"\n", b"")
    if not width or not cells or len(cells) % width:
        return "ragged grid\n", 1
    free = {divmod(i, width) for i, c in enumerate(cells) if c != ord("#")}
    start, goal = (0, 0), divmod(len(cells) - 1, width)
    if start not in free or goal not in free:
        return "blocked\n", 1
    left = distances(free, goal)
    if start not in left:
        return f"no path, {len(distances(free, start))} cells reached\n", 1
    # The search reaches equally distant cells in the order of their routes, compared letter by
    # letter with U before D before L before R. So the route to print is the first one in that order.
    route, at = "", start
    while at != goal:
        letter, at = next((letter, cell) for letter, cell in near(at).items() if left.get(cell) == left[at] - 1)
        route += letter
    return f"{len(route)}\n{route}\n", 0


def random_case(rng):
    # Few walls leave many routes of the same length. More walls force a way up or left.
    rows = grid(rng, rng.randrange(1, 9), rng.randrange(1, 8), rng.choice([0, 0.1, 0.25, 0.35, 0.45]))
    corner = "#" if rng.random() < 0.15 else "."
    rows[0] = "." + rows[0][1:]
    rows[-1] = rows[-1][:-1] + corner
    if rng.random() < 0.15:
        i = rng.randrange(len(rows))
        rows[i] = rows[i][1:]
    return text(*rows)
