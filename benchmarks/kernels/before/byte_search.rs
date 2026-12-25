struct Hits {
    count: usize,
    first: usize,
    last: usize,
}

enum Bad {
    EmptyNeedle,
    Missing,
}

// Compare the needle with the text at one position.
fn matches(text: &[u8], needle: &[u8], at: usize) -> bool {
    needle.iter().enumerate().all(|(i, &c)| text[at + i] == c)
}

// Search from left to right. Occurrences never overlap.
fn search(text: &[u8], needle: &[u8]) -> Result<Hits, Bad> {
    if needle.is_empty() {
        return Err(Bad::EmptyNeedle);
    }
    let mut count = 0;
    let mut first = 0;
    let mut last = 0;
    let mut at = 0;
    while at + needle.len() <= text.len() {
        if matches(text, needle, at) {
            if count == 0 {
                first = at;
            }
            last = at;
            count += 1;
            at += needle.len();
        } else {
            at += 1;
        }
    }
    if count == 0 {
        return Err(Bad::Missing);
    }
    Ok(Hits { count, first, last })
}

// Program
fn main() {
    let mut src = Vec::new();
    std::io::Read::read_to_end(&mut std::io::stdin(), &mut src).unwrap();
    let mut lines = src.splitn(2, |&c| c == b'\n');
    let needle = lines.next().unwrap_or_default();
    let text = lines.next().unwrap_or_default();
    let reason = match search(text, needle) {
        Ok(hits) => return println!("{} {} {}", hits.count, hits.first, hits.last),
        Err(Bad::EmptyNeedle) => "empty needle",
        Err(Bad::Missing) => "missing",
    };
    println!("{reason}");
    std::process::exit(1);
}
