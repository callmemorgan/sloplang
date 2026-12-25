use crate::clock::{read_duration, read_time};
use crate::model::{Bad, Job, Project, Reason};

// Settings come before the first job, and each one comes only once.
fn check_setting(line: usize, jobs: usize, repeated: bool) -> Result<(), Bad<'static>> {
    if jobs > 0 {
        return Err(Bad(line, Reason::LateSetting));
    }
    if repeated {
        return Err(Bad(line, Reason::RepeatedSetting));
    }
    Ok(())
}

// Read a line such as start 8:30.
fn read_start(line: usize, fields: &[&str]) -> Result<u32, Bad<'static>> {
    if fields.len() != 2 {
        return Err(Bad(line, Reason::BadStart));
    }
    read_time(fields[1]).ok_or(Bad(line, Reason::BadStart))
}

// Read a line such as workers 3. The number is a single digit.
fn read_workers(line: usize, fields: &[&str]) -> Result<usize, Bad<'static>> {
    if fields.len() != 2 {
        return Err(Bad(line, Reason::BadWorkers));
    }
    match fields[1].as_bytes() {
        [digit @ b'1'..=b'9'] => Ok(usize::from(digit - b'0')),
        _ => Err(Bad(line, Reason::BadWorkers)),
    }
}

// Check that a job name has 1 to 12 lowercase letters.
fn is_name(text: &str) -> bool {
    text.bytes().all(|c| c.is_ascii_lowercase()) && !text.is_empty() && text.len() <= 12
}

// Read the list of names at the end of a job line. It can be missing.
fn read_names<'a>(line: usize, fields: &[&'a str]) -> Result<Vec<&'a str>, Bad<'a>> {
    if fields.len() == 3 {
        return Ok(Vec::new());
    }
    let names: Vec<&str> = fields[4].split(',').collect();
    if names.len() > 10 {
        return Err(Bad(line, Reason::TooManyDependencies));
    }
    if !names.iter().all(|name| is_name(name)) {
        return Err(Bad(line, Reason::BadDependency));
    }
    Ok(names)
}

// Read a line such as job test 20m after build,docs.
fn read_job<'a>(line: usize, fields: &[&'a str]) -> Result<Job<'a>, Bad<'a>> {
    if fields.len() != 3 && (fields.len() != 5 || fields[3] != "after") {
        return Err(Bad(line, Reason::BadJob));
    }
    let name = fields[1];
    if !is_name(name) {
        return Err(Bad(line, Reason::BadName));
    }
    let minutes = read_duration(fields[2]).ok_or(Bad(line, Reason::BadDuration))?;
    let after = read_names(line, fields)?;
    Ok(Job {
        line,
        name,
        minutes,
        after,
    })
}

// Read the whole file. The first bad line stops the reader.
pub fn read_project(src: &str) -> Result<Project<'_>, Bad<'_>> {
    let mut start = None;
    let mut workers = None;
    let mut jobs = Vec::new();
    for (i, text) in src.split('\n').enumerate() {
        let line = i + 1;
        if text.is_empty() || text.starts_with('#') {
            continue;
        }
        let fields: Vec<&str> = text.split(' ').collect();
        match fields[0] {
            "start" => {
                check_setting(line, jobs.len(), start.is_some())?;
                start = Some(read_start(line, &fields)?);
            }
            "workers" => {
                check_setting(line, jobs.len(), workers.is_some())?;
                workers = Some(read_workers(line, &fields)?);
            }
            "job" => {
                if jobs.len() == 200 {
                    return Err(Bad(line, Reason::TooManyJobs));
                }
                jobs.push(read_job(line, &fields)?);
            }
            _ => return Err(Bad(line, Reason::UnknownEntry)),
        }
    }
    Ok(Project {
        start: start.unwrap_or(0),
        workers: workers.unwrap_or(1),
        jobs,
    })
}
