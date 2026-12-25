use crate::lexer::{Lexeme, Line, mistake_at, next_token};
use crate::model::{Cell, Formula, Mistake, Operator, Step, TextError, Token};
use crate::store::Sheet;

// How many parentheses can be open at once.
const MAX_DEPTH: usize = 50;

// A line and the token in it that comes next.
struct Reader<'a> {
    line: Line<'a>,
    next: Lexeme,
}

impl Reader<'_> {
    fn advance(&mut self) -> Result<(), TextError> {
        self.next = next_token(self.line, self.next.end)?;
        Ok(())
    }

    // Describe a mistake in the next token.
    fn wrong(&self, mistake: Mistake) -> TextError {
        mistake_at(self.line, self.next.start, mistake)
    }

    // Read a number, a cell or a sum in parentheses.
    fn value(&mut self, sheet: &mut Sheet, depth: usize) -> Result<(), TextError> {
        match self.next.token {
            Token::Number(n) => sheet.steps.push(Step::Push(n)),
            Token::Name(cell) => sheet.steps.push(Step::Load(cell)),
            Token::Open => {
                if depth == MAX_DEPTH {
                    return Err(self.wrong(Mistake::TooDeep));
                }
                self.advance()?;
                self.sum(sheet, depth + 1)?;
                if self.next.token != Token::Close {
                    return Err(self.wrong(Mistake::ExpectedClose(self.next.token)));
                }
            }
            token => return Err(self.wrong(Mistake::ExpectedValue(token))),
        }
        self.advance()
    }

    // Read a value with an optional sign. A minus sign subtracts the value from zero.
    fn factor(&mut self, sheet: &mut Sheet, depth: usize) -> Result<(), TextError> {
        let sign = self.next.token;
        if sign == Token::Minus {
            sheet.steps.push(Step::Push(0));
        }
        if let Token::Plus | Token::Minus = sign {
            self.advance()?;
        }
        self.value(sheet, depth)?;
        if sign == Token::Minus {
            sheet.steps.push(Step::Apply(Operator::Subtract));
        }
        Ok(())
    }

    // Read factors joined by * and /.
    fn product(&mut self, sheet: &mut Sheet, depth: usize) -> Result<(), TextError> {
        self.factor(sheet, depth)?;
        loop {
            let op = match self.next.token {
                Token::Star => Operator::Multiply,
                Token::Slash => Operator::Divide,
                _ => return Ok(()),
            };
            self.advance()?;
            self.factor(sheet, depth)?;
            sheet.steps.push(Step::Apply(op));
        }
    }

    // Read products joined by + and -.
    fn sum(&mut self, sheet: &mut Sheet, depth: usize) -> Result<(), TextError> {
        self.product(sheet, depth)?;
        loop {
            let op = match self.next.token {
                Token::Plus => Operator::Add,
                Token::Minus => Operator::Subtract,
                _ => return Ok(()),
            };
            self.advance()?;
            self.product(sheet, depth)?;
            sheet.steps.push(Step::Apply(op));
        }
    }

    // Read what follows the name of a cell and set the cell.
    fn define(&mut self, sheet: &mut Sheet, cell: Cell) -> Result<(), TextError> {
        if sheet.find(cell).is_some() {
            return Err(self.wrong(Mistake::AlreadySet));
        }
        self.advance()?;
        if self.next.token != Token::Equals {
            return Err(self.wrong(Mistake::ExpectedEquals(self.next.token)));
        }
        self.advance()?;
        let start = sheet.steps.len();
        self.sum(sheet, 0)?;
        if self.next.token != Token::End {
            return Err(self.wrong(Mistake::ExpectedOperator(self.next.token)));
        }
        let end = sheet.steps.len();
        sheet.set(cell, Formula { start, end });
        Ok(())
    }
}

// Read one line. A blank line changes nothing.
fn parse_line(line: Line, sheet: &mut Sheet) -> Result<(), TextError> {
    let next = next_token(line, 0)?;
    let mut reader = Reader { line, next };
    match reader.next.token {
        Token::Name(cell) => reader.define(sheet, cell),
        Token::End => Ok(()),
        token => Err(reader.wrong(Mistake::ExpectedCell(token))),
    }
}

// Read the whole text and stop at the first mistake.
pub fn parse(src: &[u8]) -> Result<Sheet, TextError> {
    let mut sheet = Sheet::new();
    for (number, text) in (1..).zip(src.split(|&c| c == b'\n')) {
        parse_line(Line { text, number }, &mut sheet)?;
    }
    Ok(sheet)
}
