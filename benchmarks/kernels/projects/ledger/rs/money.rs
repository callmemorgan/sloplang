// The highest balance in cents. Multiplied by any rate, it still fits in 64 bits.
pub const MAX_BALANCE: u64 = 100_000_000_000_000;

// Read a number like 12.05 as hundredths. With up to 13 digits before the point, it always fits.
pub fn read_hundredths(field: &str) -> Option<u64> {
    let (whole, decimals) = field.split_once('.')?;
    if whole.is_empty() || whole.len() > 13 || decimals.len() != 2 {
        return None;
    }
    let mut hundredths = 0;
    for c in whole.bytes().chain(decimals.bytes()) {
        if !c.is_ascii_digit() {
            return None;
        }
        hundredths = hundredths * 10 + u64::from(c - b'0');
    }
    Some(hundredths)
}

// Work out the interest to the nearest cent. A half goes to the even cent.
pub fn interest(balance: u64, rate: u64) -> u64 {
    let product = balance * rate;
    let cents = product / 10000;
    let rest = product % 10000;
    if rest > 5000 || rest == 5000 && cents % 2 == 1 {
        cents + 1
    } else {
        cents
    }
}

// Write cents as an amount like 12.05.
pub fn show(cents: u64) -> String {
    format!("{}.{:02}", cents / 100, cents % 100)
}
