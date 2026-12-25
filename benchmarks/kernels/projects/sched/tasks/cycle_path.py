"""Report all problems with the job names instead of the first one, and print whole cycles."""

from ..cases import model as plan, read

TASK = """
Report all problems with the job names, one per line. A bad line still stops the program, with that error alone.

If all lines are fine, two checks go through the jobs in file order, one after the other. The second runs even if the first finds something.

- For each job whose name an earlier job has: `line 7: repeated job build, first on line 3`, the line of the first job of that name.
- For each job, its unknown names in one error: `line 4: unknown job lint, pack`, each name once, in the order of its list. Then, once, `line 4: job test depends on itself` if the list contains the job's own name.

Only if both find nothing, look for cycles. This replaces `job NAME can never start`. Take the first job in the file that is part of a cycle, not just waiting for one. Report its line and the shortest cycle through it: `line 2: cycle a -> c -> b -> a`. Each job is followed by one it depends on. Among equally short cycles, the job higher up in the file wins at the first place where they differ. Go on with the next job that is part of a cycle but of none reported yet. Its cycle may share jobs with those.
"""

SOLUTION = {
    "slop": r'''
=== graph.slop
<<<<<<<
use model.{Bad,Job,Reason}
=======
use model.{Bad,Job,Reason,Repeat}
>>>>>>>
<<<<<<<
// Report the first job whose name an earlier job already has.
fn check_names(in jobs:Vec[Job])->Result[Unit,Bad] = {
  for i in 0..jobs.len {
    let name=jobs[i].name
    if find(jobs,name)!=Some(i) { return Err(Bad(jobs[i].line,RepeatedJob(name))) }
  }
  Ok()
}

// Turn the dependencies of one job into job numbers.
fn find_needs(in jobs:Vec[Job],job:usize)->Result[Vec[usize],Bad] = {
  let mut needs=Vec[usize]()
=======
// Check whether a list has this item.
fn has[T:Copy](in list:Vec[T],item:T)->Bool = {
  for i in 0..list.len {
    if list[i]==item { return true }
  }
  false
}

// Put all names into one text, with a separator between them.
fn join(in names:Vec[Bytes],separator:Bytes)->Bytes = {
  let mut text=byte_vec()
  for i in 0..names.len {
    if i>0 { vec_extend(mut text,separator) }
    vec_extend(mut text,names[i])
  }
  vec_bytes(text)
}

// Report every job whose name an earlier job already has.
fn check_names(in jobs:Vec[Job],mut errors:Vec[Bad])->Unit = {
  for i in 0..jobs.len {
    let name=jobs[i].name
    match find(jobs,name) {
      None => (),
      Some(first) => {
        if first<i { errors.push(Bad(jobs[i].line,RepeatedJob(Repeat(name,jobs[first].line)))) }
      }
    }
  }
}

// Turn the dependencies of one job into job numbers. Report the names that can't be used.
fn find_needs(in jobs:Vec[Job],job:usize,mut errors:Vec[Bad])->Vec[usize] = {
  let mut needs=Vec[usize]()
  let mut unknown=Vec[Bytes]()
>>>>>>>
<<<<<<<
      None => { return Err(Bad(jobs[job].line,UnknownJob(name))) },
      Some(need) => {
        if need==job { return Err(Bad(jobs[job].line,SelfDependency(name))) }
        needs.push(need)
      }
    }
  }
  Ok(move(needs))
=======
      None => { if !has(unknown,name) { unknown.push(name) } },
      Some(need) => needs.push(need)
    }
  }
  if unknown.len>0 { errors.push(Bad(jobs[job].line,UnknownJobs(join(unknown,", ")))) }
  // Compare the names, because an earlier job can have the same one.
  let name=jobs[job].name
  if has(jobs[job].after,name) { errors.push(Bad(jobs[job].line,SelfDependency(name))) }
  move(needs)
>>>>>>>
<<<<<<<
// Find the first job that is part of a cycle or has to wait for one.
fn find_stuck(in needs:Vec[Vec[usize]])->Option[usize] = {
  let mut finished=Vec[Bool]()
  for i in 0..needs.len { finished.push(false) }
  // Each round finishes at least one more job, unless only stuck ones are left.
  for round in 0..needs.len {
    for i in 0..needs.len {
      if is_ready(needs[i],finished) { finished.set(i,true) }
    }
  }
  for i in 0..needs.len {
    if !finished[i] { return Some(i) }
  }
  None
}

// Check all names and return the numbers of the jobs that each job depends on.
pub fn link_jobs(in jobs:Vec[Job])->Result[Vec[Vec[usize]],Bad] = {
  check_names(jobs)?
  let mut needs=Vec[Vec[usize]]()
  for i in 0..jobs.len { needs.push(find_needs(jobs,i)?) }
  match find_stuck(needs) {
    None => Ok(move(needs)),
    Some(job) => Err(Bad(jobs[job].line,Stuck(jobs[job].name)))
  }
}
=======
// Count the steps from each job to the goal. A step goes from a job to one of its dependencies.
// The number of jobs stands for no way at all, because every way is shorter than that.
fn count_steps(in needs:Vec[Vec[usize]],goal:usize)->Vec[usize] = {
  let mut steps=Vec[usize]()
  for i in 0..needs.len { steps.push(if i==goal then 0 else needs.len) }
  let mut changed=true
  // Each round finds the right number for at least one more job, unless all are right.
  for round in 0..needs.len {
    if !changed { break }
    changed=false
    for i in 0..needs.len {
      for j in 0..needs[i].len {
        let count=steps[needs[i][j]]+1
        if count<steps[i] {
          steps.set(i,count)
          changed=true
        }
      }
    }
  }
  move(steps)
}

// Find the dependency with the fewest steps to go. The first one in the file wins a tie.
fn find_next(in needs:Vec[usize],in steps:Vec[usize])->Option[usize] = {
  let mut next:Option[usize]=None
  let mut fewest=steps.len
  for i in 0..steps.len {
    if steps[i]<fewest && has(needs,i) {
      next=Some(i)
      fewest=steps[i]
    }
  }
  next
}

// Find the shortest way from a job back to itself and list its jobs, with this job at the end.
// The list is empty if there is no such way.
fn find_cycle(in needs:Vec[Vec[usize]],start:usize)->Vec[usize] = {
  let steps=count_steps(needs,start)
  let mut cycle=Vec[usize]()
  let mut at=start
  while cycle.len==0 || at!=start decreases needs.len-cycle.len {
    match find_next(needs[at],steps) {
      None => { break },
      Some(next) => {
        cycle.push(next)
        at=next
      }
    }
  }
  move(cycle)
}

// Report a cycle for every job that is part of one, but not of a cycle that is already reported.
fn check_cycles(in jobs:Vec[Job],in needs:Vec[Vec[usize]],mut errors:Vec[Bad])->Unit = {
  let mut reported=Vec[Bool]()
  for i in 0..jobs.len { reported.push(false) }
  for i in 0..jobs.len {
    if reported[i] { continue }
    let cycle=find_cycle(needs,i)
    if cycle.len==0 { continue }
    let mut names=Vec[Bytes]()
    names.push(jobs[i].name)
    for j in 0..cycle.len {
      names.push(jobs[cycle[j]].name)
      reported.set(cycle[j],true)
    }
    errors.push(Bad(jobs[i].line,Cycle(join(names," -> "))))
  }
}

// Check all names and return the numbers of the jobs that each job depends on. Report all errors.
pub fn link_jobs(in jobs:Vec[Job],mut errors:Vec[Bad])->Vec[Vec[usize]] = {
  check_names(jobs,mut errors)
  let mut needs=Vec[Vec[usize]]()
  for i in 0..jobs.len { needs.push(find_needs(jobs,i,mut errors)) }
  if errors.len==0 { check_cycles(jobs,needs,mut errors) }
  move(needs)
}
>>>>>>>
=== main.slop
<<<<<<<
  RepeatedJob(name) => {
    print_bytes("repeated job ")
    print_line(name)
  },
  UnknownJob(name) => {
    print_bytes("unknown job ")
    print_line(name)
=======
  RepeatedJob(repeat) => {
    print_bytes("repeated job ")
    print_bytes(repeat.name)
    print_bytes(", first on line ")
    print_num(repeat.first)
  },
  UnknownJobs(names) => {
    print_bytes("unknown job ")
    print_line(names)
>>>>>>>
<<<<<<<
  Stuck(name) => {
    print_bytes("job ")
    print_bytes(name)
    print_line(" can never start")
=======
  Cycle(names) => {
    print_bytes("cycle ")
    print_line(names)
>>>>>>>
<<<<<<<
// Read, check, plan and print. Nothing is printed before the whole file is fine.
fn run(src:Bytes)->Result[Unit,Bad] = {
  let project=read_project(src)?
  let needs=link_jobs(project.jobs)?
  let runs=plan(project,needs)
  report(project,runs)
  Ok()
}

fn main(in src:[u8])->usize = match run(src) {
  Ok => 0,
  Err(bad) => {
    print_bytes("line ")
    write_num(bad.line)
    print_bytes(": ")
    explain(bad.reason)
    1
  }
=======
// Read, check, plan and print. Return the errors. There is no plan unless the whole file is fine.
fn run(src:Bytes)->Vec[Bad] = {
  let mut errors=Vec[Bad]()
  match read_project(src) {
    Err(bad) => errors.push(bad),
    Ok(project) => {
      let needs=link_jobs(project.jobs,mut errors)
      if errors.len==0 {
        let runs=plan(project,needs)
        report(project,runs)
      }
    }
  }
  move(errors)
}

fn main(in src:[u8])->usize = {
  let errors=run(src)
  for i in 0..errors.len {
    print_bytes("line ")
    write_num(errors[i].line)
    print_bytes(": ")
    explain(errors[i].reason)
  }
  if errors.len==0 then 0 else 1
>>>>>>>
=== model.slop
<<<<<<<
// What is wrong with a line. The last four come with a job name.
pub type Reason =
  UnknownEntry | LateSetting | RepeatedSetting | BadStart | BadWorkers | TooManyJobs | BadJob
  | BadName | BadDuration | TooManyDependencies | BadDependency | RepeatedJob(Bytes)
  | UnknownJob(Bytes) | SelfDependency(Bytes) | Stuck(Bytes)
=======
// A name that an earlier job already has, and the line of that job.
pub type Repeat = {name:Bytes,first:usize}

// What is wrong with a line. The last four come with job names. Several names form one text.
pub type Reason =
  UnknownEntry | LateSetting | RepeatedSetting | BadStart | BadWorkers | TooManyJobs | BadJob
  | BadName | BadDuration | TooManyDependencies | BadDependency | RepeatedJob(Repeat)
  | UnknownJobs(Bytes) | SelfDependency(Bytes) | Cycle(Bytes)
>>>>>>>
''',
    "rs": r'''
=== graph.rs
<<<<<<<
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
=======
// Report every job whose name an earlier job already has.
fn check_names<'a>(jobs: &[Job<'a>], errors: &mut Vec<Bad<'a>>) {
    for (i, job) in jobs.iter().enumerate() {
        if let Some(first) = find(jobs, job.name)
            && first < i
        {
            let reason = Reason::RepeatedJob(job.name, jobs[first].line);
            errors.push(Bad(job.line, reason));
        }
    }
}

// Turn the dependencies of one job into job numbers. Report the names that can't be used.
fn find_needs<'a>(jobs: &[Job<'a>], job: &Job<'a>, errors: &mut Vec<Bad<'a>>) -> Vec<usize> {
    let mut needs = Vec::new();
    let mut unknown = Vec::new();
    for &name in &job.after {
        match find(jobs, name) {
            Some(need) => needs.push(need),
            None if unknown.contains(&name) => {}
            None => unknown.push(name),
        }
    }
    if !unknown.is_empty() {
        errors.push(Bad(job.line, Reason::UnknownJobs(unknown.join(", "))));
    }
    // Compare the names, because an earlier job can have the same one.
    if job.after.contains(&job.name) {
        errors.push(Bad(job.line, Reason::SelfDependency(job.name)));
    }
    needs
>>>>>>>
<<<<<<<
// Find the first job that is part of a cycle or has to wait for one.
fn find_stuck(needs: &[Vec<usize>]) -> Option<usize> {
    let mut finished = vec![false; needs.len()];
    // Each round finishes at least one more job, unless only stuck ones are left.
    for _ in needs {
        for (i, needs) in needs.iter().enumerate() {
            if is_ready(needs, &finished) {
                finished[i] = true;
=======
// Count the steps from each job to the goal. A step goes from a job to one of its dependencies.
// The number of jobs stands for no way at all, because every way is shorter than that.
fn count_steps(needs: &[Vec<usize>], goal: usize) -> Vec<usize> {
    let mut steps = vec![needs.len(); needs.len()];
    steps[goal] = 0;
    let mut changed = true;
    // Each round finds the right number for at least one more job, unless all are right.
    while changed {
        changed = false;
        for (i, needs) in needs.iter().enumerate() {
            for &need in needs {
                if steps[need] + 1 < steps[i] {
                    steps[i] = steps[need] + 1;
                    changed = true;
                }
>>>>>>>
<<<<<<<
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
=======
    steps
}

// Find the dependency with the fewest steps to go. The first one in the file wins a tie.
fn find_next(needs: &[usize], steps: &[usize]) -> Option<usize> {
    let mut next = None;
    let mut fewest = steps.len();
    for (i, &count) in steps.iter().enumerate() {
        if count < fewest && needs.contains(&i) {
            next = Some(i);
            fewest = count;
        }
    }
    next
}

// Find the shortest way from a job back to itself and list its jobs, with this job at the end.
// The list is empty if there is no such way.
fn find_cycle(needs: &[Vec<usize>], start: usize) -> Vec<usize> {
    let steps = count_steps(needs, start);
    let mut cycle = Vec::new();
    let mut at = start;
    while let Some(next) = find_next(&needs[at], &steps) {
        cycle.push(next);
        if next == start {
            break;
        }
        at = next;
    }
    cycle
}

// Report a cycle for every job that is part of one, but not of a cycle that is already reported.
fn check_cycles<'a>(jobs: &[Job<'a>], needs: &[Vec<usize>], errors: &mut Vec<Bad<'a>>) {
    let mut reported = vec![false; jobs.len()];
    for (i, job) in jobs.iter().enumerate() {
        if reported[i] {
            continue;
        }
        let cycle = find_cycle(needs, i);
        if cycle.is_empty() {
            continue;
        }
        let mut names = vec![job.name];
        for next in cycle {
            names.push(jobs[next].name);
            reported[next] = true;
        }
        errors.push(Bad(job.line, Reason::Cycle(names.join(" -> "))));
    }
}

// Check all names and return the numbers of the jobs that each job depends on. Report all errors.
pub fn link_jobs<'a>(jobs: &[Job<'a>]) -> Result<Vec<Vec<usize>>, Vec<Bad<'a>>> {
    let mut errors = Vec::new();
    check_names(jobs, &mut errors);
    let mut needs = Vec::new();
    for job in jobs {
        needs.push(find_needs(jobs, job, &mut errors));
    }
    if errors.is_empty() {
        check_cycles(jobs, &needs, &mut errors);
    }
    if errors.is_empty() {
        Ok(needs)
    } else {
        Err(errors)
    }
}
>>>>>>>
=== main.rs
<<<<<<<
        Reason::RepeatedJob(name) => println!("repeated job {name}"),
        Reason::UnknownJob(name) => println!("unknown job {name}"),
        Reason::SelfDependency(name) => println!("job {name} depends on itself"),
        Reason::Stuck(name) => println!("job {name} can never start"),
=======
        Reason::RepeatedJob(name, first) => println!("repeated job {name}, first on line {first}"),
        Reason::UnknownJobs(names) => println!("unknown job {names}"),
        Reason::SelfDependency(name) => println!("job {name} depends on itself"),
        Reason::Cycle(names) => println!("cycle {names}"),
>>>>>>>
<<<<<<<
// Read, check, plan and print. Nothing is printed before the whole file is fine.
fn run(src: &str) -> Result<(), Bad<'_>> {
    let project = read_project(src)?;
=======
// Read, check, plan and print. Return the errors. There is no plan unless the whole file is fine.
fn run(src: &str) -> Result<(), Vec<Bad<'_>>> {
    let project = read_project(src).map_err(|bad| vec![bad])?;
>>>>>>>
<<<<<<<
        Err(Bad(line, reason)) => {
            print!("line {line}: ");
            explain(reason);
=======
        Err(errors) => {
            for Bad(line, reason) in errors {
                print!("line {line}: ");
                explain(reason);
            }
>>>>>>>
=== model.rs
<<<<<<<
// What is wrong with a line. The last four come with a job name.
=======
// What is wrong with a line. The last four come with job names. Several names form one text.
>>>>>>>
<<<<<<<
    RepeatedJob(&'a str),
    UnknownJob(&'a str),
    SelfDependency(&'a str),
    Stuck(&'a str),
=======
    // The number is the line of the first job with this name.
    RepeatedJob(&'a str, usize),
    UnknownJobs(String),
    SelfDependency(&'a str),
    Cycle(String),
>>>>>>>
''',
    "cpp": r'''
=== graph.cpp
<<<<<<<
// Report the first job whose name an earlier job already has.
static std::expected<void, Bad> check_names(const std::vector<Job> &jobs) {
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        if (find(jobs, jobs[i].name) != i) {
            return std::unexpected(Bad{jobs[i].line, Reason::RepeatedJob, jobs[i].name});
        }
    }
    return {};
}

// Turn the dependencies of one job into job numbers.
static std::expected<std::vector<std::size_t>, Bad> find_needs(const std::vector<Job> &jobs,
                                                               std::size_t job) {
    std::vector<std::size_t> needs;
    for (auto name : jobs[job].after) {
        auto need = find(jobs, name);
        if (!need) {
            return std::unexpected(Bad{jobs[job].line, Reason::UnknownJob, name});
        }
        if (*need == job) {
            return std::unexpected(Bad{jobs[job].line, Reason::SelfDependency, name});
        }
        needs.push_back(*need);
=======
// Put all names into one text, with a separator between them.
static std::string join(const std::vector<std::string_view> &names, std::string_view separator) {
    std::string text;
    for (auto name : names) {
        if (!text.empty()) {
            text += separator;
        }
        text += name;
    }
    return text;
}

// Report every job whose name an earlier job already has.
static void check_names(const std::vector<Job> &jobs, std::vector<Bad> &errors) {
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        auto first = find(jobs, jobs[i].name);
        if (first && *first < i) {
            errors.push_back(
                {jobs[i].line, Reason::RepeatedJob, std::string(jobs[i].name), jobs[*first].line});
        }
    }
}

// Turn the dependencies of one job into job numbers. Report the names that can't be used.
static std::vector<std::size_t> find_needs(const std::vector<Job> &jobs, const Job &job,
                                           std::vector<Bad> &errors) {
    std::vector<std::size_t> needs;
    std::vector<std::string_view> unknown;
    for (auto name : job.after) {
        if (auto need = find(jobs, name)) {
            needs.push_back(*need);
        } else if (!std::ranges::contains(unknown, name)) {
            unknown.push_back(name);
        }
    }
    if (!unknown.empty()) {
        errors.push_back({job.line, Reason::UnknownJobs, join(unknown, ", ")});
    }
    // Compare the names, because an earlier job can have the same one.
    if (std::ranges::contains(job.after, job.name)) {
        errors.push_back({job.line, Reason::SelfDependency, std::string(job.name)});
>>>>>>>
<<<<<<<
// Find the first job that is part of a cycle or has to wait for one.
static std::optional<std::size_t> find_stuck(const std::vector<std::vector<std::size_t>> &needs) {
    std::vector<bool> finished(needs.size());
    // Each round finishes at least one more job, unless only stuck ones are left.
    for (std::size_t round = 0; round < needs.size(); ++round) {
        for (std::size_t i = 0; i < needs.size(); ++i) {
            if (is_ready(needs[i], finished)) {
                finished[i] = true;
=======
// Count the steps from each job to the goal. A step goes from a job to one of its dependencies.
// The number of jobs stands for no way at all, because every way is shorter than that.
static std::vector<std::size_t> count_steps(const std::vector<std::vector<std::size_t>> &needs,
                                            std::size_t goal) {
    std::vector<std::size_t> steps(needs.size(), needs.size());
    steps[goal] = 0;
    bool changed = true;
    // Each round finds the right number for at least one more job, unless all are right.
    while (changed) {
        changed = false;
        for (std::size_t i = 0; i < needs.size(); ++i) {
            for (std::size_t need : needs[i]) {
                if (steps[need] + 1 < steps[i]) {
                    steps[i] = steps[need] + 1;
                    changed = true;
                }
>>>>>>>
<<<<<<<
    for (std::size_t i = 0; i < needs.size(); ++i) {
        if (!finished[i]) {
            return i;
        }
    }
    return std::nullopt;
}

std::expected<std::vector<std::vector<std::size_t>>, Bad> link_jobs(const std::vector<Job> &jobs) {
    if (auto checked = check_names(jobs); !checked) {
        return std::unexpected(checked.error());
    }
    std::vector<std::vector<std::size_t>> needs;
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        auto found = find_needs(jobs, i);
        if (!found) {
            return std::unexpected(found.error());
        }
        needs.push_back(*std::move(found));
    }
    if (auto job = find_stuck(needs)) {
        return std::unexpected(Bad{jobs[*job].line, Reason::Stuck, jobs[*job].name});
=======
    return steps;
}

// Find the dependency with the fewest steps to go. The first one in the file wins a tie.
static std::optional<std::size_t> find_next(const std::vector<std::size_t> &needs,
                                            const std::vector<std::size_t> &steps) {
    std::optional<std::size_t> next;
    std::size_t fewest = steps.size();
    for (std::size_t i = 0; i < steps.size(); ++i) {
        if (steps[i] < fewest && std::ranges::contains(needs, i)) {
            next = i;
            fewest = steps[i];
        }
    }
    return next;
}

// Find the shortest way from a job back to itself and list its jobs, with this job at the end.
// The list is empty if there is no such way.
static std::vector<std::size_t> find_cycle(const std::vector<std::vector<std::size_t>> &needs,
                                           std::size_t start) {
    auto steps = count_steps(needs, start);
    std::vector<std::size_t> cycle;
    std::size_t at = start;
    while (auto next = find_next(needs[at], steps)) {
        cycle.push_back(*next);
        if (*next == start) {
            break;
        }
        at = *next;
    }
    return cycle;
}

// Report a cycle for every job that is part of one, but not of a cycle that is already reported.
static void check_cycles(const std::vector<Job> &jobs,
                         const std::vector<std::vector<std::size_t>> &needs,
                         std::vector<Bad> &errors) {
    std::vector<bool> reported(jobs.size());
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        if (reported[i]) {
            continue;
        }
        auto cycle = find_cycle(needs, i);
        if (cycle.empty()) {
            continue;
        }
        std::vector names{jobs[i].name};
        for (std::size_t next : cycle) {
            names.push_back(jobs[next].name);
            reported[next] = true;
        }
        errors.push_back({jobs[i].line, Reason::Cycle, join(names, " -> ")});
    }
}

std::expected<std::vector<std::vector<std::size_t>>, std::vector<Bad>>
link_jobs(const std::vector<Job> &jobs) {
    std::vector<Bad> errors;
    check_names(jobs, errors);
    std::vector<std::vector<std::size_t>> needs;
    for (const Job &job : jobs) {
        needs.push_back(find_needs(jobs, job, errors));
    }
    if (errors.empty()) {
        check_cycles(jobs, needs, errors);
    }
    if (!errors.empty()) {
        return std::unexpected(std::move(errors));
>>>>>>>
=== graph.hpp
<<<<<<<
// Check all names and return the numbers of the jobs that each job depends on.
std::expected<std::vector<std::vector<std::size_t>>, Bad> link_jobs(const std::vector<Job> &jobs);
=======
// Check all names and return the numbers of the jobs that each job depends on. Report all errors.
std::expected<std::vector<std::vector<std::size_t>>, std::vector<Bad>>
link_jobs(const std::vector<Job> &jobs);
>>>>>>>
=== main.cpp
<<<<<<<
#include <utility>
=======
#include <utility>
#include <vector>
>>>>>>>
<<<<<<<
        return std::format("repeated job {}", bad.name);
    case Reason::UnknownJob:
        return std::format("unknown job {}", bad.name);
    case Reason::SelfDependency:
        return std::format("job {} depends on itself", bad.name);
    case Reason::Stuck:
        return std::format("job {} can never start", bad.name);
=======
        return std::format("repeated job {}, first on line {}", bad.names, bad.first);
    case Reason::UnknownJobs:
        return std::format("unknown job {}", bad.names);
    case Reason::SelfDependency:
        return std::format("job {} depends on itself", bad.names);
    case Reason::Cycle:
        return std::format("cycle {}", bad.names);
>>>>>>>
<<<<<<<
// Read, check, plan and print. Nothing is printed before the whole file is fine.
static std::expected<void, Bad> run(std::string_view src) {
    auto project = read_project(src);
    if (!project) {
        return std::unexpected(project.error());
=======
// Read, check, plan and print. Return the errors. There is no plan unless the whole file is fine.
static std::expected<void, std::vector<Bad>> run(std::string_view src) {
    auto project = read_project(src);
    if (!project) {
        return std::unexpected(std::vector{project.error()});
>>>>>>>
<<<<<<<
        std::println("line {}: {}", done.error().line, explain(done.error()));
=======
        for (const Bad &bad : done.error()) {
            std::println("line {}: {}", bad.line, explain(bad));
        }
>>>>>>>
=== model.hpp
<<<<<<<
#include <cstddef>
=======
#include <cstddef>
#include <string>
>>>>>>>
<<<<<<<
// What is wrong with a line. The last four come with a job name.
=======
// What is wrong with a line. The last four come with job names. Several names form one text.
>>>>>>>
<<<<<<<
    UnknownJob,
    SelfDependency,
    Stuck,
=======
    UnknownJobs,
    SelfDependency,
    Cycle,
>>>>>>>
<<<<<<<
    std::string_view name = {};
=======
    std::string names = {};
    std::size_t first = 0; // The line of the first job with a repeated name.
>>>>>>>
''',
    "go": r'''
=== graph.go
<<<<<<<
package main
=======
package main

import (
	"errors"
	"slices"
	"strings"
)
>>>>>>>
<<<<<<<
// Report the first job whose name an earlier job already has.
func checkNames(jobs []Job) error {
	for i, job := range jobs {
		if first, _ := find(jobs, job.name); first != i {
			return Bad{line: job.line, reason: RepeatedJob, name: job.name}
		}
	}
	return nil
}

// Turn the dependencies of one job into job numbers.
func findNeeds(jobs []Job, job int) ([]int, error) {
	var needs []int
	for _, name := range jobs[job].after {
		need, ok := find(jobs, name)
		if !ok {
			return nil, Bad{line: jobs[job].line, reason: UnknownJob, name: name}
		}
		if need == job {
			return nil, Bad{line: jobs[job].line, reason: SelfDependency, name: name}
		}
		needs = append(needs, need)
	}
	return needs, nil
=======
// Report every job whose name an earlier job already has.
func checkNames(jobs []Job) error {
	var problems []error
	for i, job := range jobs {
		if first, _ := find(jobs, job.name); first < i {
			problems = append(problems, Bad{line: job.line, reason: RepeatedJob, names: job.name, first: jobs[first].line})
		}
	}
	return errors.Join(problems...)
}

// Turn the dependencies of one job into job numbers. Report the names that can't be used.
func findNeeds(jobs []Job, job Job) ([]int, error) {
	var needs []int
	var unknown []string
	for _, name := range job.after {
		need, ok := find(jobs, name)
		if ok {
			needs = append(needs, need)
		} else if !slices.Contains(unknown, name) {
			unknown = append(unknown, name)
		}
	}
	var problems []error
	if len(unknown) > 0 {
		problems = append(problems, Bad{line: job.line, reason: UnknownJobs, names: strings.Join(unknown, ", ")})
	}
	// Compare the names, because an earlier job can have the same one.
	if slices.Contains(job.after, job.name) {
		problems = append(problems, Bad{line: job.line, reason: SelfDependency, names: job.name})
	}
	return needs, errors.Join(problems...)
>>>>>>>
<<<<<<<
// Find the first job that is part of a cycle or has to wait for one.
func findStuck(needs [][]int) (int, bool) {
	finished := make([]bool, len(needs))
	// Each round finishes at least one more job, unless only stuck ones are left.
	for range needs {
		for i := range needs {
			if isReady(needs[i], finished) {
				finished[i] = true
=======
// Count the steps from each job to the goal. A step goes from a job to one of its dependencies.
// The number of jobs stands for no way at all, because every way is shorter than that.
func countSteps(needs [][]int, goal int) []int {
	steps := make([]int, len(needs))
	for i := range steps {
		steps[i] = len(needs)
	}
	steps[goal] = 0
	changed := true
	// Each round finds the right number for at least one more job, unless all are right.
	for changed {
		changed = false
		for i := range needs {
			for _, need := range needs[i] {
				if steps[need]+1 < steps[i] {
					steps[i] = steps[need] + 1
					changed = true
				}
>>>>>>>
<<<<<<<
	for i := range needs {
		if !finished[i] {
			return i, true
		}
	}
	return 0, false
}

// Check all names and return the numbers of the jobs that each job depends on.
func linkJobs(jobs []Job) ([][]int, error) {
	if err := checkNames(jobs); err != nil {
		return nil, err
	}
	var needs [][]int
	for i := range jobs {
		found, err := findNeeds(jobs, i)
		if err != nil {
			return nil, err
		}
		needs = append(needs, found)
	}
	if job, stuck := findStuck(needs); stuck {
		return nil, Bad{line: jobs[job].line, reason: Stuck, name: jobs[job].name}
=======
	return steps
}

// Find the dependency with the fewest steps to go. The first one in the file wins a tie.
func findNext(needs []int, steps []int) (int, bool) {
	next, fewest := 0, len(steps)
	for i, count := range steps {
		if count < fewest && slices.Contains(needs, i) {
			next, fewest = i, count
		}
	}
	return next, fewest < len(steps)
}

// Find the shortest way from a job back to itself and list its jobs, with this job at the end.
// The list is empty if there is no such way.
func findCycle(needs [][]int, start int) []int {
	steps := countSteps(needs, start)
	var cycle []int
	at := start
	for {
		next, ok := findNext(needs[at], steps)
		if !ok {
			return nil
		}
		cycle = append(cycle, next)
		if next == start {
			return cycle
		}
		at = next
	}
}

// Report a cycle for every job that is part of one, but not of a cycle that is already reported.
func checkCycles(jobs []Job, needs [][]int) error {
	var problems []error
	reported := make([]bool, len(jobs))
	for i, job := range jobs {
		if reported[i] {
			continue
		}
		cycle := findCycle(needs, i)
		if len(cycle) == 0 {
			continue
		}
		names := []string{job.name}
		for _, next := range cycle {
			names = append(names, jobs[next].name)
			reported[next] = true
		}
		problems = append(problems, Bad{line: job.line, reason: Cycle, names: strings.Join(names, " -> ")})
	}
	return errors.Join(problems...)
}

// Check all names and return the numbers of the jobs that each job depends on. Report all errors.
func linkJobs(jobs []Job) ([][]int, error) {
	problems := []error{checkNames(jobs)}
	var needs [][]int
	for _, job := range jobs {
		found, err := findNeeds(jobs, job)
		needs = append(needs, found)
		problems = append(problems, err)
	}
	if err := errors.Join(problems...); err != nil {
		return nil, err
	}
	if err := checkCycles(jobs, needs); err != nil {
		return nil, err
>>>>>>>
=== main.go
<<<<<<<
		RepeatedJob:         "repeated job " + bad.name,
		UnknownJob:          "unknown job " + bad.name,
		SelfDependency:      "job " + bad.name + " depends on itself",
		Stuck:               "job " + bad.name + " can never start",
=======
		RepeatedJob:         fmt.Sprintf("repeated job %s, first on line %d", bad.names, bad.first),
		UnknownJobs:         "unknown job " + bad.names,
		SelfDependency:      "job " + bad.names + " depends on itself",
		Cycle:               "cycle " + bad.names,
>>>>>>>
<<<<<<<
// Read, check, plan and print. Nothing is printed before the whole file is fine.
=======
// Read, check, plan and print. Return the errors. There is no plan unless the whole file is fine.
>>>>>>>
=== model.go
<<<<<<<
// What is wrong with a line. The last four come with a job name.
=======
// What is wrong with a line. The last four come with job names. Several names form one text.
>>>>>>>
<<<<<<<
	UnknownJob
	SelfDependency
	Stuck
=======
	UnknownJobs
	SelfDependency
	Cycle
>>>>>>>
<<<<<<<
	name   string
=======
	names  string
	first  int // The line of the first job with a repeated name.
>>>>>>>
''',
}

