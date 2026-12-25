enum Bad {
    Invalid(usize),
    Truncated(usize),
}

#[derive(Default)]
struct Rest {
    need: usize,
    lo: u8,
    hi: u8,
}

// Tell how many bytes follow a lead byte, and which values the next one may have.
fn lead(c: u8, at: usize) -> Result<Rest, Bad> {
    let need = match c {
        194..=223 => 1,
        224..=239 => 2,
        240..=244 => 3,
        _ => return Err(Bad::Invalid(at)),
    };
    let lo = match c {
        224 => 160,
        240 => 144,
        _ => 128,
    };
    let hi = match c {
        237 => 159,
        244 => 143,
        _ => 191,
    };
    Ok(Rest { need, lo, hi })
}

// Count Unicode scalar values. An error tells where the bad sequence starts.
fn count(src: &[u8]) -> Result<usize, Bad> {
    let mut rest = Rest::default();
    let mut start = 0;
    let mut total = 0;
    for (i, &c) in src.iter().enumerate() {
        if rest.need > 0 {
            if c < rest.lo || c > rest.hi {
                return Err(Bad::Invalid(start));
            }
            rest.need -= 1;
            rest.lo = 128;
            rest.hi = 191;
        } else if !c.is_ascii() {
            rest = lead(c, i)?;
            start = i;
        }
        if rest.need == 0 {
            total += 1;
        }
    }
    if rest.need > 0 {
        return Err(Bad::Truncated(start));
    }
    Ok(total)
}

// Program
fn main() {
    let mut src = Vec::new();
    std::io::Read::read_to_end(&mut std::io::stdin(), &mut src).unwrap();
    let (reason, at) = match count(&src) {
        Ok(total) => return println!("{total}"),
        Err(Bad::Invalid(at)) => ("invalid", at),
        Err(Bad::Truncated(at)) => ("truncated", at),
    };
    println!("{reason} at {at}");
    std::process::exit(1);
}
