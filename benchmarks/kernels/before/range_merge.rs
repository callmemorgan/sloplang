#[derive(Clone, Copy)]
struct Interval {
    lo: u32,
    hi: u32,
}

enum Bad {
    Reversed(usize),
    Unsorted(usize),
}

// Join half-open intervals that touch or overlap. They must be sorted by lo.
fn merge(xs: &[Interval]) -> Result<Vec<Interval>, Bad> {
    let mut merged: Vec<Interval> = Vec::new();
    for (i, &x) in xs.iter().enumerate() {
        if x.lo > x.hi {
            return Err(Bad::Reversed(i));
        }
        if i > 0 && x.lo < xs[i - 1].lo {
            return Err(Bad::Unsorted(i));
        }
        match merged.last_mut() {
            Some(last) if x.lo <= last.hi => last.hi = last.hi.max(x.hi),
            _ => merged.push(x),
        }
    }
    Ok(merged)
}

// Program
fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let fields: Vec<u32> = text
        .split_whitespace()
        .map(|n| n.parse().unwrap())
        .collect();
    let xs: Vec<Interval> = fields
        .chunks(2)
        .map(|x| Interval { lo: x[0], hi: x[1] })
        .collect();
    let (reason, row) = match merge(&xs) {
        Ok(merged) => {
            for x in merged {
                println!("{} {}", x.lo, x.hi);
            }
            return;
        }
        Err(Bad::Reversed(row)) => ("reversed", row),
        Err(Bad::Unsorted(row)) => ("unsorted", row),
    };
    println!("{reason} at row {row}");
    std::process::exit(1);
}
