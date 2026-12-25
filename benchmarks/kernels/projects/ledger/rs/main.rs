mod book;
mod model;
mod money;
mod parse;
mod report;

use std::fmt;
use std::io::{self, Read};
use std::process::ExitCode;

use model::{Book, Failure, Reason};
use parse::read_operation;
use report::print_report;

// Put a reason into words.
impl fmt::Display for Reason<'_> {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        match self {
            Reason::UnknownOperation => write!(f, "unknown operation"),
            Reason::WrongFieldCount => write!(f, "wrong number of fields"),
            Reason::BadName => write!(f, "bad name"),
            Reason::BadAmount => write!(f, "bad amount"),
            Reason::BadPercentage => write!(f, "bad percentage"),
            Reason::NameUsed(name) => write!(f, "name already used: {name}"),
            Reason::TooManyAccounts => write!(f, "too many accounts"),
            Reason::UnknownAccount(name) => write!(f, "unknown account: {name}"),
            Reason::ClosedAccount(name) => write!(f, "closed account: {name}"),
            Reason::SameAccount => write!(f, "transfer to the same account"),
            Reason::NotEnoughMoney(name) => write!(f, "not enough money: {name}"),
            Reason::OverLimit(name) => write!(f, "balance over the limit: {name}"),
            Reason::NotEmpty(name) => write!(f, "balance is not zero: {name}"),
        }
    }
}

// Carry out one line. Empty lines and comments do nothing.
fn run_line<'a>(book: &mut Book<'a>, line: &'a str) -> Result<(), Reason<'a>> {
    if line.is_empty() || line.starts_with('#') {
        return Ok(());
    }
    book.apply(read_operation(line)?)
}

// Carry out all lines in order. Stop at the first one that fails.
fn run(src: &str) -> Result<Book<'_>, Failure<'_>> {
    let mut book = Book::default();
    for (line, text) in (1..).zip(src.split('\n')) {
        run_line(&mut book, text).map_err(|reason| Failure { line, reason })?;
    }
    Ok(book)
}

fn main() -> ExitCode {
    let mut input = Vec::new();
    io::stdin()
        .read_to_end(&mut input)
        .expect("stdin can be read");
    match run(&String::from_utf8_lossy(&input)) {
        Ok(book) => {
            print_report(&book);
            ExitCode::SUCCESS
        }
        Err(failure) => {
            println!("line {}: {}", failure.line, failure.reason);
            ExitCode::FAILURE
        }
    }
}