CASES = {
    "a cycle of three": b"job a 5m after c\njob b 5m after a\njob c 5m after b\n",
    "two repeated names": b"workers 2\njob a 5m\njob b 5m\njob b 10m\n\njob a 1h\n",
    "several unknown names on one line": b"job a 5m\njob b 5m after x,a,y\njob c 5m after z\n",
    "a plan without problems": b"start 8:00\nworkers 2\njob a 5m after b,c\njob b 10m\njob c 10m\n",
    "both checks find something": b"job b 5m after x\njob a 5m after y\njob b 5m after a,z\njob a 5m\n",
    "itself comes after unknown names": b"job a 5m after a,x\njob b 5m after y,b\n",
    "unknown names hide a cycle": b"job a 5m after b\njob b 5m after a\njob c 5m after x\n",
    "itself hides a cycle": b"job a 5m after b\njob b 5m after a,b\n",
    "a repeated name hides a cycle": b"job a 5m after b\njob b 5m after a\njob b 5m\n",
    "jobs that only wait for a cycle": b"# plan\njob z 5m after a\njob y 5m after z\n\njob a 5m after b\njob b 5m after c\njob c 5m after a\njob x 5m after c\n",
    "two cycles without a common job": b"job c 5m after d\njob a 5m after b\njob b 5m after a\njob d 5m after c,a\n",
    "a job between two cycles": b"job a 5m after b\njob b 5m after a\njob m 5m after b\njob c 5m after m,d\njob d 5m after c\n",
    "the shortest cycle through the first job": b"job a 5m after b,d\njob b 5m after c\njob c 5m after d\njob d 5m after a\n",
    "equally short, but listed in another order": b"job a 5m after d,c,b\njob b 5m after f\njob c 5m after e\njob d 5m after e\njob e 5m after a\njob f 5m after a\n",
    "equally short, with a dead end first": b"job a 5m after c,b,d\njob b 5m after f\njob c 5m after e\njob d 5m after e\njob e 5m after a\njob f 5m after b\n",
    "a difference at the second step": b"job a 5m after d\njob e 5m after a\njob b 5m after a\njob d 5m after c,b,e\njob c 5m after a\n",
    "a shorter cycle that isn't through the first job": b"job a 5m after b\njob b 5m after c\njob c 5m after b,a\n",
    "a second cycle through jobs of the first": b"job a 5m after b\njob b 5m after a,d\njob c 5m after a\njob d 5m after c\n",
    "a second cycle that begins later in the file than one of its jobs": b"job b 5m after d,a\njob a 5m after b\njob d 5m after a\n",
    "three times the same name": b"job a 5m\n\njob a 5m\njob a 5m\n",
    "the same unknown name twice": b"job a 5m after y,x,y,x\njob b 5m after y\n",
    "itself twice": b"job a 5m after a,b,a\njob b 5m\n",
    "itself with a repeated name": b"job a 5m\njob b 5m after a\njob a 5m after b,a\n",
    "the same dependency twice in a cycle": b"job b 5m after a,a\njob a 5m after b,b\n",
    "a bad line comes alone": b"job a 5m\njob a 5m after x,a\njob b 5h5m\njob c\n",
}


