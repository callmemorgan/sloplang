"""Let a job take several workers at once, without delaying the first job that has to wait for them."""

import re

from ..cases import check, clock, job, length, random_case as old_case, read

TASK = """
A job can now need several workers at once. An optional field `xN` right after the duration gives their number, as in `job move 2h x3 after pack,lift`. N is one digit, 1 to 9. Without it, a job needs one worker.

Any field there that starts with `x` counts as this one. Check it between the duration and the dependencies: `bad crew size` if it isn't `xN`, then `not enough workers` if there are fewer than N. A job line with the wrong fields now reports `expected job NAME DURATION [xN] [after NAMES]`.

Consider ready jobs in file order, as before. Each starts if enough workers are free and takes the lowest numbers. The first one that needs more than are free must wait. Find the earliest time when enough workers will be free, given the jobs running now, including any just started. A ready job behind it still starts if enough workers are free and if, with this job added to the running ones, the waiting job could still start at that same time. Only the first waiting job is protected, and everything is decided anew whenever jobs end.

The plan says `on worker 2: move` or `on workers 1,3,4: move`, lowest number first. The total work counts a job's duration once for each worker it takes.
"""

SOLUTION = {
    "slop": r'''
=== main.slop
<<<<<<<
  BadJob => print_line("expected job NAME DURATION or job NAME DURATION after NAMES"),
  BadName => print_line("bad job name"),
  BadDuration => print_line("bad duration"),
=======
  BadJob => print_line("expected job NAME DURATION [xN] [after NAMES]"),
  BadName => print_line("bad job name"),
  BadDuration => print_line("bad duration"),
  BadCrew => print_line("bad crew size"),
  TooFewWorkers => print_line("not enough workers"),
>>>>>>>
=== model.slop
<<<<<<<
// A job waits until all the jobs named in after have finished.
pub type Job = {line:usize,name:Bytes,minutes:usize,after:Vec[Bytes]}
=======
// A job waits until all the jobs named in after have finished. It needs crew workers at once.
pub type Job = {line:usize,name:Bytes,minutes:usize,crew:usize,after:Vec[Bytes]}
>>>>>>>
<<<<<<<
// One job on one worker. Jobs and workers count from 0.
pub type Run = {job:usize,worker:usize,start:usize,end:usize}
=======
// One job on all of its workers. Jobs and workers count from 0.
pub type Run = {job:usize,workers:Vec[usize],start:usize,end:usize}
>>>>>>>
<<<<<<<
  | BadName | BadDuration | TooManyDependencies | BadDependency | RepeatedJob(Bytes)
  | UnknownJob(Bytes) | SelfDependency(Bytes) | Stuck(Bytes)
=======
  | BadName | BadDuration | BadCrew | TooFewWorkers | TooManyDependencies | BadDependency
  | RepeatedJob(Bytes) | UnknownJob(Bytes) | SelfDependency(Bytes) | Stuck(Bytes)
>>>>>>>
=== plan.slop
<<<<<<<
// What every worker and every job is doing. A busy worker has a run.
type State = {workers:Vec[Option[Run]],started:Vec[Bool],finished:Vec[Bool]}
=======
// The job of a busy worker and the time when it ends.
type Task = {job:usize,end:usize}

// What every worker and every job is doing. A busy worker has a task.
type State = {workers:Vec[Option[Task]],started:Vec[Bool],finished:Vec[Bool]}

// The first job that has to wait: the workers it needs and the earliest time when it can start.
type Claim = {crew:usize,start:usize}
>>>>>>>
<<<<<<<
  let mut state=State(Vec[Option[Run]](),Vec[Bool](),Vec[Bool]())
=======
  let mut state=State(Vec[Option[Task]](),Vec[Bool](),Vec[Bool]())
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
        runs.push(run)
      }
=======
// Count the workers that are free at a time, now or later, if no other job starts.
fn count_free(in workers:Vec[Option[Task]],time:usize)->usize = {
  let mut count=0
  for i in 0..workers.len {
    match workers[i] {
      None => { count=count+1 },
      Some(task) => { if task.end<=time { count=count+1 } }
    }
  }
  count
}

// Find out when a job can start that needs more workers than are free now.
fn make_claim(in workers:Vec[Option[Task]],crew:usize)->Claim = {
  let mut start=usize_max()
  for i in 0..workers.len {
    match workers[i] {
      None => (),
      Some(task) => { if task.end<start && count_free(workers,task.end)>=crew { start=task.end } }
    }
  }
  Claim(crew,start)
}

// Check whether a job can start now without delaying the one that waits.
fn respects(claim:Option[Claim],in workers:Vec[Option[Task]],crew:usize,end:usize)->Bool = match claim {
  None => true,
  Some(first) => end<=first.start || count_free(workers,first.start)>=first.crew+crew
}

// Give a task to the free workers with the lowest numbers. Return these workers.
fn assign(task:Task,crew:usize,mut workers:Vec[Option[Task]])->Vec[usize] = {
  let mut chosen=Vec[usize]()
  for i in 0..workers.len {
    if chosen.len<crew && workers[i]==None {
      workers.set(i,Some(task))
      chosen.push(i)
    }
  }
  move(chosen)
}

// Start the ready jobs in the order of the file. The first one that has to wait gets a claim.
fn start_jobs(in project:Project,in needs:Vec[Vec[usize]],now:usize,mut state:State,mut runs:Vec[Run])->Unit = {
  let mut claim:Option[Claim]=None
  for i in 0..project.jobs.len {
    if state.started[i] || !is_ready(needs[i],state.finished) { continue }
    let crew=project.jobs[i].crew
    let end=now+project.jobs[i].minutes
    if count_free(state.workers,now)<crew {
      if claim==None { claim=Some(make_claim(state.workers,crew)) }
    }
    else if respects(claim,state.workers,crew,end) {
      let chosen=assign(Task(i,end),crew,mut state.workers)
      state.started.set(i,true)
      runs.push(Run(i,move(chosen),now,end))
>>>>>>>
<<<<<<<
fn next_end(in workers:Vec[Option[Run]])->usize = {
=======
fn next_end(in workers:Vec[Option[Task]])->usize = {
>>>>>>>
<<<<<<<
      Some(run) => { if run.end<end { end=run.end } }
=======
      Some(task) => { if task.end<end { end=task.end } }
>>>>>>>
<<<<<<<
      Some(run) => {
        if run.end==now {
          state.finished.set(run.job,true)
          state.workers.set(i,None)
          count=count+1
=======
      Some(task) => {
        if task.end==now {
          // A job with several workers counts only once.
          if !state.finished[task.job] { count=count+1 }
          state.finished.set(task.job,true)
          state.workers.set(i,None)
>>>>>>>
=== reader.slop
<<<<<<<
// Read the list of names at the end of a job line. It can be missing.
fn read_names(line:usize,in fields:Vec[Bytes])->Result[Vec[Bytes],Bad] = {
  if fields.len==3 { return Ok(Vec[Bytes]()) }
  let names=split(fields[4],44)
=======
// Read the number of workers that a job needs, such as x3.
fn read_crew(line:usize,text:Bytes,workers:usize)->Result[usize,Bad] = {
  if text.len!=2 || text[1]<49 || text[1]>57 { return Err(Bad(line,BadCrew)) }
  let crew=widen(text[1]-48)
  if crew>workers then Err(Bad(line,TooFewWorkers)) else Ok(crew)
}

// Read the list of names behind the word after, which is the field at. Both can be missing.
fn read_names(line:usize,in fields:Vec[Bytes],at:usize)->Result[Vec[Bytes],Bad] = {
  if fields.len==at { return Ok(Vec[Bytes]()) }
  let names=split(fields[at+1],44)
>>>>>>>
<<<<<<<
// Read a line such as job test 20m after build,docs.
fn read_job(line:usize,in fields:Vec[Bytes])->Result[Job,Bad] = {
  if fields.len!=3 && (fields.len!=5 || fields[3]!="after") { return Err(Bad(line,BadJob)) }
  if !is_name(fields[1]) { return Err(Bad(line,BadName)) }
  let minutes=map_error(read_duration(fields[2]),|e| Bad(line,BadDuration))?
  let after=read_names(line,fields)?
  Ok(Job(line,fields[1],minutes,move(after)))
=======
// Read a line such as job test 20m x2 after build,docs.
fn read_job(line:usize,in fields:Vec[Bytes],workers:usize)->Result[Job,Bad] = {
  let has_crew=fields.len>3 && starts_with(fields[3],0,"x")
  let at=if has_crew then 4 else 3
  if fields.len!=at && (fields.len!=at+2 || fields[at]!="after") { return Err(Bad(line,BadJob)) }
  if !is_name(fields[1]) { return Err(Bad(line,BadName)) }
  let minutes=map_error(read_duration(fields[2]),|e| Bad(line,BadDuration))?
  let crew=if has_crew then read_crew(line,fields[3],workers)? else 1
  let after=read_names(line,fields,at)?
  Ok(Job(line,fields[1],minutes,crew,move(after)))
>>>>>>>
<<<<<<<
      jobs.push(read_job(line,fields)?)
=======
      jobs.push(read_job(line,fields,unwrap_or(workers,1))?)
>>>>>>>
=== report.slop
<<<<<<<
// Print a line for each run. Then print the end of the last one and the sum of all durations.
=======
// Show the numbers of the workers, such as worker 2 or workers 1,3,4.
fn show_workers(in workers:Vec[usize])->Unit = {
  print_bytes(if workers.len==1 then "worker " else "workers ")
  for i in 0..workers.len {
    if i>0 { write_byte(44) }
    write_num(workers[i]+1)
  }
}

// Print a line for each run. Then print the end of the last one and the work of all workers.
>>>>>>>
<<<<<<<
    let run=runs[i]
    show_time(run.start)
    print_bytes(" to ")
    show_time(run.end)
    print_bytes(" on worker ")
    write_num(run.worker+1)
    print_bytes(": ")
    print_line(project.jobs[run.job].name)
    if run.end>end { end=run.end }
    work=work+run.end-run.start
=======
    show_time(runs[i].start)
    print_bytes(" to ")
    show_time(runs[i].end)
    print_bytes(" on ")
    show_workers(runs[i].workers)
    print_bytes(": ")
    print_line(project.jobs[runs[i].job].name)
    if runs[i].end>end { end=runs[i].end }
    work=work+(runs[i].end-runs[i].start)*runs[i].workers.len
>>>>>>>
''',
    "rs": r'''
=== main.rs
<<<<<<<
        Reason::BadJob => {
            println!("expected job NAME DURATION or job NAME DURATION after NAMES")
        }
        Reason::BadName => println!("bad job name"),
        Reason::BadDuration => println!("bad duration"),
=======
        Reason::BadJob => println!("expected job NAME DURATION [xN] [after NAMES]"),
        Reason::BadName => println!("bad job name"),
        Reason::BadDuration => println!("bad duration"),
        Reason::BadCrew => println!("bad crew size"),
        Reason::TooFewWorkers => println!("not enough workers"),
>>>>>>>
=== model.rs
<<<<<<<
// A job waits until all the jobs named in after have finished.
=======
// A job waits until all the jobs named in after have finished. It needs crew workers at once.
>>>>>>>
<<<<<<<
    pub minutes: u32,
=======
    pub minutes: u32,
    pub crew: usize,
>>>>>>>
<<<<<<<
// One job on one worker. Jobs and workers count from 0.
#[derive(Clone, Copy)]
pub struct Run {
    pub job: usize,
    pub worker: usize,
=======
// One job on all of its workers. Jobs and workers count from 0.
pub struct Run {
    pub job: usize,
    pub workers: Vec<usize>,
>>>>>>>
<<<<<<<
    BadDuration,
=======
    BadDuration,
    BadCrew,
    TooFewWorkers,
>>>>>>>
=== plan.rs
<<<<<<<
// What every worker and every job is doing. A busy worker has a run.
struct State {
    workers: Vec<Option<Run>>,
    started: Vec<bool>,
    finished: Vec<bool>,
=======
// The job of a busy worker and the time when it ends.
#[derive(Clone, Copy)]
struct Task {
    job: usize,
    end: u32,
}

// What every worker and every job is doing. A busy worker has a task.
struct State {
    workers: Vec<Option<Task>>,
    started: Vec<bool>,
    finished: Vec<bool>,
}

// The first job that has to wait: the workers it needs and the earliest time when it can start.
#[derive(Clone, Copy)]
struct Claim {
    crew: usize,
    start: u32,
>>>>>>>
<<<<<<<
// Find the free worker with the lowest number.
fn find_worker(workers: &[Option<Run>]) -> Option<usize> {
    workers.iter().position(Option::is_none)
}

// Start the ready jobs in the order of the file until no worker is free.
=======
// Count the workers that are free at a time, now or later, if no other job starts.
fn count_free(workers: &[Option<Task>], time: u32) -> usize {
    workers
        .iter()
        .filter(|worker| worker.is_none_or(|task| task.end <= time))
        .count()
}

// Find out when a job can start that needs more workers than are free now.
fn make_claim(workers: &[Option<Task>], crew: usize) -> Claim {
    let ends = workers.iter().flatten().map(|task| task.end);
    let start = ends.filter(|&end| count_free(workers, end) >= crew).min();
    Claim {
        crew,
        start: start.expect("there are enough workers"),
    }
}

// Check whether a job can start now without delaying the one that waits.
fn respects(claim: Option<Claim>, workers: &[Option<Task>], crew: usize, end: u32) -> bool {
    match claim {
        None => true,
        Some(first) => end <= first.start || count_free(workers, first.start) >= first.crew + crew,
    }
}

// Give a task to the free workers with the lowest numbers. Return these workers.
fn assign(task: Task, crew: usize, workers: &mut [Option<Task>]) -> Vec<usize> {
    let mut chosen = Vec::new();
    for (i, worker) in workers.iter_mut().enumerate() {
        if chosen.len() < crew && worker.is_none() {
            *worker = Some(task);
            chosen.push(i);
        }
    }
    chosen
}

// Start the ready jobs in the order of the file. The first one that has to wait gets a claim.
>>>>>>>
<<<<<<<
) {
    for (i, job) in project.jobs.iter().enumerate() {
=======
) {
    let mut claim = None;
    for (i, job) in project.jobs.iter().enumerate() {
>>>>>>>
<<<<<<<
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
=======
        let end = now + job.minutes;
        if count_free(&state.workers, now) < job.crew {
            if claim.is_none() {
                claim = Some(make_claim(&state.workers, job.crew));
            }
        } else if respects(claim, &state.workers, job.crew, end) {
            let workers = assign(Task { job: i, end }, job.crew, &mut state.workers);
            state.started[i] = true;
            runs.push(Run {
                job: i,
                workers,
                start: now,
                end,
            });
        }
>>>>>>>
<<<<<<<
fn next_end(workers: &[Option<Run>]) -> u32 {
    let ends = workers.iter().flatten().map(|run| run.end);
=======
fn next_end(workers: &[Option<Task>]) -> u32 {
    let ends = workers.iter().flatten().map(|task| task.end);
>>>>>>>
<<<<<<<
        if let Some(run) = *worker
            && run.end == now
        {
            state.finished[run.job] = true;
            *worker = None;
            count += 1;
=======
        if let Some(task) = *worker
            && task.end == now
        {
            // A job with several workers counts only once.
            if !state.finished[task.job] {
                count += 1;
            }
            state.finished[task.job] = true;
            *worker = None;
>>>>>>>
=== reader.rs
<<<<<<<
// Read the list of names at the end of a job line. It can be missing.
fn read_names<'a>(line: usize, fields: &[&'a str]) -> Result<Vec<&'a str>, Bad<'a>> {
    if fields.len() == 3 {
        return Ok(Vec::new());
    }
    let names: Vec<&str> = fields[4].split(',').collect();
=======
// Read the number of workers that a job needs, such as x3.
fn read_crew(line: usize, text: &str, workers: usize) -> Result<usize, Bad<'static>> {
    let [_, digit @ b'1'..=b'9'] = text.as_bytes() else {
        return Err(Bad(line, Reason::BadCrew));
    };
    let crew = usize::from(digit - b'0');
    if crew > workers {
        return Err(Bad(line, Reason::TooFewWorkers));
    }
    Ok(crew)
}

// Read the list of names behind the word after, which is the field at. Both can be missing.
fn read_names<'a>(line: usize, fields: &[&'a str], at: usize) -> Result<Vec<&'a str>, Bad<'a>> {
    if fields.len() == at {
        return Ok(Vec::new());
    }
    let names: Vec<&str> = fields[at + 1].split(',').collect();
>>>>>>>
<<<<<<<
// Read a line such as job test 20m after build,docs.
fn read_job<'a>(line: usize, fields: &[&'a str]) -> Result<Job<'a>, Bad<'a>> {
    if fields.len() != 3 && (fields.len() != 5 || fields[3] != "after") {
=======
// Read a line such as job test 20m x2 after build,docs.
fn read_job<'a>(line: usize, fields: &[&'a str], workers: usize) -> Result<Job<'a>, Bad<'a>> {
    let has_crew = fields.len() > 3 && fields[3].starts_with('x');
    let at = if has_crew { 4 } else { 3 };
    if fields.len() != at && (fields.len() != at + 2 || fields[at] != "after") {
>>>>>>>
<<<<<<<
    let after = read_names(line, fields)?;
=======
    let crew = if has_crew {
        read_crew(line, fields[3], workers)?
    } else {
        1
    };
    let after = read_names(line, fields, at)?;
>>>>>>>
<<<<<<<
        minutes,
=======
        minutes,
        crew,
>>>>>>>
<<<<<<<
                jobs.push(read_job(line, &fields)?);
=======
                jobs.push(read_job(line, &fields, workers.unwrap_or(1))?);
>>>>>>>
=== report.rs
<<<<<<<
// Print a line for each run. Then print the end of the last one and the sum of all durations.
=======
// Show the numbers of the workers, such as worker 2 or workers 1,3,4.
fn show_workers(workers: &[usize]) -> String {
    let numbers: Vec<String> = workers.iter().map(|i| (i + 1).to_string()).collect();
    let word = if workers.len() == 1 {
        "worker"
    } else {
        "workers"
    };
    format!("{word} {}", numbers.join(","))
}

// Print a line for each run. Then print the end of the last one and the work of all workers.
>>>>>>>
<<<<<<<
            "{} to {} on worker {}: {}",
            show_time(run.start),
            show_time(run.end),
            run.worker + 1,
=======
            "{} to {} on {}: {}",
            show_time(run.start),
            show_time(run.end),
            show_workers(&run.workers),
>>>>>>>
<<<<<<<
        work += run.end - run.start;
=======
        work += (run.end - run.start) * run.workers.len() as u32;
>>>>>>>
''',
    "cpp": r'''
=== main.cpp
<<<<<<<
        return "expected job NAME DURATION or job NAME DURATION after NAMES";
=======
        return "expected job NAME DURATION [xN] [after NAMES]";
>>>>>>>
<<<<<<<
        return "bad duration";
=======
        return "bad duration";
    case Reason::BadCrew:
        return "bad crew size";
    case Reason::TooFewWorkers:
        return "not enough workers";
>>>>>>>
=== model.hpp
<<<<<<<
// A job waits until all the jobs named in after have finished.
=======
// A job waits until all the jobs named in after have finished. It needs crew workers at once.
>>>>>>>
<<<<<<<
    int minutes;
=======
    int minutes;
    std::size_t crew;
>>>>>>>
<<<<<<<
// One job on one worker. Jobs and workers count from 0.
struct Run {
    std::size_t job;
    std::size_t worker;
=======
// One job on all of its workers. Jobs and workers count from 0.
struct Run {
    std::size_t job;
    std::vector<std::size_t> workers;
>>>>>>>
<<<<<<<
    BadDuration,
=======
    BadDuration,
    BadCrew,
    TooFewWorkers,
>>>>>>>
=== plan.cpp
<<<<<<<

// What every worker and every job is doing. A busy worker has a run.
struct State {
    std::vector<std::optional<Run>> workers;
    std::vector<bool> started;
    std::vector<bool> finished;
=======
#include <utility>

// The job of a busy worker and the time when it ends.
struct Task {
    std::size_t job;
    int end;
};

// What every worker and every job is doing. A busy worker has a task.
struct State {
    std::vector<std::optional<Task>> workers;
    std::vector<bool> started;
    std::vector<bool> finished;
};

// The first job that has to wait: the workers it needs and the earliest time when it can start.
struct Claim {
    std::size_t crew;
    int start;
>>>>>>>
<<<<<<<
        std::vector<std::optional<Run>>(project.workers),
=======
        std::vector<std::optional<Task>>(project.workers),
>>>>>>>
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
=======
// Count the workers that are free at a time, now or later, if no other job starts.
static std::size_t count_free(const std::vector<std::optional<Task>> &workers, int time) {
    return std::ranges::count_if(workers,
                                 [time](const auto &task) { return !task || task->end <= time; });
}

// Find out when a job can start that needs more workers than are free now.
static Claim make_claim(const std::vector<std::optional<Task>> &workers, std::size_t crew) {
    int start = std::numeric_limits<int>::max();
    for (const auto &task : workers) {
        if (task && count_free(workers, task->end) >= crew) {
            start = std::min(start, task->end);
        }
    }
    return Claim{crew, start};
}

// Check whether a job can start now without delaying the one that waits.
static bool respects(const std::optional<Claim> &claim,
                     const std::vector<std::optional<Task>> &workers, std::size_t crew, int end) {
    return !claim || end <= claim->start || count_free(workers, claim->start) >= claim->crew + crew;
}

// Give a task to the free workers with the lowest numbers. Return these workers.
static std::vector<std::size_t> assign(Task task, std::size_t crew,
                                       std::vector<std::optional<Task>> &workers) {
    std::vector<std::size_t> chosen;
    for (std::size_t i = 0; i < workers.size(); ++i) {
        if (chosen.size() < crew && !workers[i]) {
            workers[i] = task;
            chosen.push_back(i);
        }
    }
    return chosen;
}

// Start the ready jobs in the order of the file. The first one that has to wait gets a claim.
static void start_jobs(const Project &project, const std::vector<std::vector<std::size_t>> &needs,
                       int now, State &state, std::vector<Run> &runs) {
    std::optional<Claim> claim;
>>>>>>>
<<<<<<<
        auto worker = find_worker(state.workers);
        if (!worker) {
            return;
        }
        Run run{i, *worker, now, now + project.jobs[i].minutes};
        state.workers[*worker] = run;
        state.started[i] = true;
        runs.push_back(run);
=======
        std::size_t crew = project.jobs[i].crew;
        int end = now + project.jobs[i].minutes;
        if (count_free(state.workers, now) < crew) {
            if (!claim) {
                claim = make_claim(state.workers, crew);
            }
        } else if (respects(claim, state.workers, crew, end)) {
            auto workers = assign(Task{i, end}, crew, state.workers);
            state.started[i] = true;
            runs.push_back(Run{i, std::move(workers), now, end});
        }
>>>>>>>
<<<<<<<
static int next_end(const std::vector<std::optional<Run>> &workers) {
    int end = std::numeric_limits<int>::max();
    for (const auto &run : workers) {
        if (run) {
            end = std::min(end, run->end);
=======
static int next_end(const std::vector<std::optional<Task>> &workers) {
    int end = std::numeric_limits<int>::max();
    for (const auto &task : workers) {
        if (task) {
            end = std::min(end, task->end);
>>>>>>>
<<<<<<<
            state.finished[worker->job] = true;
            worker.reset();
            ++count;
=======
            // A job with several workers counts only once.
            if (!state.finished[worker->job]) {
                ++count;
            }
            state.finished[worker->job] = true;
            worker.reset();
>>>>>>>
=== reader.cpp
<<<<<<<
// Read the list of names at the end of a job line. It can be missing.
static std::expected<std::vector<std::string_view>, Bad>
read_names(std::size_t line, const std::vector<std::string_view> &fields) {
    if (fields.size() == 3) {
        return {};
    }
    auto names = split(fields[4], ',');
=======
// Read the number of workers that a job needs, such as x3.
static std::expected<std::size_t, Bad> read_crew(std::size_t line, std::string_view text,
                                                 std::size_t workers) {
    if (text.size() != 2 || text[1] < '1' || text[1] > '9') {
        return std::unexpected(Bad{line, Reason::BadCrew});
    }
    std::size_t crew = text[1] - '0';
    if (crew > workers) {
        return std::unexpected(Bad{line, Reason::TooFewWorkers});
    }
    return crew;
}

// Read the list of names behind the word after, which is the field at. Both can be missing.
static std::expected<std::vector<std::string_view>, Bad>
read_names(std::size_t line, const std::vector<std::string_view> &fields, std::size_t at) {
    if (fields.size() == at) {
        return {};
    }
    auto names = split(fields[at + 1], ',');
>>>>>>>
<<<<<<<
// Read a line such as job test 20m after build,docs.
static std::expected<Job, Bad> read_job(std::size_t line,
                                        const std::vector<std::string_view> &fields) {
    if (fields.size() != 3 && (fields.size() != 5 || fields[3] != "after")) {
=======
// Read a line such as job test 20m x2 after build,docs.
static std::expected<Job, Bad>
read_job(std::size_t line, const std::vector<std::string_view> &fields, std::size_t workers) {
    bool has_crew = fields.size() > 3 && fields[3].starts_with('x');
    std::size_t at = has_crew ? 4 : 3;
    if (fields.size() != at && (fields.size() != at + 2 || fields[at] != "after")) {
>>>>>>>
<<<<<<<
    auto after = read_names(line, fields);
=======
    std::size_t crew = 1;
    if (has_crew) {
        auto found = read_crew(line, fields[3], workers);
        if (!found) {
            return std::unexpected(found.error());
        }
        crew = *found;
    }
    auto after = read_names(line, fields, at);
>>>>>>>
<<<<<<<
    return Job{line, fields[1], *minutes, *std::move(after)};
=======
    return Job{line, fields[1], *minutes, crew, *std::move(after)};
>>>>>>>
<<<<<<<
            auto job = read_job(line, fields);
=======
            auto job = read_job(line, fields, workers.value_or(1));
>>>>>>>
=== report.cpp
<<<<<<<
#include <print>
=======
#include <format>
#include <print>
#include <string>

// Show the numbers of the workers, such as worker 2 or workers 1,3,4.
static std::string show_workers(const std::vector<std::size_t> &workers) {
    std::string text = workers.size() == 1 ? "worker " : "workers ";
    for (std::size_t i = 0; i < workers.size(); ++i) {
        text += std::format("{}{}", i > 0 ? "," : "", workers[i] + 1);
    }
    return text;
}
>>>>>>>
<<<<<<<
        std::println("{} to {} on worker {}: {}", show_time(run.start), show_time(run.end),
                     run.worker + 1, project.jobs[run.job].name);
        end = std::max(end, run.end);
        work += run.end - run.start;
=======
        std::println("{} to {} on {}: {}", show_time(run.start), show_time(run.end),
                     show_workers(run.workers), project.jobs[run.job].name);
        end = std::max(end, run.end);
        work += (run.end - run.start) * static_cast<int>(run.workers.size());
>>>>>>>
=== report.hpp
<<<<<<<
// Print a line for each run. Then print the end of the last one and the sum of all durations.
=======
// Print a line for each run. Then print the end of the last one and the work of all workers.
>>>>>>>
''',
    "go": r'''
=== main.go
<<<<<<<
		BadJob:              "expected job NAME DURATION or job NAME DURATION after NAMES",
		BadName:             "bad job name",
		BadDuration:         "bad duration",
=======
		BadJob:              "expected job NAME DURATION [xN] [after NAMES]",
		BadName:             "bad job name",
		BadDuration:         "bad duration",
		BadCrew:             "bad crew size",
		TooFewWorkers:       "not enough workers",
>>>>>>>
=== model.go
<<<<<<<
// A job waits until all the jobs named in after have finished.
=======
// A job waits until all the jobs named in after have finished. It needs crew workers at once.
>>>>>>>
<<<<<<<
	minutes int
=======
	minutes int
	crew    int
>>>>>>>
<<<<<<<
// One job on one worker. Jobs and workers count from 0.
type Run struct {
	job    int
	worker int
	start  int
	end    int
=======
// One job on all of its workers. Jobs and workers count from 0.
type Run struct {
	job     int
	workers []int
	start   int
	end     int
>>>>>>>
<<<<<<<
	BadDuration
=======
	BadDuration
	BadCrew
	TooFewWorkers
>>>>>>>
=== plan.go
<<<<<<<
// What every worker and every job is doing. A busy worker has a run.
type State struct {
	workers  []*Run
	started  []bool
	finished []bool
=======
// The job of a busy worker and the time when it ends.
type Task struct {
	job int
	end int
}

// What every worker and every job is doing. A busy worker has a task.
type State struct {
	workers  []*Task
	started  []bool
	finished []bool
}

// The first job that has to wait: the workers it needs and the earliest time when it can start.
type Claim struct {
	crew  int
	start int
>>>>>>>
<<<<<<<
		workers:  make([]*Run, project.workers),
=======
		workers:  make([]*Task, project.workers),
>>>>>>>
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
=======
// Count the workers that are free at a time, now or later, if no other job starts.
func countFree(workers []*Task, time int) int {
	count := 0
	for _, task := range workers {
		if task == nil || task.end <= time {
			count++
		}
	}
	return count
}

// Find out when a job can start that needs more workers than are free now.
func makeClaim(workers []*Task, crew int) *Claim {
	start := math.MaxInt
	for _, task := range workers {
		if task != nil && countFree(workers, task.end) >= crew {
			start = min(start, task.end)
		}
	}
	return &Claim{crew, start}
}

// Check whether a job can start now without delaying the one that waits.
func respects(claim *Claim, workers []*Task, crew, end int) bool {
	return claim == nil || end <= claim.start || countFree(workers, claim.start) >= claim.crew+crew
}

// Give a task to the free workers with the lowest numbers. Return these workers.
func assign(task Task, crew int, workers []*Task) []int {
	var chosen []int
	for i, worker := range workers {
		if len(chosen) < crew && worker == nil {
			workers[i] = &task
			chosen = append(chosen, i)
		}
	}
	return chosen
}

// Start the ready jobs in the order of the file. The first one that has to wait gets a claim.
func startJobs(project Project, needs [][]int, now int, state *State, runs []Run) []Run {
	var claim *Claim
>>>>>>>
<<<<<<<
		worker, ok := findWorker(state.workers)
		if !ok {
			break
		}
		run := Run{i, worker, now, now + job.minutes}
		state.workers[worker] = &run
		state.started[i] = true
		runs = append(runs, run)
=======
		end := now + job.minutes
		if countFree(state.workers, now) < job.crew {
			if claim == nil {
				claim = makeClaim(state.workers, job.crew)
			}
		} else if respects(claim, state.workers, job.crew, end) {
			workers := assign(Task{i, end}, job.crew, state.workers)
			state.started[i] = true
			runs = append(runs, Run{i, workers, now, end})
		}
>>>>>>>
<<<<<<<
func nextEnd(workers []*Run) int {
	end := math.MaxInt
	for _, run := range workers {
		if run != nil {
			end = min(end, run.end)
=======
func nextEnd(workers []*Task) int {
	end := math.MaxInt
	for _, task := range workers {
		if task != nil {
			end = min(end, task.end)
>>>>>>>
<<<<<<<
	for i, run := range state.workers {
		if run != nil && run.end == now {
			state.finished[run.job] = true
			state.workers[i] = nil
			count++
=======
	for i, task := range state.workers {
		if task != nil && task.end == now {
			// A job with several workers counts only once.
			if !state.finished[task.job] {
				count++
			}
			state.finished[task.job] = true
			state.workers[i] = nil
>>>>>>>
=== reader.go
<<<<<<<
// Read the list of names at the end of a job line. It can be missing.
func readNames(line int, fields []string) ([]string, error) {
	if len(fields) == 3 {
		return nil, nil
	}
	names := strings.Split(fields[4], ",")
=======
// Read the number of workers that a job needs, such as x3.
func readCrew(line int, text string, workers int) (int, error) {
	if len(text) != 2 || text[1] < '1' || text[1] > '9' {
		return 0, Bad{line: line, reason: BadCrew}
	}
	crew := int(text[1] - '0')
	if crew > workers {
		return 0, Bad{line: line, reason: TooFewWorkers}
	}
	return crew, nil
}

// Read the list of names behind the word after, which is the field at. Both can be missing.
func readNames(line int, fields []string, at int) ([]string, error) {
	if len(fields) == at {
		return nil, nil
	}
	names := strings.Split(fields[at+1], ",")
>>>>>>>
<<<<<<<
// Read a line such as job test 20m after build,docs.
func readJob(line int, fields []string) (Job, error) {
	if len(fields) != 3 && (len(fields) != 5 || fields[3] != "after") {
=======
// Read a line such as job test 20m x2 after build,docs.
func readJob(line int, fields []string, workers int) (Job, error) {
	hasCrew, at := false, 3
	if len(fields) > 3 && strings.HasPrefix(fields[3], "x") {
		hasCrew, at = true, 4
	}
	if len(fields) != at && (len(fields) != at+2 || fields[at] != "after") {
>>>>>>>
<<<<<<<
	after, err := readNames(line, fields)
=======
	crew := 1
	if hasCrew {
		size, err := readCrew(line, fields[3], workers)
		if err != nil {
			return Job{}, err
		}
		crew = size
	}
	after, err := readNames(line, fields, at)
>>>>>>>
<<<<<<<
	return Job{line, fields[1], minutes, after}, nil
=======
	return Job{line, fields[1], minutes, crew, after}, nil
>>>>>>>
<<<<<<<
			job, err := readJob(line, fields)
=======
			job, err := readJob(line, fields, project.workers)
>>>>>>>
=== report.go
<<<<<<<
import "fmt"

// Print a line for each run. Then print the end of the last one and the sum of all durations.
=======
import (
	"fmt"
	"strconv"
	"strings"
)

// Show the numbers of the workers, such as worker 2 or workers 1,3,4.
func showWorkers(workers []int) string {
	numbers := make([]string, len(workers))
	for i, worker := range workers {
		numbers[i] = strconv.Itoa(worker + 1)
	}
	word := "workers"
	if len(workers) == 1 {
		word = "worker"
	}
	return word + " " + strings.Join(numbers, ",")
}

// Print a line for each run. Then print the end of the last one and the work of all workers.
>>>>>>>
<<<<<<<
		fmt.Printf("%s to %s on worker %d: %s\n", showTime(run.start), showTime(run.end), run.worker+1, name)
		end = max(end, run.end)
		work += run.end - run.start
=======
		fmt.Printf("%s to %s on %s: %s\n", showTime(run.start), showTime(run.end), showWorkers(run.workers), name)
		end = max(end, run.end)
		work += (run.end - run.start) * len(run.workers)
>>>>>>>
''',
}

