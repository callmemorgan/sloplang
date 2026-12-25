enum Bad {
    Ragged,
    Blocked,
    NoPath(usize),
}

// Count the fewest moves from the first cell to the last. Takes fewer than 2^32 cells.
fn steps(cells: &[u8], width: usize) -> Result<u32, Bad> {
    if cells.is_empty() || !cells.len().is_multiple_of(width) {
        return Err(Bad::Ragged);
    }
    let goal = cells.len() - 1;
    if cells[0] == b'#' || cells[goal] == b'#' {
        return Err(Bad::Blocked);
    }
    let mut distances = Vec::new();
    for _ in cells {
        distances.push(u32::MAX);
    }
    let mut queue = Vec::new();
    visit(cells, 0, 0, &mut distances, &mut queue);
    let mut next = 0;
    while next < queue.len() {
        let at = queue[next];
        if at == goal {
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
        next += 1;
    }
    Err(Bad::NoPath(queue.len()))
}

// Give a free cell its distance and queue it, unless the search has been there.
fn visit(cells: &[u8], at: usize, moves: u32, distances: &mut [u32], queue: &mut Vec<usize>) {
    if cells[at] != b'#' && distances[at] == u32::MAX {
        distances[at] = moves;
        queue.push(at);
    }
}

// Program
fn read(mut src: Vec<u8>) -> (Vec<u8>, usize) {
    let width = src.iter().take_while(|&&c| c != b'\n').count();
    src.retain(|&c| c != b'\n');
    (src, width)
}

fn main() {
    let mut src = Vec::new();
    std::io::Read::read_to_end(&mut std::io::stdin(), &mut src).unwrap();
    let (cells, width) = read(src);
    match steps(&cells, width) {
        Ok(moves) => return println!("{moves}"),
        Err(Bad::Ragged) => println!("ragged grid"),
        Err(Bad::Blocked) => println!("blocked"),
        Err(Bad::NoPath(reached)) => println!("no path, {reached} cells reached"),
    }
    std::process::exit(1);
}