def find_cycle(needs, start):
    """Return the shortest cycle through a job, or None. Among equally short ones, the smaller job number wins where they first differ."""
    # All paths in the list have the same length and are in the right order. Only the first path to each job matters.
    paths, seen = [[start]], set()
    while paths:
        for path in paths:
            if start in needs[path[-1]]:
                return [*path, start]
        longer = []
        for path in paths:
            for other in sorted(needs[path[-1]] - seen):
                seen.add(other)
                longer.append([*path, other])
        paths = longer
    return None


def problems(jobs):
    """Return the line and the text of every problem with the names."""
    names = [name for _, name, _, _ in jobs]
    found = [(line, f"repeated job {name}, first on line {jobs[names.index(name)][0]}") for i, (line, name, _, _) in enumerate(jobs) if name in names[:i]]
    for line, name, _, after in jobs:
        if unknown := [other for other in dict.fromkeys(after) if other not in names]:
            found.append((line, f"unknown job {', '.join(unknown)}"))
        if name in after:
            found.append((line, f"job {name} depends on itself"))
    if found:
        return found
    needs, printed = [{names.index(other) for other in after} for _, _, _, after in jobs], set()
    for i, (line, *_) in enumerate(jobs):
        if i not in printed and (cycle := find_cycle(needs, i)):
            printed.update(cycle)
            found.append((line, f"cycle {' -> '.join(names[j] for j in cycle)}"))
    return found