CASES = {
    "everyone lifts": b"start 8:00\nworkers 3\njob pack 45m\njob lift 30m x2\njob move 2h x3 after pack,lift\njob clean 20m x1\n",
    "a short job overtakes": b"workers 3\njob a 1h x2\njob b 30m x3\njob c 1h\njob d 5m\n",
    "a long job has to wait": b"workers 3\njob a 1h x2\njob b 30m x3\njob c 1h01m\njob d 5m x2\n",
    "enough workers for both": b"start 9:00\nworkers 5\njob a 20m x3\njob b 1h x4\njob c 2h x2\njob d 3h\njob e 4h\njob f 20m\n",
    "a small job uses up the room": b"workers 6\njob a 10m x2\njob b 30m x2\njob c 1h x3\njob d 2h x1\njob e 2h x1\njob f 10m x1\n",
    "a short job leaves the room to the next": b"workers 5\njob a 20m x3\njob b 1h x4\njob c 20m\njob d 3h\n",
    "workers that come back one by one": b"workers 4\njob a 10m\njob b 20m\njob c 40m\njob d 15m x3\njob e 25m\njob f 20m\n",
    "only the first waiting job is protected": b"workers 4\njob a 1h x2\njob b 10m x3\njob c 10m x4\njob d 5h x1\njob e 1h x1\n",
    "too big for the free workers but not the next": b"workers 4\njob a 30m x3\njob b 10m x2\njob c 30m x2\njob d 9h\njob e 1h\n",
    "an earlier job comes back first": b"workers 3\njob d 1h x2 after a\njob a 10m\njob b 30m\njob c 10m x3\njob e 20m\njob f 5m x2\n",
    "jobs of a crew end together": b"workers 9\nstart 23:00\njob a 1h x9\njob b 24h x5 after a\njob c 24h x4 after a\njob d 1m x9 after b,c\n",
    "gaps between the workers": b"workers 6\njob a 10m\njob b 1h\njob c 10m x2\njob d 1h\njob e 30m x4\njob f 10m\n",
    "one worker does it all": b"job a 5m x1\njob b 1h x1 after a\n",
    "no workers line": b"job a 5m\njob b 5m x2\n",
    "crew before dependencies": b"workers 2\njob a 5m x3 after B\n",
    "duration before crew": b"workers 2\njob a 60m x0\n",
    "crew of zero": b"workers 9\njob a 5m x9\njob b 5m x0 after a,b,c,d,e,f,g,h,i,j,k\n",
    "crew of ten": b"workers 2\njob a 5m x10\n",
    "crew without a number": b"job a 5m x after a\n",
    "crew without an x": b"workers 3\njob a 5m 2 after b\n",
    "crew after the names": b"workers 3\njob a 5m after b x2\n",
    "two crews": b"workers 3\njob A 5m x2 x2\n",
    "crew without names": b"workers 3\njob a 5m x2 after\n",
    "a job called x": b"workers 2\njob x 5m after xx\njob xx 5m x2\n",
}


