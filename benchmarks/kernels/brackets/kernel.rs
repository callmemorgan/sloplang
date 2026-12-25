enum Bad {
    Mismatch(usize),
    TooDeep(usize),
    OpenBracket(usize),
    OpenText(usize),
}

// The top three bits of a bracket tell its pair: 1 for (), 2 for [] and 3 for {}.
fn pair(c: u8) -> u64 {
    u64::from(c >> 5)
}

// Find the quote that ends the text opened at src[start]. Skip escaped bytes.
fn closing(src: &[u8], start: usize) -> Result<usize, Bad> {
    let mut i = start + 1;
    while i < src.len() {
        match src[i] {
            b'"' => return Ok(i),
            b'\\' => i += 2,
            _ => i += 1,
        }
    }
    Err(Bad::OpenText(start))
}

// Find the greatest depth. The stack keeps two bits for each open bracket.
fn depth(src: &[u8]) -> Result<usize, Bad> {
    let mut stack: u64 = 0;
    let mut level = 0;
    let mut deepest = 0;
    let mut i = 0;
    while i < src.len() {
        let c = src[i];
        match c {
            b'"' => i = closing(src, i)?,
            b'(' | b'[' | b'{' => {
                if level == 32 {
                    return Err(Bad::TooDeep(i));
                }
                stack = stack << 2 | pair(c);
                level += 1;
                deepest = deepest.max(level);
            }
            b')' | b']' | b'}' => {
                if stack & 3 != pair(c) {
                    return Err(Bad::Mismatch(i));
                }
                stack >>= 2;
                level -= 1;
            }
            _ => {}
        }
        i += 1;
    }
    if level > 0 {
        return Err(Bad::OpenBracket(level));
    }
    Ok(deepest)
}

// Program
fn main() {
    let mut src = Vec::new();
    std::io::Read::read_to_end(&mut std::io::stdin(), &mut src).unwrap();
    match depth(&src) {
        Ok(deepest) => return println!("{deepest}"),
        Err(Bad::Mismatch(at)) => println!("mismatch at {at}"),
        Err(Bad::TooDeep(at)) => println!("too deep at {at}"),
        Err(Bad::OpenBracket(level)) => println!("{level} left open"),
        Err(Bad::OpenText(at)) => println!("open text at {at}"),
    }
    std::process::exit(1);
}
