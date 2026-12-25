r"""Plan a list of jobs for a few workers and print who does what and when.

The program reads a small file from stdin, checks it, plans all jobs and prints
the plan to stdout. It accepts any bytes, up to 16 MiB of them. That is as much as
Slop reads from stdin by default.

The file

- A newline ends a line. The last line doesn't need one. Lines count from 1.
- A line without any bytes is skipped, and so is a line that starts with #. Both
  still count. Every other line is split at each single space, so two spaces in
  a row, or a space at either end, make an empty field. A tab or a carriage
  return is an ordinary byte, which no field accepts.
- The first field decides what the line is. There are three kinds:
    start H:MM
    workers N
    job NAME DURATION, or job NAME DURATION after NAME,NAME,...
- "start" and "workers" are settings. Each can be left out, can occur once and
  has to come before the first job. Their order is free. Without them the plan
  starts at 0:00 and has 1 worker.
- H:MM is a time on day 1. The hour is 0 to 23 without a leading zero. The minute
  always has two digits, 00 to 59.
- N is one digit, 1 to 9.
- A name has 1 to 12 lowercase letters, a to z.
- A duration is minutes (1m to 59m), hours (1h to 99h) or hours and minutes (1h00m
  to 99h59m). The first number has no leading zero. Minutes after hours always
  have two digits, 00 to 59.
- The names after "after" are the jobs that have to finish first, separated by
  commas without spaces. They can come earlier or later in the file. There are 1
  to 10 of them. Naming the same job twice there is allowed, counts twice towards
  the 10 and changes nothing else.
- There are at most 200 jobs. A file without jobs is fine.

Errors

An error prints one line, "line N: REASON", and nothing else. The exit status is
then 1. Only the first error counts, in the order given here.

First the lines are read from top to bottom. The first bad line stops the program.
For each line, the checks come in this order:

- "expected start, workers or job" if the first field is something else.
- For "start" and "workers":
  "settings must come before the first job" if there is a job line above it,
  "repeated setting" if the same setting was already given, and then
  "expected start H:MM" or "expected workers N, with N from 1 to 9" if the line
  doesn't have exactly two fields or if the second one isn't right.
- For "job":
  "more than 200 jobs" if there are 200 job lines above it,
  "expected job NAME DURATION or job NAME DURATION after NAMES" if the line has
  neither three fields nor five fields with "after" as the fourth one,
  "bad job name",
  "bad duration",
  "more than 10 dependencies", counted before looking at any of the names, and
  "bad dependency name".

Then the names are checked, in three rounds. N is the line of the job in question.

- "repeated job NAME" for the first job in the file whose name an earlier job has.
- "unknown job NAME" if no job has the name of a dependency, and "job NAME depends
  on itself" if it is the job's own name. This round goes through the jobs in the
  order of the file and through the dependencies of each job in the order of its
  list. The first problem of either kind wins.
- "job NAME can never start" for the first job in the file that is part of a cycle
  or that depends on such a job, directly or through other jobs.

The plan

All times are whole minutes. The clock begins at the start time, and all workers,
numbered from 1, are free. Then these steps repeat until every job has finished:

1. Go through the jobs in the order of the file. A job is ready if it hasn't
   started and all of its dependencies have finished. As long as there is a free
   worker, each ready job starts now, on the free worker with the lowest number. It
   ends as many minutes later as its duration says.
2. Move the clock to the earliest end of the running jobs.
3. All jobs that end at this time finish, and their workers are free again.

So a worker that becomes free at some time can take a job at that same time, and a
job can start at the time when its last dependency ends. A ready job never waits
while a worker is free.

The output

One line per job, in the order in which they started. That is step 1's order for
jobs that start at the same time. Then one last line. The exit status is 0.

    START to END on worker N: NAME
    done at END after TOTAL of work

- A time on day 1 is printed as H:MM, such as 9:05. A later one has its day in
  front, such as "day 2 0:30" for half an hour past the first midnight. 24:00 is
  "day 2 0:00".
- The last line has the time when all jobs are done, which is the start time if there
  are none. TOTAL is the sum of all durations. It is printed like a duration, in the
  shortest form: "45m", "2h" or "1h05m". The hours can go past 99, and no work is "0m".
"""

