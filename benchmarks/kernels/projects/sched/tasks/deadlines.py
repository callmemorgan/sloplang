"""Give jobs deadlines, pass them back along the dependencies and start the most urgent job first."""

from functools import cache
from math import inf

from ..cases import TIME, check, clock, length, read, schedule

TASK = """
A job line may now end with a deadline, `by H:MM`, with or without `after` and its names before it. It means the first H:MM from the start time on. With `start 22:00`, `by 22:00` is the start itself and `by 6:00` is on day 2. A time that a start line wouldn't accept is the error `bad deadline`, the last check while reading that line. The `expected job ...` error now reads `expected job NAME DURATION [after NAMES] [by H:MM]`.

The effective deadline of a job is the earliest of its own deadline and, for each job that depends on it, that job's effective deadline minus that job's duration. So a deadline reaches back over any number of steps, even to before the start time or 0:00 on day 1. Whenever a worker is free, the ready job with the earliest effective deadline starts. Jobs without one come last. In a tie, the first in the file wins.

A job that ends after its own deadline is late. Its line says by how much, formatted like the total work, as in `9:00 to 10:05 on worker 1: build, 35m late`. If any jobs are late, the last line ends with their number, as in `done at 10:05 after 1h05m of work, 1 late`, and the exit status is 2.
"""

