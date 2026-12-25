struct Missing {
    row: usize,
}

// Find the first position whose key is not below the wanted key.
fn locate(keys: &[u32], key: u32) -> usize {
    let mut lo = 0;
    let mut hi = keys.len();
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if keys[mid] < key {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    lo
}

// Add up the positions of all queries. Each one must be among the sorted keys.
fn join(keys: &[u32], queries: &[u32]) -> Result<usize, Missing> {
    let mut total = 0;
    for (row, &key) in queries.iter().enumerate() {
        let at = locate(keys, key);
        if keys.get(at) != Some(&key) {
            return Err(Missing { row });
        }
        total += at;
    }
    Ok(total)
}

// Program
fn numbers(line: &str) -> Vec<u32> {
    line.split_whitespace()
        .map(|n| n.parse().unwrap())
        .collect()
}

fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let (keys, queries) = text.split_once('\n').unwrap();
    match join(&numbers(keys), &numbers(queries)) {
        Ok(total) => println!("{total}"),
        Err(missing) => {
            println!("missing query {}", missing.row);
            std::process::exit(1);
        }
    }
}
