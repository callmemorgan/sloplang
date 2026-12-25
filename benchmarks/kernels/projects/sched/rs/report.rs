use crate::clock::{show_duration, show_time};
use crate::model::{Project, Run};

// Print a line for each run. Then print the end of the last one and the sum of all durations.
pub fn report(project: &Project, runs: &[Run]) {
    let mut end = project.start;
    let mut work = 0;
    for run in runs {
        println!(
            "{} to {} on worker {}: {}",
            show_time(run.start),
            show_time(run.end),
            run.worker + 1,
            project.jobs[run.job].name
        );
        end = end.max(run.end);
        work += run.end - run.start;
    }
    println!(
        "done at {} after {} of work",
        show_time(end),
        show_duration(work)
    );
}