def crew_job(fields, workers):
    """Read a job line. Return what is wrong with it, or its name, minutes, dependencies and crew."""
    size = fields.pop(3) if len(fields) > 3 and fields[3].startswith(b"x") else b"x1"
    answer = job(fields)
    if isinstance(answer, str) and answer.startswith("expected"):
        return "expected job NAME DURATION [xN] [after NAMES]"
    if answer in ("bad job name", "bad duration"):
        return answer
    if not re.fullmatch(rb"x[1-9]", size):
        return "bad crew size"
    if int(size[1:]) > workers:
        return "not enough workers"
    return answer if isinstance(answer, str) else (*answer, int(size[1:]))


def read_crews(data):
    """Return the start time, the number of workers and the jobs with their lines. Raise a ValueError with the first bad line."""
    lines = data.split(b"\n")
    first = next((i for i, text in enumerate(lines) if text.split(b" ")[0] == b"job"), len(lines))
    start, workers, _ = read(b"\n".join(lines[:first]))
    jobs = []
    for line, text in enumerate(lines[first:], first + 1):
        if not text or text.startswith(b"#"):
            continue
        fields = text.split(b" ")
        if fields[0] in (b"start", b"workers"):
            answer = "settings must come before the first job"
        elif fields[0] != b"job":
            answer = "expected start, workers or job"
        else:
            answer = "more than 200 jobs" if len(jobs) == 200 else crew_job(fields, workers)
        if isinstance(answer, str):
            raise ValueError(f"line {line}: {answer}\n")
        jobs.append((line, *answer))
    return start, workers, jobs


