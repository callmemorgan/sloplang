enum Bad {
    Truncated(usize),
    TooLong(usize),
}

// Read one number, low seven bits first, and move past it.
fn decode(src: &[u8], at: &mut usize) -> Result<u64, Bad> {
    let start = *at;
    let mut value = 0;
    let mut shift = 0;
    while let Some(&b) = src.get(*at) {
        *at += 1;
        if shift == 63 && b > 1 {
            return Err(Bad::TooLong(start));
        }
        value |= u64::from(b & 127) << shift;
        if b < 128 {
            return Ok(value);
        }
        shift += 7;
    }
    Err(Bad::Truncated(start))
}

// Add every number. The total wraps at 64 bits.
fn sum(src: &[u8]) -> Result<u64, Bad> {
    let mut total: u64 = 0;
    let mut at = 0;
    while at < src.len() {
        total = total.wrapping_add(decode(src, &mut at)?);
    }
    Ok(total)
}

// Program
fn main() {
    let mut src = Vec::new();
    std::io::Read::read_to_end(&mut std::io::stdin(), &mut src).unwrap();
    let (reason, at) = match sum(&src) {
        Ok(total) => return println!("{total}"),
        Err(Bad::Truncated(at)) => ("truncated", at),
        Err(Bad::TooLong(at)) => ("too long", at),
    };
    println!("{reason} at {at}");
    std::process::exit(1);
}
