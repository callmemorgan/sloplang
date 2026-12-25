// A job waits until all the jobs named in after have finished.
pub struct Job<'a> {
    pub line: usize,
    pub name: &'a str,
    pub minutes: u32,
    pub after: Vec<&'a str>,
}

// Everything from the file. Times are minutes since the first midnight.
pub struct Project<'a> {
    pub start: u32,
    pub workers: usize,
    pub jobs: Vec<Job<'a>>,
}

// One job on one worker. Jobs and workers count from 0.
#[derive(Clone, Copy)]
pub struct Run {
    pub job: usize,
    pub worker: usize,
    pub start: u32,
    pub end: u32,
}

// What is wrong with a line. The last four come with a job name.
pub enum Reason<'a> {
    UnknownEntry,
    LateSetting,
    RepeatedSetting,
    BadStart,
    BadWorkers,
    TooManyJobs,
    BadJob,
    BadName,
    BadDuration,
    TooManyDependencies,
    BadDependency,
    RepeatedJob(&'a str),
    UnknownJob(&'a str),
    SelfDependency(&'a str),
    Stuck(&'a str),
}

// A line, counted from 1, and what is wrong with it.
pub struct Bad<'a>(pub usize, pub Reason<'a>);