SOLUTION = {
    "slop": r'''
=== main.slop
<<<<<<<
  BadJob => print_line("expected job NAME DURATION or job NAME DURATION after NAMES"),
=======
  BadJob => print_line("expected job NAME DURATION [after NAMES] [by H:MM]"),
>>>>>>>
<<<<<<<
  BadDependency => print_line("bad dependency name"),
=======
  BadDependency => print_line("bad dependency name"),
  BadDeadline => print_line("bad deadline"),
>>>>>>>
<<<<<<<
// Read, check, plan and print. Nothing is printed before the whole file is fine.
fn run(src:Bytes)->Result[Unit,Bad] = {
=======
// Read, check, plan and print, but only if the whole file is fine. Return the number of late jobs.
fn run(src:Bytes)->Result[usize,Bad] = {
>>>>>>>
<<<<<<<
  report(project,runs)
  Ok()
=======
  Ok(report(project,runs))
>>>>>>>
<<<<<<<
  Ok => 0,
=======
  Ok(late) => if late>0 then 2 else 0,
>>>>>>>
=== model.slop
<<<<<<<
// A job waits until all the jobs named in after have finished.
pub type Job = {line:usize,name:Bytes,minutes:usize,after:Vec[Bytes]}
=======
use std.option.{Option}

// A job waits until all the jobs named in after have finished. It should end by its deadline.
pub type Job = {line:usize,name:Bytes,minutes:usize,after:Vec[Bytes],deadline:Option[usize]}
>>>>>>>
<<<<<<<
  | BadName | BadDuration | TooManyDependencies | BadDependency | RepeatedJob(Bytes)
=======
  | BadName | BadDuration | TooManyDependencies | BadDependency | BadDeadline | RepeatedJob(Bytes)
>>>>>>>
=== plan.slop
<<<<<<<
use model.{Project,Run}
use std.option.{Option}
=======
use model.{Job,Project,Run}
use std.option.{Option,map}
>>>>>>>
<<<<<<<
// Find the free worker with the lowest number.
fn find_worker(in workers:Vec[Option[Run]])->Option[usize] = {
  for i in 0..workers.len {
    if workers[i]==None { return Some(i) }
  }
  None
}

// Start the ready jobs in the order of the file until no worker is free.
fn start_jobs(in project:Project,in needs:Vec[Vec[usize]],now:usize,mut state:State,mut runs:Vec[Run])->Unit = {
  for i in 0..project.jobs.len {
    if state.started[i] || !is_ready(needs[i],state.finished) { continue }
    match find_worker(state.workers) {
      None => { return () },
      Some(worker) => {
        let run=Run(i,worker,now,now+project.jobs[i].minutes)
        state.workers.set(worker,Some(run))
        state.started.set(i,true)
=======
// Check whether the first deadline is earlier. A missing one is later than all others.
fn is_earlier(a b:Option[i64])->Bool = match a {
  None => false,
  Some(x) => match b {
    None => true,
    Some(y) => x<y
  }
}

// Find the effective deadlines. They leave time for all jobs that follow, so they can be negative.
fn find_deadlines(in jobs:Vec[Job],in needs:Vec[Vec[usize]])->Vec[Option[i64]] = {
  let mut deadlines=Vec[Option[i64]]()
  for i in 0..jobs.len { deadlines.push(map(jobs[i].deadline,|time| i64(time))) }
  // Each round goes back at least one more step.
  for round in 0..jobs.len {
    for i in 0..jobs.len {
      let minutes=i64(jobs[i].minutes)
      let start=map(deadlines[i],|end| end-minutes)
      for k in 0..needs[i].len {
        let need=needs[i][k]
        if is_earlier(start,deadlines[need]) { deadlines.set(need,start) }
      }
    }
  }
  move(deadlines)
}

// Find the ready job with the earliest deadline. The first one in the file wins a tie.
fn find_job(in needs:Vec[Vec[usize]],in deadlines:Vec[Option[i64]],in state:State)->Option[usize] = {
  let mut best:Option[usize]=None
  for i in 0..needs.len {
    if state.started[i] || !is_ready(needs[i],state.finished) { continue }
    match best {
      None => { best=Some(i) },
      Some(job) => { if is_earlier(deadlines[i],deadlines[job]) { best=Some(i) } }
    }
  }
  best
}

// Give each free worker the most urgent job until no job is ready.
fn start_jobs(in project:Project,in needs:Vec[Vec[usize]],in deadlines:Vec[Option[i64]],
    now:usize,mut state:State,mut runs:Vec[Run])->Unit = {
  for worker in 0..state.workers.len {
    if state.workers[worker]!=None { continue }
    match find_job(needs,deadlines,state) {
      None => { return () },
      Some(job) => {
        let run=Run(job,worker,now,now+project.jobs[job].minutes)
        state.workers.set(worker,Some(run))
        state.started.set(job,true)
>>>>>>>
<<<<<<<
pub fn plan(in project:Project,in needs:Vec[Vec[usize]])->Vec[Run] = {
=======
pub fn plan(in project:Project,in needs:Vec[Vec[usize]])->Vec[Run] = {
  let deadlines=find_deadlines(project.jobs,needs)
>>>>>>>
<<<<<<<
    start_jobs(project,needs,now,mut state,mut runs)
=======
    start_jobs(project,needs,deadlines,now,mut state,mut runs)
>>>>>>>
=== reader.slop
<<<<<<<
// Read the list of names at the end of a job line. It can be missing.
fn read_names(line:usize,in fields:Vec[Bytes])->Result[Vec[Bytes],Bad] = {
  if fields.len==3 { return Ok(Vec[Bytes]()) }
=======
// Check the form of a job line. Names, a deadline or both in this order can follow the duration.
fn is_job(in fields:Vec[Bytes])->Bool = {
  if fields.len==5 { return fields[3]=="after" || fields[3]=="by" }
  fields.len==3 || fields.len==7 && fields[3]=="after" && fields[5]=="by"
}

// Read the list of names in a job line. It can be missing.
fn read_names(line:usize,in fields:Vec[Bytes])->Result[Vec[Bytes],Bad] = {
  if fields.len==3 || fields[3]=="by" { return Ok(Vec[Bytes]()) }
>>>>>>>
<<<<<<<
// Read a line such as job test 20m after build,docs.
fn read_job(line:usize,in fields:Vec[Bytes])->Result[Job,Bad] = {
  if fields.len!=3 && (fields.len!=5 || fields[3]!="after") { return Err(Bad(line,BadJob)) }
=======
// Read the deadline of a job line. It can be missing. A time before the start is on day 2.
fn read_deadline(line start:usize,in fields:Vec[Bytes])->Result[Option[usize],Bad] = {
  if fields.len==3 || fields[fields.len-2]!="by" { return Ok(None) }
  let time=map_error(read_time(fields[fields.len-1]),|e| Bad(line,BadDeadline))?
  Ok(Some(if time<start then time+1440 else time))
}

// Read a line such as job test 20m after build,docs by 9:30.
fn read_job(line start:usize,in fields:Vec[Bytes])->Result[Job,Bad] = {
  if !is_job(fields) { return Err(Bad(line,BadJob)) }
>>>>>>>
<<<<<<<
  Ok(Job(line,fields[1],minutes,move(after)))
=======
  let deadline=read_deadline(line,start,fields)?
  Ok(Job(line,fields[1],minutes,move(after),deadline))
>>>>>>>
<<<<<<<
      jobs.push(read_job(line,fields)?)
=======
      jobs.push(read_job(line,unwrap_or(start,0),fields)?)
>>>>>>>
=== report.slop
<<<<<<<

// Print a line for each run. Then print the end of the last one and the sum of all durations.
pub fn report(in project:Project,in runs:Vec[Run])->Unit = {
  let mut end=project.start
  let mut work=0
=======
use std.option.{unwrap_or}

// Print a line for each run and then one with the totals. Return the number of late jobs.
pub fn report(in project:Project,in runs:Vec[Run])->usize = {
  let mut end=project.start
  let mut work=0
  let mut late=0
>>>>>>>
<<<<<<<
    print_line(project.jobs[run.job].name)
=======
    print_bytes(project.jobs[run.job].name)
    let deadline=unwrap_or(project.jobs[run.job].deadline,run.end)
    if run.end>deadline {
      print_bytes(", ")
      show_duration(run.end-deadline)
      print_bytes(" late")
      late=late+1
    }
    write_byte(10)
>>>>>>>
<<<<<<<
  print_line(" of work")
=======
  print_bytes(" of work")
  if late>0 {
    print_bytes(", ")
    write_num(late)
    print_bytes(" late")
  }
  write_byte(10)
  late
>>>>>>>
''',
    "rs": r'''
=== main.rs
<<<<<<<
            println!("expected job NAME DURATION or job NAME DURATION after NAMES")
=======
            println!("expected job NAME DURATION [after NAMES] [by H:MM]")
>>>>>>>
<<<<<<<
        Reason::BadDependency => println!("bad dependency name"),
=======
        Reason::BadDependency => println!("bad dependency name"),
        Reason::BadDeadline => println!("bad deadline"),
>>>>>>>
<<<<<<<
// Read, check, plan and print. Nothing is printed before the whole file is fine.
fn run(src: &str) -> Result<(), Bad<'_>> {
=======
// Read, check, plan and print, but only if the whole file is fine. Return the number of late jobs.
fn run(src: &str) -> Result<usize, Bad<'_>> {
>>>>>>>
<<<<<<<
    report(&project, &runs);
    Ok(())
=======
    Ok(report(&project, &runs))
>>>>>>>
<<<<<<<
        Ok(()) => ExitCode::SUCCESS,
=======
        Ok(0) => ExitCode::SUCCESS,
        Ok(_) => ExitCode::from(2),
>>>>>>>
=== model.rs
<<<<<<<
// A job waits until all the jobs named in after have finished.
=======
// A job waits until all the jobs named in after have finished. It should end by its deadline.
>>>>>>>
<<<<<<<
    pub after: Vec<&'a str>,
=======
    pub after: Vec<&'a str>,
    pub deadline: Option<u32>,
>>>>>>>
<<<<<<<
    BadDependency,
=======
    BadDependency,
    BadDeadline,
>>>>>>>
=== plan.rs
<<<<<<<
use crate::model::{Project, Run};
=======
use crate::model::{Job, Project, Run};
>>>>>>>
<<<<<<<
// Find the free worker with the lowest number.
fn find_worker(workers: &[Option<Run>]) -> Option<usize> {
    workers.iter().position(Option::is_none)
}

// Start the ready jobs in the order of the file until no worker is free.
fn start_jobs(
    project: &Project,
    needs: &[Vec<usize>],
=======
// Check whether the first deadline is earlier. A missing one is later than all others.
fn is_earlier(a: Option<i64>, b: Option<i64>) -> bool {
    a.is_some_and(|a| b.is_none_or(|b| a < b))
}

// Find the effective deadlines. They leave time for all jobs that follow, so they can be negative.
fn find_deadlines(jobs: &[Job], needs: &[Vec<usize>]) -> Vec<Option<i64>> {
    let mut deadlines: Vec<_> = jobs.iter().map(|job| job.deadline.map(i64::from)).collect();
    // Each round goes back at least one more step.
    for _ in jobs {
        for (i, job) in jobs.iter().enumerate() {
            let start = deadlines[i].map(|end| end - i64::from(job.minutes));
            for &need in &needs[i] {
                if is_earlier(start, deadlines[need]) {
                    deadlines[need] = start;
                }
            }
        }
    }
    deadlines
}

// Find the ready job with the earliest deadline. The first one in the file wins a tie.
fn find_job(needs: &[Vec<usize>], deadlines: &[Option<i64>], state: &State) -> Option<usize> {
    let mut best: Option<usize> = None;
    for i in 0..needs.len() {
        if state.started[i] || !is_ready(&needs[i], &state.finished) {
            continue;
        }
        if best.is_none_or(|job| is_earlier(deadlines[i], deadlines[job])) {
            best = Some(i);
        }
    }
    best
}

// Give each free worker the most urgent job until no job is ready.
fn start_jobs(
    project: &Project,
    needs: &[Vec<usize>],
    deadlines: &[Option<i64>],
>>>>>>>
<<<<<<<
    for (i, job) in project.jobs.iter().enumerate() {
        if state.started[i] || !is_ready(&needs[i], &state.finished) {
            continue;
        }
        let Some(worker) = find_worker(&state.workers) else {
=======
    for worker in 0..state.workers.len() {
        if state.workers[worker].is_some() {
            continue;
        }
        let Some(job) = find_job(needs, deadlines, state) else {
>>>>>>>
<<<<<<<
            job: i,
            worker,
            start: now,
            end: now + job.minutes,
        };
        state.workers[worker] = Some(run);
        state.started[i] = true;
=======
            job,
            worker,
            start: now,
            end: now + project.jobs[job].minutes,
        };
        state.workers[worker] = Some(run);
        state.started[job] = true;
>>>>>>>
<<<<<<<
pub fn plan(project: &Project, needs: &[Vec<usize>]) -> Vec<Run> {
=======
pub fn plan(project: &Project, needs: &[Vec<usize>]) -> Vec<Run> {
    let deadlines = find_deadlines(&project.jobs, needs);
>>>>>>>
<<<<<<<
        start_jobs(project, needs, now, &mut state, &mut runs);
=======
        start_jobs(project, needs, &deadlines, now, &mut state, &mut runs);
>>>>>>>
=== reader.rs
<<<<<<<
// Read the list of names at the end of a job line. It can be missing.
fn read_names<'a>(line: usize, fields: &[&'a str]) -> Result<Vec<&'a str>, Bad<'a>> {
    if fields.len() == 3 {
=======
// Check the form of a job line. Names, a deadline or both in this order can follow the duration.
fn is_job(fields: &[&str]) -> bool {
    matches!(
        fields,
        [_, _, _] | [_, _, _, "after" | "by", _] | [_, _, _, "after", _, "by", _]
    )
}

// Read the list of names in a job line. It can be missing.
fn read_names<'a>(line: usize, fields: &[&'a str]) -> Result<Vec<&'a str>, Bad<'a>> {
    if fields.len() == 3 || fields[3] == "by" {
>>>>>>>
<<<<<<<
// Read a line such as job test 20m after build,docs.
fn read_job<'a>(line: usize, fields: &[&'a str]) -> Result<Job<'a>, Bad<'a>> {
    if fields.len() != 3 && (fields.len() != 5 || fields[3] != "after") {
=======
// Read the deadline of a job line. It can be missing. A time before the start is on day 2.
fn read_deadline(line: usize, start: u32, fields: &[&str]) -> Result<Option<u32>, Bad<'static>> {
    let [_, _, _, .., "by", time] = fields else {
        return Ok(None);
    };
    let time = read_time(time).ok_or(Bad(line, Reason::BadDeadline))?;
    Ok(Some(if time < start { time + 1440 } else { time }))
}

// Read a line such as job test 20m after build,docs by 9:30.
fn read_job<'a>(line: usize, start: u32, fields: &[&'a str]) -> Result<Job<'a>, Bad<'a>> {
    if !is_job(fields) {
>>>>>>>
<<<<<<<
    let after = read_names(line, fields)?;
=======
    let after = read_names(line, fields)?;
    let deadline = read_deadline(line, start, fields)?;
>>>>>>>
<<<<<<<
        after,
=======
        after,
        deadline,
>>>>>>>
<<<<<<<
                jobs.push(read_job(line, &fields)?);
=======
                jobs.push(read_job(line, start.unwrap_or(0), &fields)?);
>>>>>>>
=== report.rs
<<<<<<<
// Print a line for each run. Then print the end of the last one and the sum of all durations.
pub fn report(project: &Project, runs: &[Run]) {
    let mut end = project.start;
    let mut work = 0;
    for run in runs {
        println!(
=======
// Print a line for each run and then one with the totals. Return the number of late jobs.
pub fn report(project: &Project, runs: &[Run]) -> usize {
    let mut end = project.start;
    let mut work = 0;
    let mut late = 0;
    for run in runs {
        let job = &project.jobs[run.job];
        print!(
>>>>>>>
<<<<<<<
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
=======
            job.name
        );
        if let Some(deadline) = job.deadline
            && run.end > deadline
        {
            print!(", {} late", show_duration(run.end - deadline));
            late += 1;
        }
        println!();
        end = end.max(run.end);
        work += run.end - run.start;
    }
    print!(
        "done at {} after {} of work",
        show_time(end),
        show_duration(work)
    );
    if late > 0 {
        print!(", {late} late");
    }
    println!();
    late
>>>>>>>
''',
    "cpp": r'''
=== main.cpp
<<<<<<<
        return "expected job NAME DURATION or job NAME DURATION after NAMES";
=======
        return "expected job NAME DURATION [after NAMES] [by H:MM]";
>>>>>>>
<<<<<<<
        return "bad dependency name";
=======
        return "bad dependency name";
    case Reason::BadDeadline:
        return "bad deadline";
>>>>>>>
<<<<<<<
// Read, check, plan and print. Nothing is printed before the whole file is fine.
static std::expected<void, Bad> run(std::string_view src) {
=======
// Read, check, plan and print, but only if the whole file is fine. Return the number of late jobs.
static std::expected<std::size_t, Bad> run(std::string_view src) {
>>>>>>>
<<<<<<<
    report(*project, runs);
    return {};
=======
    return report(*project, runs);
>>>>>>>
<<<<<<<
    if (auto done = run(src); !done) {
        std::println("line {}: {}", done.error().line, explain(done.error()));
        return 1;
    }
    return 0;
=======
    auto late = run(src);
    if (!late) {
        std::println("line {}: {}", late.error().line, explain(late.error()));
        return 1;
    }
    return *late > 0 ? 2 : 0;
>>>>>>>
=== model.hpp
<<<<<<<
#include <cstddef>
=======
#include <cstddef>
#include <optional>
>>>>>>>
<<<<<<<
// A job waits until all the jobs named in after have finished.
=======
// A job waits until all the jobs named in after have finished. It should end by its deadline.
>>>>>>>
<<<<<<<
    std::vector<std::string_view> after;
=======
    std::vector<std::string_view> after;
    std::optional<int> deadline;
>>>>>>>
<<<<<<<
    BadDependency,
=======
    BadDependency,
    BadDeadline,
>>>>>>>
=== plan.cpp
<<<<<<<
// Find the free worker with the lowest number.
static std::optional<std::size_t> find_worker(const std::vector<std::optional<Run>> &workers) {
    for (std::size_t i = 0; i < workers.size(); ++i) {
        if (!workers[i]) {
            return i;
        }
    }
    return std::nullopt;
}

// Start the ready jobs in the order of the file until no worker is free.
static void start_jobs(const Project &project, const std::vector<std::vector<std::size_t>> &needs,
                       int now, State &state, std::vector<Run> &runs) {
    for (std::size_t i = 0; i < project.jobs.size(); ++i) {
=======
// Check whether the first deadline is earlier. A missing one is later than all others.
static bool is_earlier(std::optional<int> a, std::optional<int> b) { return a && (!b || *a < *b); }

// Find the effective deadlines. They leave time for all jobs that follow, so they can be negative.
static std::vector<std::optional<int>>
find_deadlines(const std::vector<Job> &jobs, const std::vector<std::vector<std::size_t>> &needs) {
    std::vector<std::optional<int>> deadlines;
    for (const Job &job : jobs) {
        deadlines.push_back(job.deadline);
    }
    // Each round goes back at least one more step.
    for (std::size_t round = 0; round < jobs.size(); ++round) {
        for (std::size_t i = 0; i < jobs.size(); ++i) {
            auto start = deadlines[i].transform([&](int end) { return end - jobs[i].minutes; });
            for (std::size_t need : needs[i]) {
                if (is_earlier(start, deadlines[need])) {
                    deadlines[need] = start;
                }
            }
        }
    }
    return deadlines;
}

// Find the ready job with the earliest deadline. The first one in the file wins a tie.
static std::optional<std::size_t> find_job(const std::vector<std::vector<std::size_t>> &needs,
                                           const std::vector<std::optional<int>> &deadlines,
                                           const State &state) {
    std::optional<std::size_t> best;
    for (std::size_t i = 0; i < needs.size(); ++i) {
>>>>>>>
<<<<<<<
        auto worker = find_worker(state.workers);
        if (!worker) {
            return;
        }
        Run run{i, *worker, now, now + project.jobs[i].minutes};
        state.workers[*worker] = run;
        state.started[i] = true;
=======
        if (!best || is_earlier(deadlines[i], deadlines[*best])) {
            best = i;
        }
    }
    return best;
}

// Give each free worker the most urgent job until no job is ready.
static void start_jobs(const Project &project, const std::vector<std::vector<std::size_t>> &needs,
                       const std::vector<std::optional<int>> &deadlines, int now, State &state,
                       std::vector<Run> &runs) {
    for (std::size_t worker = 0; worker < state.workers.size(); ++worker) {
        if (state.workers[worker]) {
            continue;
        }
        auto job = find_job(needs, deadlines, state);
        if (!job) {
            return;
        }
        Run run{*job, worker, now, now + project.jobs[*job].minutes};
        state.workers[worker] = run;
        state.started[*job] = true;
>>>>>>>
<<<<<<<
std::vector<Run> plan(const Project &project, const std::vector<std::vector<std::size_t>> &needs) {
=======
std::vector<Run> plan(const Project &project, const std::vector<std::vector<std::size_t>> &needs) {
    auto deadlines = find_deadlines(project.jobs, needs);
>>>>>>>
<<<<<<<
        start_jobs(project, needs, now, state, runs);
=======
        start_jobs(project, needs, deadlines, now, state, runs);
>>>>>>>
=== reader.cpp
<<<<<<<
// Read the list of names at the end of a job line. It can be missing.
static std::expected<std::vector<std::string_view>, Bad>
read_names(std::size_t line, const std::vector<std::string_view> &fields) {
    if (fields.size() == 3) {
=======
// Check the form of a job line. Names, a deadline or both in this order can follow the duration.
static bool is_job(const std::vector<std::string_view> &fields) {
    if (fields.size() == 5) {
        return fields[3] == "after" || fields[3] == "by";
    }
    return fields.size() == 3 || (fields.size() == 7 && fields[3] == "after" && fields[5] == "by");
}

// Read the list of names in a job line. It can be missing.
static std::expected<std::vector<std::string_view>, Bad>
read_names(std::size_t line, const std::vector<std::string_view> &fields) {
    if (fields.size() == 3 || fields[3] == "by") {
>>>>>>>
<<<<<<<
// Read a line such as job test 20m after build,docs.
static std::expected<Job, Bad> read_job(std::size_t line,
                                        const std::vector<std::string_view> &fields) {
    if (fields.size() != 3 && (fields.size() != 5 || fields[3] != "after")) {
=======
// Read the deadline of a job line. It can be missing. A time before the start is on day 2.
static std::expected<std::optional<int>, Bad>
read_deadline(std::size_t line, int start, const std::vector<std::string_view> &fields) {
    if (fields.size() == 3 || fields[fields.size() - 2] != "by") {
        return std::nullopt;
    }
    auto time = read_time(fields.back());
    if (!time) {
        return std::unexpected(Bad{line, Reason::BadDeadline});
    }
    return *time < start ? *time + 1440 : *time;
}

// Read a line such as job test 20m after build,docs by 9:30.
static std::expected<Job, Bad> read_job(std::size_t line, int start,
                                        const std::vector<std::string_view> &fields) {
    if (!is_job(fields)) {
>>>>>>>
<<<<<<<
    return Job{line, fields[1], *minutes, *std::move(after)};
=======
    auto deadline = read_deadline(line, start, fields);
    if (!deadline) {
        return std::unexpected(deadline.error());
    }
    return Job{line, fields[1], *minutes, *std::move(after), *deadline};
>>>>>>>
<<<<<<<
            auto job = read_job(line, fields);
=======
            auto job = read_job(line, start.value_or(0), fields);
>>>>>>>
=== report.cpp
<<<<<<<
void report(const Project &project, const std::vector<Run> &runs) {
    int end = project.start, work = 0;
    for (const Run &run : runs) {
        std::println("{} to {} on worker {}: {}", show_time(run.start), show_time(run.end),
                     run.worker + 1, project.jobs[run.job].name);
=======
std::size_t report(const Project &project, const std::vector<Run> &runs) {
    int end = project.start, work = 0;
    std::size_t late = 0;
    for (const Run &run : runs) {
        const Job &job = project.jobs[run.job];
        std::print("{} to {} on worker {}: {}", show_time(run.start), show_time(run.end),
                   run.worker + 1, job.name);
        if (job.deadline && run.end > *job.deadline) {
            std::print(", {} late", show_duration(run.end - *job.deadline));
            ++late;
        }
        std::println();
>>>>>>>
<<<<<<<
    std::println("done at {} after {} of work", show_time(end), show_duration(work));
=======
    std::print("done at {} after {} of work", show_time(end), show_duration(work));
    if (late > 0) {
        std::print(", {} late", late);
    }
    std::println();
    return late;
>>>>>>>
=== report.hpp
<<<<<<<
#include <vector>

// Print a line for each run. Then print the end of the last one and the sum of all durations.
void report(const Project &project, const std::vector<Run> &runs);
=======
#include <cstddef>
#include <vector>

// Print a line for each run and then one with the totals. Return the number of late jobs.
std::size_t report(const Project &project, const std::vector<Run> &runs);
>>>>>>>
''',
    "go": r'''
=== main.go
<<<<<<<
		BadJob:              "expected job NAME DURATION or job NAME DURATION after NAMES",
=======
		BadJob:              "expected job NAME DURATION [after NAMES] [by H:MM]",
>>>>>>>
<<<<<<<
		BadDependency:       "bad dependency name",
=======
		BadDependency:       "bad dependency name",
		BadDeadline:         "bad deadline",
>>>>>>>
<<<<<<<
// Read, check, plan and print. Nothing is printed before the whole file is fine.
func run(src string) error {
	project, err := readProject(src)
	if err != nil {
		return err
=======
// Read, check, plan and print, but only if the whole file is fine. Return the number of late jobs.
func run(src string) (int, error) {
	project, err := readProject(src)
	if err != nil {
		return 0, err
>>>>>>>
<<<<<<<
		return err
	}
	runs := plan(project, needs)
	report(project, runs)
	return nil
=======
		return 0, err
	}
	runs := plan(project, needs)
	return report(project, runs), nil
>>>>>>>
<<<<<<<
	if err := run(string(src)); err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
=======
	late, err := run(string(src))
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	if late > 0 {
		os.Exit(2)
	}
>>>>>>>
=== model.go
<<<<<<<
// A job waits until all the jobs named in after have finished.
type Job struct {
	line    int
	name    string
	minutes int
	after   []string
=======
import "math"

// The deadline of a job that has none.
const NoDeadline = math.MaxInt

// A job waits until all the jobs named in after have finished. It should end by its deadline.
type Job struct {
	line     int
	name     string
	minutes  int
	after    []string
	deadline int
>>>>>>>
<<<<<<<
	BadDependency
=======
	BadDependency
	BadDeadline
>>>>>>>
=== plan.go
<<<<<<<
// Find the free worker with the lowest number.
func findWorker(workers []*Run) (int, bool) {
	for i, run := range workers {
		if run == nil {
			return i, true
		}
	}
	return 0, false
}

// Start the ready jobs in the order of the file until no worker is free.
func startJobs(project Project, needs [][]int, now int, state *State, runs []Run) []Run {
	for i, job := range project.jobs {
=======
// Find the effective deadlines. They leave time for all jobs that follow, so they can be negative.
func findDeadlines(jobs []Job, needs [][]int) []int {
	deadlines := make([]int, len(jobs))
	for i, job := range jobs {
		deadlines[i] = job.deadline
	}
	// Each round goes back at least one more step.
	for range jobs {
		for i, job := range jobs {
			if deadlines[i] == NoDeadline {
				continue
			}
			for _, need := range needs[i] {
				deadlines[need] = min(deadlines[need], deadlines[i]-job.minutes)
			}
		}
	}
	return deadlines
}

// Find the ready job with the earliest deadline. The first one in the file wins a tie.
func findJob(needs [][]int, deadlines []int, state *State) (int, bool) {
	best, found := 0, false
	for i := range needs {
>>>>>>>
<<<<<<<
		worker, ok := findWorker(state.workers)
=======
		if !found || deadlines[i] < deadlines[best] {
			best, found = i, true
		}
	}
	return best, found
}

// Give each free worker the most urgent job until no job is ready.
func startJobs(project Project, needs [][]int, deadlines []int, now int, state *State, runs []Run) []Run {
	for worker := range state.workers {
		if state.workers[worker] != nil {
			continue
		}
		job, ok := findJob(needs, deadlines, state)
>>>>>>>
<<<<<<<
		run := Run{i, worker, now, now + job.minutes}
		state.workers[worker] = &run
		state.started[i] = true
=======
		run := Run{job, worker, now, now + project.jobs[job].minutes}
		state.workers[worker] = &run
		state.started[job] = true
>>>>>>>
<<<<<<<
func plan(project Project, needs [][]int) []Run {
=======
func plan(project Project, needs [][]int) []Run {
	deadlines := findDeadlines(project.jobs, needs)
>>>>>>>
<<<<<<<
		runs = startJobs(project, needs, now, &state, runs)
=======
		runs = startJobs(project, needs, deadlines, now, &state, runs)
>>>>>>>
=== reader.go
<<<<<<<
// Read the list of names at the end of a job line. It can be missing.
func readNames(line int, fields []string) ([]string, error) {
	if len(fields) == 3 {
=======
// Check the form of a job line. Names, a deadline or both in this order can follow the duration.
func isJob(fields []string) bool {
	switch len(fields) {
	case 3:
		return true
	case 5:
		return fields[3] == "after" || fields[3] == "by"
	case 7:
		return fields[3] == "after" && fields[5] == "by"
	}
	return false
}

// Read the list of names in a job line. It can be missing.
func readNames(line int, fields []string) ([]string, error) {
	if len(fields) == 3 || fields[3] == "by" {
>>>>>>>
<<<<<<<
// Read a line such as job test 20m after build,docs.
func readJob(line int, fields []string) (Job, error) {
	if len(fields) != 3 && (len(fields) != 5 || fields[3] != "after") {
=======
// Read the deadline of a job line. It can be missing. A time before the start is on day 2.
func readDeadline(line, start int, fields []string) (int, error) {
	if len(fields) == 3 || fields[len(fields)-2] != "by" {
		return NoDeadline, nil
	}
	time, ok := readTime(fields[len(fields)-1])
	if !ok {
		return 0, Bad{line: line, reason: BadDeadline}
	}
	if time < start {
		time += 1440
	}
	return time, nil
}

// Read a line such as job test 20m after build,docs by 9:30.
func readJob(line, start int, fields []string) (Job, error) {
	if !isJob(fields) {
>>>>>>>
<<<<<<<
	return Job{line, fields[1], minutes, after}, nil
=======
	deadline, err := readDeadline(line, start, fields)
	if err != nil {
		return Job{}, err
	}
	return Job{line, fields[1], minutes, after, deadline}, nil
>>>>>>>
<<<<<<<
			job, err := readJob(line, fields)
=======
			job, err := readJob(line, project.start, fields)
>>>>>>>
=== report.go
<<<<<<<
// Print a line for each run. Then print the end of the last one and the sum of all durations.
func report(project Project, runs []Run) {
	end, work := project.start, 0
	for _, run := range runs {
		name := project.jobs[run.job].name
		fmt.Printf("%s to %s on worker %d: %s\n", showTime(run.start), showTime(run.end), run.worker+1, name)
=======
// Print a line for each run and then one with the totals. Return the number of late jobs.
func report(project Project, runs []Run) int {
	end, work, late := project.start, 0, 0
	for _, run := range runs {
		job := project.jobs[run.job]
		fmt.Printf("%s to %s on worker %d: %s", showTime(run.start), showTime(run.end), run.worker+1, job.name)
		if run.end > job.deadline {
			fmt.Printf(", %s late", showDuration(run.end-job.deadline))
			late++
		}
		fmt.Println()
>>>>>>>
<<<<<<<
	fmt.Printf("done at %s after %s of work\n", showTime(end), showDuration(work))
=======
	fmt.Printf("done at %s after %s of work", showTime(end), showDuration(work))
	if late > 0 {
		fmt.Printf(", %d late", late)
	}
	fmt.Println()
	return late
>>>>>>>
''',
}

