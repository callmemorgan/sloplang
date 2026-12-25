enum Token {
    Name,
    Number,
    Text,
    Symbol,
    End,
}

enum Bad {
    BadByte(usize),
    OpenText(usize),
}

#[derive(Default)]
struct Counts {
    names: usize,
    numbers: usize,
    texts: usize,
    marks: usize,
}

// Check whether a name can contain this byte. Names cannot start with a digit.
fn word(c: u8) -> bool {
    c.is_ascii_alphanumeric() || c == b'_'
}

// Skip blanks and comments. Then move past one token and return its kind.
fn next(src: &[u8], at: &mut usize) -> Result<Token, Bad> {
    while let Some(&c) = src.get(*at) {
        let start = *at;
        *at += 1;
        match c {
            b' ' | b'\t' | b'\n' | b'\r' => {}
            b'/' if src.get(*at) == Some(&b'/') => {
                while *at < src.len() && src[*at] != b'\n' {
                    *at += 1;
                }
            }
            b'0'..=b'9' => {
                while *at < src.len() && src[*at].is_ascii_digit() {
                    *at += 1;
                }
                return Ok(Token::Number);
            }
            _ if word(c) => {
                while *at < src.len() && word(src[*at]) {
                    *at += 1;
                }
                return Ok(Token::Name);
            }
            b'"' => {
                while *at < src.len() && src[*at] != b'"' {
                    *at += if src[*at] == b'\\' { 2 } else { 1 };
                }
                if *at >= src.len() {
                    return Err(Bad::OpenText(start));
                }
                *at += 1;
                return Ok(Token::Text);
            }
            b'!' | b'&' | b'('..=b'/' | b':'..=b'>' | b'[' | b']' | b'{'..=b'}' => {
                return Ok(Token::Symbol);
            }
            _ => return Err(Bad::BadByte(start)),
        }
    }
    Ok(Token::End)
}

// Count the tokens of each kind until the input ends.
fn scan(src: &[u8]) -> Result<Counts, Bad> {
    let mut at = 0;
    let mut counts = Counts::default();
    loop {
        match next(src, &mut at)? {
            Token::Name => counts.names += 1,
            Token::Number => counts.numbers += 1,
            Token::Text => counts.texts += 1,
            Token::Symbol => counts.marks += 1,
            Token::End => return Ok(counts),
        }
    }
}

// Program
fn main() {
    let mut src = Vec::new();
    std::io::Read::read_to_end(&mut std::io::stdin(), &mut src).unwrap();
    let (reason, at) = match scan(&src) {
        Ok(counts) => {
            println!(
                "{} {} {} {}",
                counts.names, counts.numbers, counts.texts, counts.marks
            );
            return;
        }
        Err(Bad::BadByte(at)) => ("bad byte", at),
        Err(Bad::OpenText(at)) => ("open text", at),
    };
    println!("{reason} at {at}");
    std::process::exit(1);
}
