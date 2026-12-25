mod clock;
mod graph;
mod model;
mod plan;
mod reader;
mod report;

use graph::link_jobs;
use model::{Bad, Reason};
use plan::plan;
use reader::read_project;
use report::report;
use std::io::Read;
use std::process::ExitCode;

// Say what is wrong.
fn explain(reason: Reason) {
    match reason {
        Reason::UnknownEntry => println!("expected start, workers or job"),
        Reason::LateSetting => println!("settings must come before the first job"),
        Reason::RepeatedSetting => println!("repeated setting"),
        Reason::BadStart => println!("expected start H:MM"),
        Reason::BadWorkers => println!("expected workers N, with N from 1 to 9"),
        Reason::TooManyJobs => println!("more than 200 jobs"),
        Reason::BadJob => {
            println!("expected job NAME DURATION or job NAME DURATION after NAMES")
        }
        Reason::BadName => println!("bad job name"),
        Reason::BadDuration => println!("bad duration"),
        Reason::TooManyDependencies => println!("more than 10 dependencies"),
        Reason::BadDependency => println!("bad dependency name"),
        Reason::RepeatedJob(name) => println!("repeated job {name}"),
        Reason::UnknownJob(name) => println!("unknown job {name}"),
        Reason::SelfDependency(name) => println!("job {name} depends on itself"),
        Reason::Stuck(name) => println!("job {name} can never start"),
    }
}

// Read, check, plan and print. Nothing is printed before the whole file is fine.
fn run(src: &str) -> Result<(), Bad<'_>> {
    let project = read_project(src)?;
    let needs = link_jobs(&project.jobs)?;
    let runs = plan(&project, &needs);
    report(&project, &runs);
    Ok(())
}

fn main() -> ExitCode {
    let mut src = Vec::new();
    std::io::stdin().read_to_end(&mut src).unwrap();
    match run(&String::from_utf8_lossy(&src)) {
        Ok(()) => ExitCode::SUCCESS,
        Err(Bad(line, reason)) => {
            print!("line {line}: ");
            explain(reason);
            ExitCode::FAILURE
        }
    }
}