import re

CASES = {
    "two workers": b"start 8:00\nworkers 2\njob fetch 45m\njob build 1h30m after fetch\njob docs 2h\njob test 20m after build,docs\n",
    "one worker by default": b"job wash 40m\njob dry 1h\njob fold 15m after dry\n",
    "dependencies later in the file": b"workers 2\njob ship 10m after pack,label\njob pack 30m after pick\njob label 5m\njob pick 1h05m\n",
    "comments and blank lines": b"# morning\n\nworkers 3\n#start 9:00\nstart 7:30\n\njob a 10m\n# job b 5m\njob c 2h after a",
    "past midnight": b"start 23:30\njob a 29m\njob b 1m\njob c 24h\njob d 99h59m\n",
    "no jobs": b"start 6:05\nworkers 4\n",
    "nothing at all": b"",
    "a small job overtakes a blocked one": b"workers 2\njob a 1h\njob b 20m after a\njob c 30m\njob d 10m\njob e 50m\n",
    "workers and dependents free at the same time": b"workers 3\njob d 5m after a,b\njob a 20m\njob b 20m\njob c 10m\njob e 10m\njob f 1h after c\njob g 3m\n",
    "lowest free worker": b"workers 9\njob a 30m\njob b 10m\njob c 20m\njob d 1h after c\njob e 1h after b\njob f 1h after a\njob g 5m after b\n",
    "same dependency twice": b"job a 1m after b,b\njob b 59m\n",
    "smallest and largest values": b"start 0:00\nworkers 1\njob a 1m\njob abcdefghijkl 1h00m\njob c 99h59m after a,a,a,a,a,a,a,a,a,a\n",
    "unknown entry": b"start 8:00\n job a 5m\n",
    "two spaces": b"job a  5m\n",
    "space at the end": b"workers 2 \n",
    "bad start": b"# x\nstart 08:00\n",
    "24:00 is too late": b"start 24:00\n",
    "ten workers": b"workers 10\n",
    "setting after a job": b"job a 5m\nworkers x\n",
    "repeated setting": b"start 8:00\nworkers 2\nstart 9:00 x\n",
    "bad name before bad duration": b"job a 5m\njob abcdefghijklm 60m\n",
    "bad duration before bad dependencies": b"job a 1h5m after B\n",
    "eleven dependencies": b"job a 5m after b,c,d,e,f,g,h,i,j,k,\n",
    "bad dependency name": b"job a 5m after b,\n",
    "200 jobs": b"".join(b"job %c%c 1h\n" % (97 + i // 26, 97 + i % 26) for i in range(200)),
    "201 jobs": b"".join(b"job %c%c 1h\n" % (97 + i // 26, 97 + i % 26) for i in range(200)) + b"job\n",
    "repeated name before unknown name": b"job a 5m after x\njob b 5m\n\njob b 1h\njob a 1h\n",
    "unknown name before itself": b"job a 5m after b\njob b 5m after a,c,b\njob d 1h after d\n",
    "itself before a cycle": b"job a 5m after b\njob b 5m after a\njob c 1h after b,c,x\n",
    "behind a cycle": b"job z 5m\njob a 5m after z,b\njob b 5m after c,z\njob c 5m after b\n",
    "bytes that aren't text": b"\xff\x00\r\n",
}
TIME = re.compile(rb"([0-9]|1[0-9]|2[0-3]):([0-5][0-9])")
DURATION = re.compile(rb"([1-9][0-9]?)h(?:([0-5][0-9])m)?|([1-5]?[0-9])m")
NAME = re.compile(rb"[a-z]{1,12}")


def minutes(text):
    """Return the length of a duration, or None."""
    found = DURATION.fullmatch(text)
    if not found or text == b"0m":
        return None
    hours, rest, only = found.groups()
    return int(hours or 0) * 60 + int(rest or only or 0)


def job(fields):
    """Read a job line. Return what is wrong with it, or its name, minutes and dependencies."""
    if len(fields) != 3 and not (len(fields) == 5 and fields[3] == b"after"):
        return "expected job NAME DURATION or job NAME DURATION after NAMES"
    if not NAME.fullmatch(fields[1]):
        return "bad job name"
    if not minutes(fields[2]):
        return "bad duration"
    after = fields[4].split(b",") if len(fields) == 5 else []
    if len(after) > 10:
        return "more than 10 dependencies"
    if not all(map(NAME.fullmatch, after)):
        return "bad dependency name"
    return fields[1].decode(), minutes(fields[2]), [name.decode() for name in after]


def read(data):
    """Return the start time, the number of workers and the jobs with their lines. Raise a ValueError with the first bad line."""
    found, jobs = {}, []
    for line, text in enumerate(data.split(b"\n"), 1):
        if not text or text.startswith(b"#"):
            continue
        kind, *rest = fields = text.split(b" ")
        problem = None
        if kind == b"job":
            answer = "more than 200 jobs" if len(jobs) == 200 else job(fields)
            if isinstance(answer, str):
                problem = answer
            else:
                jobs.append((line, *answer))
        elif kind not in (b"start", b"workers"):
            problem = "expected start, workers or job"
        elif jobs:
            problem = "settings must come before the first job"
        elif kind in found:
            problem = "repeated setting"
        elif kind == b"start":
            time = TIME.fullmatch(b" ".join(rest))
            if time:
                found[kind] = int(time[1]) * 60 + int(time[2])
            else:
                problem = "expected start H:MM"
        elif len(rest) == 1 and re.fullmatch(rb"[1-9]", rest[0]):
            found[kind] = int(rest[0])
        else:
            problem = "expected workers N, with N from 1 to 9"
        if problem:
            raise ValueError(f"line {line}: {problem}\n")
    return found.get(b"start", 0), found.get(b"workers", 1), jobs


def check(jobs):
    """Raise a ValueError for the first problem with the names."""
    names = [name for _, name, _, _ in jobs]
    for i, (line, name, _, _) in enumerate(jobs):
        if name in names[:i]:
            raise ValueError(f"line {line}: repeated job {name}\n")
    for line, name, _, after in jobs:
        for other in after:
            if other not in names:
                raise ValueError(f"line {line}: unknown job {other}\n")
            if other == name:
                raise ValueError(f"line {line}: job {name} depends on itself\n")
    waits = {name: set(after) for _, name, _, after in jobs}
    while free := {name for name, after in waits.items() if not after}:
        waits = {name: after - free for name, after in waits.items() if name not in free}
    for line, name, _, _ in jobs:
        if name in waits:
            raise ValueError(f"line {line}: job {name} can never start\n")


def schedule(start, workers, jobs):
    """Return a (start, end, worker) for each name, in the order of starting."""
    now, runs = start, {}
    while len(runs) < len(jobs):
        for _, name, length, after in jobs:
            free = set(range(1, workers + 1)) - {worker for _, end, worker in runs.values() if end > now}
            if name not in runs and free and all(other in runs and runs[other][1] <= now for other in after):
                runs[name] = now, now + length, min(free)
        now = min(end for _, end, _ in runs.values() if end > now)
    return runs


def clock(time):
    day, time = divmod(time, 1440)
    return (f"day {day + 1} " if day else "") + f"{time // 60}:{time % 60:02}"


def length(time):
    hours, rest = divmod(time, 60)
    return f"{rest}m" if not hours else f"{hours}h{rest:02}m" if rest else f"{hours}h"


def model(data):
    try:
        start, workers, jobs = read(data)
        check(jobs)
    except ValueError as error:
        return str(error), 1
    runs = schedule(start, workers, jobs)
    lines = [f"{clock(begin)} to {clock(end)} on worker {worker}: {name}\n" for name, (begin, end, worker) in runs.items()]
    end = max([start, *(end for _, end, _ in runs.values())])
    return "".join(lines) + f"done at {clock(end)} after {length(sum(minutes for _, _, minutes, _ in jobs))} of work\n", 0


def random_job(rng, name, others):
    """Return a job line, mostly a good one."""
    # Few different lengths, so that jobs often end at the same time.
    time = rng.choice([b"5m", b"10m", b"10m", b"15m", b"20m", b"30m", b"1h", b"1h30m", b"2h00m", b"59m", b"9h", b"24h", b"99h59m"])
    if rng.random() < 0.015:
        time = rng.choice([b"0m", b"60m", b"05m", b"100m", b"0h", b"0h05m", b"01h", b"100h", b"1h5m", b"1h60m", b"1h005m", b"1h05", b"h", b"m", b"5", b"5s", b"1m5m", b"1h05m ", b":5m"])
    if rng.random() < 0.01:
        name = rng.choice([b"", b"abcdefghijklm", b"A", b"a1", b"a,b", b"{", b"`"])
    if not others or rng.random() < 0.35:
        return b"job %b %b" % (name, time)
    after = rng.choices(others, k=rng.choice([1, 1, 1, 2, 2, 3]))
    if rng.random() < 0.03:
        after = rng.choices(others, k=rng.choice([10, 11, 12]))
    if rng.random() < 0.03:
        after[-1] = rng.choice([b"", b"abcdefghijklm", b"X", b"x", b"y", b"x" * 12])
    return b"job %b %b %b %b" % (name, time, b"after" if rng.random() < 0.99 else b"before", b",".join(after))


def random_case(rng):
    lines = []
    if rng.random() < 0.7:
        lines.append(b"start %d:%02d" % (rng.choice([0, 8, 9, 10, 19, 20, 23]), rng.choice([0, 5, 30, 59])))
    if rng.random() < 0.8:
        lines.append(b"workers %d" % rng.choice([1, 2, 2, 3, 3, 4, 9]))
    if rng.random() < 0.06:
        lines.append(rng.choice([b"start 7:30", b"workers 2", b"start 7:3", b"start 07:30", b"start 24:00", b"start 7:60", b"start 1:2:3", b"start :30",
                                 b"start 730", b"start", b"workers 0", b"workers 10", b"workers :", b"workers 2 3", b"workers", b"worker 2", b"", b" "]))
    rng.shuffle(lines)
    names = rng.sample([b"a", b"b", b"c", b"d", b"e", b"f", b"wash", b"dry", b"fold", b"abcdefghijkl"], rng.randrange(9))
    # Most files have no cycles: a hidden order says which jobs can be named after "after".
    order = rng.sample(names, len(names))
    loose = rng.random() < 0.25
    for name in names:
        others = [other for other in names if other != name or rng.random() < 0.05] if loose else order[:order.index(name)]
        lines.append(random_job(rng, rng.choice(names) if rng.random() < 0.015 else name, others))
    for _ in range(rng.choice([0, 0, 1, 2])):
        lines.insert(rng.randrange(len(lines) + 1), rng.choice([b"", b"", b"#", b"# job a 5m", b"#start 9:00"]))
    if lines and rng.random() < 0.04:
        lines.insert(rng.randrange(len(lines) + 1), rng.choice(lines + [b"start 6:00", b"workers 1", b"jobs a 5m", b"job", b"job a", b"job a 5m after", b"\tjob a 5m"]))
    data = b"\n".join(lines) + rng.choice([b"", b"\n"])
    if data and rng.random() < 0.05:
        i = rng.randrange(len(data))
        data = data[:i] + rng.choice([b"", b" ", b"\n", b",", b"#", b"0", b"\r", b"\0", b"\xc3"]) + data[i + 1:]
    return data
