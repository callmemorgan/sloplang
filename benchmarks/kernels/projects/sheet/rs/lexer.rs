use crate::model::{COLUMNS, Cell, Mistake, ROWS, TextError, Token};

// One line of the text without its newline.
#[derive(Clone, Copy)]
pub struct Line<'a> {
    pub text: &'a [u8],
    pub number: usize,
}

// A token and its place in the line. The end is the byte after it.
pub struct Lexeme {
    pub token: Token,
    pub start: usize,
    pub end: usize,
}

// Describe a mistake in the token that starts here.
pub fn mistake_at(line: Line, start: usize, mistake: Mistake) -> TextError {
    TextError {
        line: line.number,
        column: start + 1,
        mistake,
    }
}

fn read_number(line: Line, start: usize) -> Result<Lexeme, TextError> {
    let mut n: i64 = 0;
    let mut end = start;
    while end < line.text.len() && line.text[end].is_ascii_digit() {
        n = n
            .checked_mul(10)
            .and_then(|n| n.checked_add((line.text[end] - b'0').into()))
            .ok_or_else(|| mistake_at(line, start, Mistake::NumberTooBig))?;
        end += 1;
    }
    Ok(Lexeme {
        token: Token::Number(n),
        start,
        end,
    })
}

// Read a capital letter and all digits after it. A row can't start with a zero.
fn read_cell(line: Line, start: usize) -> Result<Lexeme, TextError> {
    let column = line.text[start];
    let mut row = 0;
    let mut end = start + 1;
    while end < line.text.len() && line.text[end].is_ascii_digit() {
        row = row * 10 + usize::from(line.text[end] - b'0');
        if row == 0 || row > ROWS {
            return Err(mistake_at(line, start, Mistake::NoSuchCell));
        }
        end += 1;
    }
    if row == 0 || usize::from(column - b'A') >= COLUMNS {
        return Err(mistake_at(line, start, Mistake::NoSuchCell));
    }
    Ok(Lexeme {
        token: Token::Name(Cell { column, row }),
        start,
        end,
    })
}

fn symbol(c: u8) -> Option<Token> {
    match c {
        b'+' => Some(Token::Plus),
        b'-' => Some(Token::Minus),
        b'*' => Some(Token::Star),
        b'/' => Some(Token::Slash),
        b'(' => Some(Token::Open),
        b')' => Some(Token::Close),
        b'=' => Some(Token::Equals),
        _ => None,
    }
}

// Skip spaces and read one token.
pub fn next_token(line: Line, from: usize) -> Result<Lexeme, TextError> {
    let mut start = from;
    while line.text.get(start) == Some(&b' ') {
        start += 1;
    }
    let Some(&c) = line.text.get(start) else {
        return Ok(Lexeme {
            token: Token::End,
            start,
            end: start,
        });
    };
    match c {
        b'0'..=b'9' => read_number(line, start),
        b'A'..=b'Z' => read_cell(line, start),
        _ => match symbol(c) {
            Some(token) => Ok(Lexeme {
                token,
                start,
                end: start + 1,
            }),
            None => Err(mistake_at(line, start, Mistake::UnknownCharacter)),
        },
    }
}