CASES = {
    "the deadline goes first": b"start 8:00\njob sweep 1h\njob bake 45m by 9:00\n",
    "two jobs are late": b"start 9:00\njob build 1h05m by 9:30\njob test 20m after build by 10:20\njob ship 1h after test by 11:25\njob rest 5m\n",
    "a deadline reaches back": b"start 8:00\njob sweep 30m by 9:10\njob buy 20m\njob wash 10m\njob cook 1h after wash,buy by 10:00\njob eat 30m after buy by 10:00\n",
    "over several steps in any order": b"start 7:00\njob idle 5m\njob b 10m after a\njob d 10m after c by 9:00\njob a 10m\njob c 10m after b\njob e 1h by 9:15\n",
    "along a chain": b"start 8:00\njob rest 10m by 9:00\njob a 10m\njob b 10m after a\njob c 10m after b\njob d 10m after c\njob e 10m after d by 9:05\n",
    "the earliest of several": b"job x 30m by 8:25\njob a 10m by 9:00\njob b 5m after a by 8:40\njob c 1h after a by 9:20\njob d 2h after a\n",
    "two workers": b"start 8:00\nworkers 2\njob a 1h\njob b 20m by 12:00\njob c 30m after b by 9:10\njob d 40m by 8:50\njob e 10m by 8:45\n",
    "only its own deadline makes a job late": b"start 8:00\njob a 1h\njob b 30m after a by 9:00\njob c 5m by 9:34\n",
    "in time to the minute": b"start 8:00\njob a 30m by 8:30\njob b 1m by 8:30\n",
    "the next morning": b"start 22:00\njob a 3h by 6:00\njob b 5h30m by 5:00\njob c 1h by 23:00\n",
    "deadline at the start": b"start 8:05\njob a 5m by 8:06\njob b 5m by 8:05\njob c 99h by 8:04\n",
    "without a start line": b"job a 5m by 0:10\njob b 2m by 0:00\njob c 1m by 23:59\n",
    "before the first midnight": b"job a 5m by 0:00\njob b 5m\njob c 1h after b by 0:30\njob d 2h after e by 1:00\njob e 5m\n",
    "no deadline to pass on": b"start 8:00\njob a 5m\njob b 5m\njob c 1h after b\njob d 1h after c,e\njob e 1h\n",
    "ties": b"start 8:00\nworkers 2\njob a 1h by 10:00\njob b 5m\njob c 1h after b by 10:55\njob e 5m by 9:55\njob d 5m by 9:55\n",
    "names that look like keywords": b"job by 5m\njob after 5m after by by 1:00\njob start 5m by 0:30\njob job 5m after by\n",
    "deadline before the names": b"start 8:00\njob a 5m by 9:00 after b\njob b 5m\n",
    "no time": b"job a 5m after b by\n",
    "two deadlines": b"job a 5m by 9:00 by 9:00\n",
    "bad deadline": b"job a 5m by 09:00\n",
    "24:00 is too late": b"start 8:00\njob a 5m after b by 24:00\njob b 5m\n",
    "another word instead of by": b"job a 5m after b at 9:00\njob b 5m\n",
    "other checks of the line come first": b"job a 5m by 9:00\njob b 5m after c, by 9\n",
    "bad deadline before unknown names": b"job a 5m after x by 9:00\njob a 5m after a by \njob b\n",
    "bad duration before bad deadline": b"job a 60m by 9:5\n",
}