def earliest(now, workers, runs, crew):
    """Return the first time from now on when enough workers are free."""
    return min(time for time in [now, *(end for _, end, _ in runs.values())]
               if time >= now and workers - sum(len(team) for _, end, team in runs.values() if end > time) >= crew)


def schedule(start, workers, jobs):
    """Return a (start, end, team) for each name, in the order of starting."""
    now, runs = start, {}
    while len(runs) < len(jobs):
        waiting = None
        for _, name, minutes, after, crew in jobs:
            if name in runs or not all(other in runs and runs[other][1] <= now for other in after):
                continue
            free = set(range(1, workers + 1)).difference(*(team for _, end, team in runs.values() if end > now))
            if len(free) < crew:
                waiting = waiting or (crew, earliest(now, workers, runs, crew))
                continue
            runs[name] = now, now + minutes, sorted(free)[:crew]
            if waiting and earliest(now, workers, runs, waiting[0]) > waiting[1]:
                del runs[name]
        now = min(end for _, end, _ in runs.values() if end > now)
    return runs


def model(data):
    try:
        start, workers, jobs = read_crews(data)
        check([entry[:4] for entry in jobs])
    except ValueError as error:
        return str(error), 1
    runs = schedule(start, workers, jobs)
    lines = [f"{clock(begin)} to {clock(end)} on worker{'s' * (len(team) > 1)} {','.join(map(str, team))}: {name}\n" for name, (begin, end, team) in runs.items()]
    end = max([start, *(end for _, end, _ in runs.values())])
    work = sum((end - begin) * len(team) for begin, end, team in runs.values())
    return "".join(lines) + f"done at {clock(end)} after {length(work)} of work\n", 0


