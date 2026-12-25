mod eval;
mod lexer;
mod model;
mod parser;
mod show;
mod store;

use std::io::Read;
use std::process::ExitCode;

fn main() -> ExitCode {
    let mut src = Vec::new();
    std::io::stdin()
        .read_to_end(&mut src)
        .expect("stdin is readable");
    let sheet = match parser::parse(&src) {
        Ok(sheet) => sheet,
        Err(error) => {
            println!("{error}");
            return ExitCode::FAILURE;
        }
    };
    match eval::evaluate(&sheet) {
        Ok(entries) => show::show_entries(&entries),
        Err(error) => {
            println!("{error}");
            return ExitCode::FAILURE;
        }
    }
    ExitCode::SUCCESS
}
