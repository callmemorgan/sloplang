use crate::graph::is_ready;
use crate::model::{Project, Run};

// What every worker and every job is doing. A busy worker has a run.
struct State {
    workers: Vec<Option<Run>>,
    started: Vec<bool>,
    finished: Vec<bool>,
}

// Make a state in which every worker is free and no job has started.
fn idle(project: &Project) -> State {
    State {
        workers: vec![None; project.workers],
        started: vec![false; project.jobs.len()],
        finished: vec![false; project.jobs.len()],
    }
}

// Find the free worker with the lowest number.
fn find_worker(workers: &[Option<Run>]) -> Option<usize> {
    workers.iter().position(Option::is_none)
}

// Start the ready jobs in the order of the file until no worker is free.
fn start_jobs(
    project: &Project,
    needs: &[Vec<usize>],
    now: u32,
    state: &mut State,
    runs: &mut Vec<Run>,
) {
    for (i, job) in project.jobs.iter().enumerate() {
        if state.started[i] || !is_ready(&needs[i], &state.finished) {
            continue;
        }
        let Some(worker) = find_worker(&state.workers) else {
            return;
        };
        let run = Run {
            job: i,
            worker,
            start: now,
            end: now + job.minutes,
        };
        state.workers[worker] = Some(run);
        state.started[i] = true;
        runs.push(run);
    }
}

// Find the earliest end of the running jobs. There has to be one.
fn next_end(workers: &[Option<Run>]) -> u32 {
    let ends = workers.iter().flatten().map(|run| run.end);
    ends.min().expect("a job is running")
}

// Finish the jobs that end now and free their workers. Return the number of these jobs.
fn finish_jobs(now: u32, state: &mut State) -> usize {
    let mut count = 0;
    for worker in &mut state.workers {
        if let Some(run) = *worker
            && run.end == now
        {
            state.finished[run.job] = true;
            *worker = None;
            count += 1;
        }
    }
    count
}

// Go through the clock from one end to the next. Return the runs in the order of their starts.
pub fn plan(project: &Project, needs: &[Vec<usize>]) -> Vec<Run> {
    let mut runs = Vec::new();
    let mut state = idle(project);
    let mut now = project.start;
    let mut left = project.jobs.len();
    while left > 0 {
        start_jobs(project, needs, now, &mut state, &mut runs);
        now = next_end(&state.workers);
        left -= finish_jobs(now, &mut state);
    }
    runs
}