def random_case(rng):
    if rng.random() < 0.15:
        # Every old rule still counts, also next to a crew.
        lines = old_case(rng).split(b"\n")
        return b"\n".join(re.sub(rb"^(job \S+ \S+)", rb"\1 x%d" % rng.choice([1, 1, 2]), line) if rng.random() < 0.3 else line for line in lines)
    workers = rng.choice([1, 2, 3, 3, 4, 4, 5, 6, 9])
    lines = [b"workers %d" % workers] if workers > 1 or rng.random() < 0.5 else []
    if rng.random() < 0.4:
        lines.insert(rng.randrange(len(lines) + 1), b"start %d:%02d" % (rng.choice([0, 8, 22, 23]), rng.choice([0, 30])))
    names = rng.sample([b"a", b"b", b"c", b"d", b"e", b"f", b"g", b"x", b"pack", b"lift"], rng.randrange(3, 10))
    order = rng.sample(names, len(names))
    for name in names:
        # Lengths that add up to each other, so that jobs often end at the same time or just before it.
        line = b"job %b %b" % (name, rng.choice([b"5m", b"10m", b"10m", b"15m", b"20m", b"30m", b"30m", b"40m", b"1h", b"1h30m", b"24h"]))
        crew = rng.randrange(1, workers + 1) if rng.random() < 0.5 else rng.randrange(1, min(workers, 3) + 1)
        if crew > 1 or rng.random() < 0.2:
            line += b" x%d" % crew
        others = order[:order.index(name)]
        if others and rng.random() < 0.25:
            line += b" after " + b",".join(rng.choices(others, k=rng.choice([1, 1, 2])))
        lines.append(line)
    wrong = rng.random()
    if wrong < 0.3:
        # Replace one of the job lines by one that is wrong, or almost.
        i = rng.randrange(len(lines) - len(names), len(lines))
        start = b"job %b %b" % (rng.choice([b"z"] * 6 + [b"Z"]), rng.choice([b"5m"] * 6 + [b"5"]))
        end = rng.choice([b"", b"", b" after %b" % names[0], b" after b,", b" after b,c,d,e,f,g,h,i,j,k,l"])
        if wrong < 0.1:
            lines[i] = start + rng.choice([b" x0", b" x", b" x10", b" x2x", b" xx", b" x:", b" x 2", b" x+1", b" x02"]) + end
        elif wrong < 0.2:
            lines[i] = start + b" x%d" % min(workers + rng.choice([1, 1, 2]), 9) + end
        else:
            lines[i] = start + rng.choice([b" 2", b" X2", b" 2x", b"  x2", b" x2 x2", b" x2 ", b" after", b" x1 after", b" x1 before y", b" after y x1", b" after x1"])
            lines[i] += rng.choice([b"", b"", end])
    return b"\n".join(lines) + rng.choice([b"", b"\n"])
