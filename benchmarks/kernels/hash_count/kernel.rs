// A slot is empty while its count is 0.
#[derive(Clone)]
struct Slot {
    key: u32,
    count: usize,
}

struct Summary {
    distinct: usize,
    most: usize,
}

struct Full {
    row: usize,
}

// Find a key or the empty slot where it belongs, unless the table is full.
fn probe(slots: &[Slot], key: u32) -> Option<usize> {
    let start = (key.wrapping_mul(2654435769) >> 16) as usize;
    for step in 0..slots.len() {
        let at = (start + step) & (slots.len() - 1);
        let slot = &slots[at];
        if slot.count == 0 || slot.key == key {
            return Some(at);
        }
    }
    None
}

// Count each key. The length of the table must be a power of two.
fn tally(keys: &[u32], slots: &mut [Slot]) -> Result<Summary, Full> {
    slots.fill(Slot { key: 0, count: 0 });
    let mut distinct = 0;
    let mut most = 0;
    for (row, &key) in keys.iter().enumerate() {
        let at = probe(slots, key).ok_or(Full { row })?;
        let count = slots[at].count + 1;
        slots[at] = Slot { key, count };
        if count == 1 {
            distinct += 1;
        }
        most = most.max(count);
    }
    Ok(Summary { distinct, most })
}

// Program
fn numbers(text: &str) -> Vec<u32> {
    text.split_whitespace()
        .map(|n| n.parse().unwrap())
        .collect()
}

fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let mut slots = vec![Slot { key: 0, count: 0 }; 1024];
    match tally(&numbers(&text), &mut slots) {
        Ok(summary) => println!("{} {}", summary.distinct, summary.most),
        Err(full) => {
            println!("table full at key {}", full.row);
            std::process::exit(1);
        }
    }
}
