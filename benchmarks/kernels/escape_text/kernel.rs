struct Full {
    at: usize,
}

// Return 0 to copy a byte, u to write it as \u00XX, or the letter that follows a backslash.
fn classify(c: u8) -> u8 {
    match c {
        b'"' | b'\\' => c,
        b'\n' => b'n',
        b'\t' => b't',
        b'\r' => b'r',
        0..32 => b'u',
        _ => 0,
    }
}

// Escape text for a JSON string. The buffer never holds more than limit bytes.
fn escape(text: &[u8], buffer: &mut Vec<u8>, limit: usize) -> Result<usize, Full> {
    let digits = b"0123456789abcdef";
    buffer.clear();
    for (at, &c) in text.iter().enumerate() {
        let kind = classify(c);
        if kind == 0 {
            if buffer.len() >= limit {
                return Err(Full { at });
            }
            buffer.push(c);
        } else {
            let size = if kind == b'u' { 6 } else { 2 };
            if buffer.len() + size > limit {
                return Err(Full { at });
            }
            buffer.extend([b'\\', kind]);
            if kind == b'u' {
                buffer.extend([b'0', b'0', digits[c as usize >> 4], digits[c as usize & 15]]);
            }
        }
    }
    Ok(buffer.len())
}

// Program
use std::io::{Read, Write};

fn main() {
    let mut limit = String::new();
    std::io::stdin().read_line(&mut limit).unwrap();
    let mut text = Vec::new();
    std::io::stdin().read_to_end(&mut text).unwrap();
    let mut buffer = Vec::new();
    if let Err(full) = escape(&text, &mut buffer, limit.trim().parse().unwrap()) {
        println!("full at {}", full.at);
        std::process::exit(1);
    }
    buffer.push(b'\n');
    std::io::stdout().write_all(&buffer).unwrap();
}