def model(data):
    try:
        _, _, jobs = read(data)
    except ValueError as error:
        return str(error), 1
    if found := problems(jobs):
        return "".join(f"line {line}: {text}\n" for line, text in found), 1
    # There is nothing left to complain about, so the old rules make the plan.
    return plan(data)


def random_case(rng):
    names = rng.sample([b"a", b"b", b"c", b"d", b"e", b"f", b"wash", b"dry", b"fold", b"abcdefghijkl"], rng.choice([2, 3, 4, 5, 6, 7, 8]))
    kind = rng.choice(["plan", "names", "names", "names", "cycles", "cycles", "cycles", "cycles", "bad line"])
    order, wanted = rng.sample(names, len(names)), rng.choice([1, 1.5, 2])
    lines = []
    for name in names:
        # Without cycles, a hidden order says which jobs can be named after "after".
        others = [other for other in names if other != name] if kind == "cycles" else order[:order.index(name)]
        after = rng.choices(others, k=min(10, int(rng.expovariate(1 / wanted) + 0.5))) if others else []
        if kind == "names" and rng.random() < 0.3:
            after += rng.choices([b"x", b"y", b"z", name], k=rng.choice([1, 1, 2, 3]))
            rng.shuffle(after)
        lines.append(b"job %b %b" % (name, rng.choice([b"5m", b"10m", b"1h", b"2h30m"])) + (b" after " + b",".join(after[:10]) if after else b""))
    if kind == "names":
        for _ in range(rng.choice([0, 1, 1, 2])):
            # Repeat a name, on a line of its own or on the line of another job.
            i, name = rng.randrange(len(lines)), rng.choice(names)
            fields = rng.choice(lines).split(b" ")
            lines[i:i + rng.randrange(2)] = [b" ".join([b"job", name, *fields[2:]])]
    if kind == "bad line":
        lines.insert(rng.randrange(len(lines) + 1), rng.choice([b"job", b"job a 5m after", b"job a 60m", b"job A 5m", b"job b 5m after a,,b", b"start 8:00", b"cycle"]))
        lines.insert(rng.randrange(len(lines) + 1), rng.choice(lines))
    for _ in range(rng.choice([0, 0, 1, 2])):
        lines.insert(rng.randrange(len(lines) + 1), rng.choice([b"", b"#", b"# job a 5m"]))
    if rng.random() < 0.6:
        lines.insert(0, b"workers %d" % rng.randrange(1, 5))
    return b"\n".join(lines) + rng.choice([b"", b"\n"])
