enum Bad {
    MissingColumn(usize),
    BadNumber(usize),
    TooBig(usize),
    OpenQuote(usize),
}

#[derive(Clone, Copy, PartialEq)]
enum State {
    Start,
    Plain,
    Quoted,
    Closed,
}

// Append one decimal digit.
fn extend(n: u64, digit: u8) -> Option<u64> {
    n.checked_mul(10)?.checked_add(digit.into())
}

// Add the number from a finished field.
fn add(sum: u64, n: u64, empty: bool, row: usize) -> Result<u64, Bad> {
    if empty {
        return Err(Bad::BadNumber(row));
    }
    sum.checked_add(n).ok_or(Bad::TooBig(row))
}

// Sum one column. An error carries the row of the first mistake.
fn total(src: &[u8], column: usize) -> Result<u64, Bad> {
    let mut sum = 0;
    let mut n = 0;
    let mut empty = true;
    let mut state = State::Start;
    let mut field = 0;
    let mut row = 0;
    for &c in src {
        match (state, c) {
            (_, b',' | b'\n') if state != State::Quoted => {
                if field == column {
                    sum = add(sum, n, empty, row)?;
                    n = 0;
                    empty = true;
                }
                state = State::Start;
                if c == b',' {
                    field += 1;
                } else if field < column {
                    return Err(Bad::MissingColumn(row));
                } else {
                    field = 0;
                    row += 1;
                }
            }
            (State::Start, b'"') => state = State::Quoted,
            (State::Quoted, b'"') => state = State::Closed,
            _ => {
                if field == column {
                    if state == State::Closed || !c.is_ascii_digit() {
                        return Err(Bad::BadNumber(row));
                    }
                    n = extend(n, c - b'0').ok_or(Bad::TooBig(row))?;
                    empty = false;
                }
                if state == State::Closed && c == b'"' {
                    state = State::Quoted;
                } else if state != State::Quoted {
                    state = State::Plain;
                }
            }
        }
    }
    if state == State::Quoted {
        return Err(Bad::OpenQuote(row));
    }
    if field == 0 && state == State::Start {
        return Ok(sum);
    }
    if field < column {
        return Err(Bad::MissingColumn(row));
    }
    if field == column {
        add(sum, n, empty, row)
    } else {
        Ok(sum)
    }
}

// Program
fn main() {
    let mut src = Vec::new();
    std::io::Read::read_to_end(&mut std::io::stdin(), &mut src).unwrap();
    let mut parts = src.splitn(2, |&c| c == b'\n');
    let column = str::from_utf8(parts.next().unwrap()).unwrap();
    let (reason, row) = match total(parts.next().unwrap_or_default(), column.parse().unwrap()) {
        Ok(sum) => return println!("{sum}"),
        Err(Bad::MissingColumn(row)) => ("missing column", row),
        Err(Bad::BadNumber(row)) => ("bad number", row),
        Err(Bad::TooBig(row)) => ("too big", row),
        Err(Bad::OpenQuote(row)) => ("open quote", row),
    };
    println!("{reason} at row {row}");
    std::process::exit(1);
}