def model(data):
    # Take the deadlines out of their lines. The old rules cover the rest.
    lines, times = data.split(b"\n"), {}
    for i, text in enumerate(lines):
        fields = text.split(b" ")
        if fields[0] == b"job" and len(fields) in (5, 7) and fields[-2] == b"by":
            lines[i], times[i + 1] = b" ".join(fields[:-2]), TIME.fullmatch(fields[-1])
    bad = min((line for line, time in times.items() if not time), default=None)
    try:
        start, workers, jobs = read(b"\n".join(lines[:bad]))
        if bad:
            raise ValueError(f"line {bad}: bad deadline\n")
        check(jobs)
    except ValueError as error:
        return str(error).replace("DURATION or job NAME DURATION after NAMES", "DURATION [after NAMES] [by H:MM]"), 1

    own = {name: start + (int(times[line][1]) * 60 + int(times[line][2]) - start) % 1440 for line, name, _, _ in jobs if line in times}

    @cache
    def effective(name):
        return min([own.get(name, inf), *(effective(other) - minutes for _, other, minutes, after in jobs if name in after)])

    # The old plan prefers the first job in the list.
    runs = schedule(start, workers, sorted(jobs, key=lambda job: effective(job[1])))
    text, late = "", 0
    for name, (begin, end, worker) in runs.items():
        text += f"{clock(begin)} to {clock(end)} on worker {worker}: {name}"
        if end > own.get(name, inf):
            text += f", {length(end - own[name])} late"
            late += 1
        text += "\n"
    end = max([start, *(end for _, end, _ in runs.values())])
    text += f"done at {clock(end)} after {length(sum(minutes for _, _, minutes, _ in jobs))} of work"
    return text + (f", {late} late\n" if late else "\n"), 2 if late else 0


