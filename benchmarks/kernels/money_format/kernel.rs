struct TooWide {
    row: usize,
}

// Count the characters of an amount. Every three digits add a comma or the point.
fn measure(cents: i64) -> usize {
    let mut digits = 3;
    let mut rest = cents / 1000;
    while rest != 0 {
        digits += 1;
        rest /= 10;
    }
    digits + digits / 3 + usize::from(cents < 0)
}

// Append one amount, such as -1,234,567.05.
fn put(buffer: &mut Vec<u8>, cents: i64) {
    let mut n = cents.unsigned_abs();
    if cents < 0 {
        buffer.push(b'-');
    }
    let mut digits = 3;
    let mut place = 100;
    while place <= n / 10 {
        digits += 1;
        place *= 10;
    }
    while digits > 0 {
        digits -= 1;
        buffer.push(b'0' + (n / place) as u8);
        if digits == 2 {
            buffer.push(b'.');
        } else if digits % 3 == 2 {
            buffer.push(b',');
        }
        n %= place;
        place /= 10;
    }
}

// Write one right-aligned line per amount, padded with spaces to the width.
fn format(amounts: &[i64], buffer: &mut Vec<u8>, width: usize) -> Result<(), TooWide> {
    buffer.clear();
    for (row, &cents) in amounts.iter().enumerate() {
        let size = measure(cents);
        if size > width {
            return Err(TooWide { row });
        }
        buffer.resize(buffer.len() + width - size, b' ');
        put(buffer, cents);
        buffer.push(b'\n');
    }
    Ok(())
}

// Program
use std::io::Write;

fn read(text: &str) -> Vec<i64> {
    text.split_whitespace()
        .map(|n| n.parse().unwrap())
        .collect()
}

fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let mut buffer = Vec::new();
    if let Err(wide) = format(&read(&text), &mut buffer, 16) {
        println!("too wide at row {}", wide.row);
        std::process::exit(1);
    }
    std::io::stdout().write_all(&buffer).unwrap();
}
