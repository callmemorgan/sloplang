use crate::model::{Cell, CellError, Entry, Failure, Mistake, TextError, Token};
use std::fmt::{Display, Formatter, Result};

impl Display for Cell {
    fn fmt(&self, f: &mut Formatter) -> Result {
        write!(f, "{}{}", char::from(self.column), self.row)
    }
}

impl Display for Token {
    fn fmt(&self, f: &mut Formatter) -> Result {
        match self {
            Token::Number(n) => write!(f, "{n}"),
            Token::Name(cell) => write!(f, "{cell}"),
            Token::Plus => write!(f, "+"),
            Token::Minus => write!(f, "-"),
            Token::Star => write!(f, "*"),
            Token::Slash => write!(f, "/"),
            Token::Open => write!(f, "("),
            Token::Close => write!(f, ")"),
            Token::Equals => write!(f, "="),
            Token::End => write!(f, "the end"),
        }
    }
}

impl Display for Mistake {
    fn fmt(&self, f: &mut Formatter) -> Result {
        match self {
            Mistake::UnknownCharacter => write!(f, "unknown character"),
            Mistake::NoSuchCell => write!(f, "no such cell"),
            Mistake::NumberTooBig => write!(f, "number too big"),
            Mistake::AlreadySet => write!(f, "cell already set"),
            Mistake::TooDeep => write!(f, "nesting too deep"),
            Mistake::ExpectedCell(token) => write!(f, "expected a cell but found {token}"),
            Mistake::ExpectedEquals(token) => write!(f, "expected = but found {token}"),
            Mistake::ExpectedValue(token) => write!(f, "expected a value but found {token}"),
            Mistake::ExpectedOperator(token) => write!(f, "expected an operator but found {token}"),
            Mistake::ExpectedClose(token) => write!(f, "expected ) but found {token}"),
        }
    }
}

impl Display for TextError {
    fn fmt(&self, f: &mut Formatter) -> Result {
        write!(
            f,
            "line {}: {} at column {}",
            self.line, self.mistake, self.column
        )
    }
}

impl Display for Failure {
    fn fmt(&self, f: &mut Formatter) -> Result {
        match self {
            Failure::DependsOnItself => write!(f, "depends on itself"),
            Failure::DivisionByZero => write!(f, "division by zero"),
            Failure::ResultTooBig => write!(f, "number too big"),
        }
    }
}

impl Display for CellError {
    fn fmt(&self, f: &mut Formatter) -> Result {
        write!(f, "{}: {}", self.cell, self.failure)
    }
}

pub fn show_entries(entries: &[Entry]) {
    for entry in entries {
        println!("{} = {}", entry.cell, entry.value);
    }
}
