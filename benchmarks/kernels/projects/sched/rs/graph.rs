use crate::model::{Bad, Job, Reason};

// Find the first job with this name.
fn find(jobs: &[Job], name: &str) -> Option<usize> {
    jobs.iter().position(|job| job.name == name)
}

// Report the first job whose name an earlier job already has.
fn check_names<'a>(jobs: &[Job<'a>]) -> Result<(), Bad<'a>> {
    for (i, job) in jobs.iter().enumerate() {
        if find(jobs, job.name) != Some(i) {
            return Err(Bad(job.line, Reason::RepeatedJob(job.name)));
        }
    }
    Ok(())
}

// Turn the dependencies of one job into job numbers.
fn find_needs<'a>(jobs: &[Job<'a>], job: usize) -> Result<Vec<usize>, Bad<'a>> {
    let line = jobs[job].line;
    let mut needs = Vec::new();
    for &name in &jobs[job].after {
        let need = find(jobs, name).ok_or(Bad(line, Reason::UnknownJob(name)))?;
        if need == job {
            return Err(Bad(line, Reason::SelfDependency(name)));
        }
        needs.push(need);
    }
    Ok(needs)
}

// Check whether all of these dependencies have finished.
pub fn is_ready(needs: &[usize], finished: &[bool]) -> bool {
    needs.iter().all(|&need| finished[need])
}

// Find the first job that is part of a cycle or has to wait for one.
fn find_stuck(needs: &[Vec<usize>]) -> Option<usize> {
    let mut finished = vec![false; needs.len()];
    // Each round finishes at least one more job, unless only stuck ones are left.
    for _ in needs {
        for (i, needs) in needs.iter().enumerate() {
            if is_ready(needs, &finished) {
                finished[i] = true;
            }
        }
    }
    finished.iter().position(|&finished| !finished)
}

// Check all names and return the numbers of the jobs that each job depends on.
pub fn link_jobs<'a>(jobs: &[Job<'a>]) -> Result<Vec<Vec<usize>>, Bad<'a>> {
    check_names(jobs)?;
    let mut needs = Vec::new();
    for i in 0..jobs.len() {
        needs.push(find_needs(jobs, i)?);
    }
    match find_stuck(&needs) {
        None => Ok(needs),
        Some(job) => Err(Bad(jobs[job].line, Reason::Stuck(jobs[job].name))),
    }
}
