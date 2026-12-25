enum Bad {
    Empty(usize),
    BadDigit(usize),
    TooBig(usize),
}

// Extend a negative total by one digit, so the smallest value also fits.
fn extend(n: i64, digit: u8) -> Option<i64> {
    n.checked_mul(10)?.checked_sub(digit.into())
}

// Parse src[lo..hi] as a signed decimal. Errors carry a byte offset.
fn number(src: &[u8], lo: usize, hi: usize) -> Result<i64, Bad> {
    let minus = lo < hi && src[lo] == b'-';
    let start = if minus { lo + 1 } else { lo };
    if start == hi {
        return Err(Bad::Empty(lo));
    }
    let mut n: i64 = 0;
    for i in start..hi {
        let c = src[i];
        if !c.is_ascii_digit() {
            return Err(Bad::BadDigit(i));
        }
        n = extend(n, c - b'0').ok_or(Bad::TooBig(lo))?;
    }
    if minus {
        return Ok(n);
    }
    n.checked_neg().ok_or(Bad::TooBig(lo))
}

// Add one number per line. The last newline is optional.
fn sum(src: &[u8]) -> Result<i64, Bad> {
    let mut total: i64 = 0;
    let mut lo = 0;
    while lo < src.len() {
        let mut hi = lo;
        while hi < src.len() && src[hi] != b'\n' {
            hi += 1;
        }
        total = total
            .checked_add(number(src, lo, hi)?)
            .ok_or(Bad::TooBig(lo))?;
        lo = hi + 1;
    }
    Ok(total)
}

// Program
use std::io::Read;

fn main() {
    let mut src = Vec::new();
    std::io::stdin().read_to_end(&mut src).unwrap();
    match sum(&src) {
        Ok(total) => return println!("{total}"),
        Err(Bad::Empty(at)) => println!("empty number at {at}"),
        Err(Bad::BadDigit(at)) => println!("bad digit at {at}"),
        Err(Bad::TooBig(at)) => println!("too big at {at}"),
    }
    std::process::exit(1);
}
