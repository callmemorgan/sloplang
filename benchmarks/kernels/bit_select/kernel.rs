struct TooFew {
    total: u64,
}

// Count the set bits. The constants repeat the bytes 0x55, 0x33, 0x0F and 0x01.
fn ones(word: u64) -> u64 {
    let pairs = word - ((word >> 1) & 6148914691236517205);
    let fours = (pairs & 3689348814741910323) + ((pairs >> 2) & 3689348814741910323);
    let bytes = (fours + (fours >> 4)) & 1085102592571150095;
    bytes.wrapping_mul(72340172838076673) >> 56
}

// Find the position of set bit k. Both count from zero, starting at the lowest bit.
fn nth(words: &[u64], k: u64) -> Result<u64, TooFew> {
    let mut total = 0;
    for (index, &word) in words.iter().enumerate() {
        let next = total + ones(word);
        if k < next {
            let mut word = word;
            for _ in total..k {
                word &= word - 1;
            }
            return Ok(64 * index as u64 + ones(!word & (word - 1)));
        }
        total = next;
    }
    Err(TooFew { total })
}

// Program
fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let fields: Vec<u64> = text
        .split_whitespace()
        .map(|n| n.parse().unwrap())
        .collect();
    match nth(&fields[1..], fields[0]) {
        Ok(position) => println!("{position}"),
        Err(few) => {
            println!("only {} bits", few.total);
            std::process::exit(1);
        }
    }
}