def random_case(rng):
    start = rng.choice([0, 0, 8 * 60, 9 * 60 + 5, 22 * 60, 23 * 60 + 30])
    lines = [b"start %d:%02d" % divmod(start, 60)] if start or rng.random() < 0.3 else []
    if rng.random() < 0.6:
        lines.append(b"workers %d" % rng.choice([1, 1, 2, 3]))
    names = rng.sample([b"a", b"b", b"c", b"d", b"e", b"f", b"g", b"by", b"after"], rng.choice([1, 2, 4, 5, 6, 7, 8, 9]))
    # A hidden order says which jobs can be named after "after", so there are no cycles.
    order, busy = rng.sample(names, len(names)), rng.choice([0.1, 0.4, 0.4, 0.8])
    # Most files are fine. The others have one mistake.
    wrong = rng.choice(names) if rng.random() < 0.3 else None
    tight = rng.choice([1, 1, 2, 10])
    for name in names:
        others = order[:order.index(name)]
        fields = [b"job", name, rng.choice([b"5m", b"5m", b"10m", b"10m", b"15m", b"30m", b"1h", b"1h05m", b"3h"])]
        if others and rng.random() < 0.7:
            fields += [b"after", b",".join(rng.choices(others, k=rng.choice([1, 1, 1, 2, 3])))]
        if rng.random() < busy:
            time = start + tight * 5 * rng.randrange(24) + rng.choice([0, 0, 0, 0, 0, 1, -1])
            fields += [b"by", b"%d:%02d" % divmod(time % 1440, 60)]
        if name == wrong:
            fields = spoil(rng, fields)
        lines.append(b" ".join(fields))
    if rng.random() < 0.1:
        lines.insert(rng.randrange(len(lines) + 1), rng.choice([b"", b"# job x 5m by 9", b"#"]))
    return b"\n".join(lines) + rng.choice([b"", b"\n"])


def spoil(rng, fields):
    """Put a mistake into a job line, mostly one that has to do with deadlines."""
    time = rng.choice([b"24:00", b"9", b"09:00", b"9:5", b"9:60", b"1h", b"", b"9:00,", b"2:9:00", b"day"])
    kind = rng.randrange(9)
    if kind < 3:
        return [*(fields[:-2] if fields[-2] == b"by" else fields), b"by", time]
    if kind < 5:
        return rng.choice([[*fields, b"by"], [*fields[:3], b"by", b"9:00", b"after", b"a"], [*fields[:3], b"by", b"9:00", b"by", b"9:00"], [*fields, b"9:00"], [*fields, b""],
                           [*fields[:3], b"before", b"9:00"], [*fields[:3], b"after", b"by", b"9:00"]])
    if kind == 5:
        return [*fields[:3], b"after", rng.choice([b"", b"a,", b"9:00", b"a,b,c,d,e,f,g,a,b,c,d"]), b"by", rng.choice([time, b"9:00"])]
    if kind == 6:
        return [b"job", fields[1], b"60m", b"by", rng.choice([time, b"9:00"])]
    return [*fields[:3], b"after", rng.choice([b"x", fields[1]]), b"by", rng.choice([time, b"9:00", b"9:00"])]
