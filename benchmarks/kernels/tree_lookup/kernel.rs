enum Kind {
    Missing,
    BadLink,
}

struct Bad {
    kind: Kind,
    row: usize,
}

// Links are one-based positions, and 0 means there is no child.
struct Node {
    key: u32,
    value: u32,
    left: u32,
    right: u32,
}

// Walk down from node 1. Visiting more nodes than there are means a cycle.
fn lookup(nodes: &[Node], key: u32) -> Result<u32, Kind> {
    let mut at = if nodes.is_empty() { 0 } else { 1 };
    let mut visits = 0;
    while at != 0 {
        if at > nodes.len() || visits == nodes.len() {
            return Err(Kind::BadLink);
        }
        let node = &nodes[at - 1];
        if key == node.key {
            return Ok(node.value);
        }
        at = if key < node.key {
            node.left as usize
        } else {
            node.right as usize
        };
        visits += 1;
    }
    Err(Kind::Missing)
}

// Add up the values of all queries. The total wraps at 32 bits.
fn total(nodes: &[Node], queries: &[u32]) -> Result<u32, Bad> {
    let mut sum: u32 = 0;
    for (row, &key) in queries.iter().enumerate() {
        let value = lookup(nodes, key).map_err(|kind| Bad { kind, row })?;
        sum = sum.wrapping_add(value);
    }
    Ok(sum)
}

// Program
fn read(text: &str) -> (Vec<Node>, Vec<u32>) {
    let mut fields = text.split_whitespace().map(|n| n.parse().unwrap());
    let mut next = || fields.next().unwrap();
    let nodes = (0..next())
        .map(|_| Node {
            key: next(),
            value: next(),
            left: next(),
            right: next(),
        })
        .collect();
    (nodes, fields.collect())
}

fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let (nodes, queries) = read(&text);
    match total(&nodes, &queries) {
        Ok(sum) => println!("{sum}"),
        Err(bad) => {
            let reason = match bad.kind {
                Kind::Missing => "missing",
                Kind::BadLink => "bad link in",
            };
            println!("{reason} query {}", bad.row);
            std::process::exit(1);
        }
    }
}
