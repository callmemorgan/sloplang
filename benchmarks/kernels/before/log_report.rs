enum Level {
    Info,
    Warn,
    Error,
}

enum Bad {
    BadLevel(usize),
    BadStatus(usize),
    BadDuration(usize),
    BadPath(usize),
}

struct Report {
    lines: usize,
    failed: usize,
    slowest: u32,
}

// Read a level, then step over the space after it.
fn severity(src: &[u8], at: &mut usize) -> Option<Level> {
    let rest = &src[*at..];
    if rest.starts_with(b"INFO ") {
        *at += 5;
        return Some(Level::Info);
    }
    if rest.starts_with(b"WARN ") {
        *at += 5;
        return Some(Level::Warn);
    }
    if rest.starts_with(b"ERROR ") {
        *at += 6;
        return Some(Level::Error);
    }
    None
}

// Read a number that fits in 32 bits, then step over the space after it.
fn number(src: &[u8], at: &mut usize) -> Option<u32> {
    let start = *at;
    let mut n: u64 = 0;
    while *at < src.len() && src[*at].is_ascii_digit() {
        n = n * 10 + u64::from(src[*at] - b'0');
        if n > u32::MAX.into() {
            return None;
        }
        *at += 1;
    }
    if *at == start || src.get(*at) != Some(&b' ') {
        return None;
    }
    *at += 1;
    Some(n as u32)
}

// Each line holds a level, a status, a duration and a path. The last newline is optional.
fn report(src: &[u8]) -> Result<Report, Bad> {
    let mut lines = 0;
    let mut failed = 0;
    let mut slowest = 0;
    let mut at = 0;
    while at < src.len() {
        let level = severity(src, &mut at).ok_or(Bad::BadLevel(lines))?;
        let start = at;
        let status = number(src, &mut at).ok_or(Bad::BadStatus(lines))?;
        if at - start != 4 {
            return Err(Bad::BadStatus(lines));
        }
        let duration = number(src, &mut at).ok_or(Bad::BadDuration(lines))?;
        if matches!(src.get(at), None | Some(b' ' | b'\n')) {
            return Err(Bad::BadPath(lines));
        }
        while at < src.len() && src[at] != b'\n' {
            at += 1;
        }
        at += 1;
        lines += 1;
        if matches!(level, Level::Error) || matches!(status, 500..=599) {
            failed += 1;
        }
        slowest = slowest.max(duration);
    }
    Ok(Report {
        lines,
        failed,
        slowest,
    })
}

// Program
fn main() {
    let mut src = Vec::new();
    std::io::Read::read_to_end(&mut std::io::stdin(), &mut src).unwrap();
    let (field, line) = match report(&src) {
        Ok(total) => {
            return println!("{} {} {}", total.lines, total.failed, total.slowest);
        }
        Err(Bad::BadLevel(line)) => ("level", line),
        Err(Bad::BadStatus(line)) => ("status", line),
        Err(Bad::BadDuration(line)) => ("duration", line),
        Err(Bad::BadPath(line)) => ("path", line),
    };
    println!("bad {field} on line {line}");
    std::process::exit(1);
}
