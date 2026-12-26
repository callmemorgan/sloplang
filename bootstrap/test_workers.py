"""Exercise process isolation, linear ownership and the publication boundary."""

from collections import Counter
import errno
from itertools import combinations
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c

ENTRY = ROOT / "examples/workers.slop"
PROGRAM = ENTRY.read_text()
FILTER = ENTRY.with_name("worker_filter.slop").read_text().split("fn main(")[0] + """
fn status(i:usize)->u32 =
  if i==0 then 499 else if i==1 then 500 else if i==2 then 599
  else if i==3 then 600 else if i==4 then 503 else 404

fn main()->usize = {
  let mut rows=Vec[Row]()
  let n=parse_num(arg(3))
  for i in 0..n {
    let value=if arg(0)=="overflow" && i==10 then usize_max() else i+1
    rows.push(Row(status(i%6),value))
  }
  match report(rows,parse_num(arg(1)),parse_num(arg(2))) {
    Ok(r) => {
      for i in 0..r.values.len { print_num(r.values[i]) }
      print_num(r.total)
      0
    },
    Err(problem) => {
      match problem {
        Overflow(i) => { print_bytes("overflow ")
          print_num(i) },
        Lost(i) => { print_bytes("lost ")
          print_num(i) },
        Launch(e) => print_num(e),
        Rejected(r) => print_line("rejected"),
        Unexpected => print_line("unexpected")
      }
      1
    }
  }
}
"""
BASE = PROGRAM[:PROGRAM.index("fn report(")].replace(
    "start,reserve,push,send,wait,item,size,stop",
    "start,reserve,push,send,wait,item,size,stop,room,wait_for,number,"
    "available,live,pending,storage_bytes,cancel")
DRIVER = BASE + """
fn check(ok:Bool)->Unit = { if !ok { print_line("bad") } }

fn queue(in team:Team,x y:usize)->Result[Unit,ReserveError] = {
  let mut b=reserve(team)?
  let mut sent=Empty
  send(mut b,mut sent)
  check(sent==Empty && room(b)==2)
  let mut ok=false
  push(mut b,Row(500,x),mut ok)
  check(ok && room(b)==1)
  push(mut b,Row(599,y),mut ok)
  check(ok && room(b)==0)
  push(mut b,Row(503,900),mut ok)
  check(!ok)
  send(mut b,mut sent)
  check(sent==Sent(pending(team)-1) || sent==Sent(x))
  send(mut b,mut sent)
  check(sent==Expired)
  push(mut b,Row(500,88),mut ok)
  check(!ok)
  Ok()
}

fn display(event:Event)->Unit = match event {
  Next(r) => {
    write_num(r.number)
    write_byte(32)
    write_num(r.rows)
    write_byte(32)
    match r.outcome {
      Confirmed(a) => show(a),
      Uncertain(v) => {
        print_bytes("lost ")
        match v { Some(a) => show(a), None => print_line("unknown") }
      }
    }
  },
  Waiting => print_line("waiting"),
  Stopped => print_line("stopped"),
  Idle => print_line("idle")
}

fn drop_early(in team:Team)->Result[Unit,ReserveError] = {
  let mut drafts=Vec[Batch]()
  let mut b=reserve(team)?
  let mut ok=false
  push(mut b,Row(500,123),mut ok)
  check(ok)
  drafts.push(move(b))
  let other=reserve(team)?
  check(available(team)==0)
  let blocked=reserve(team)?
  Ok()
}

fn exercise(in team:Team,mode:Bytes,n:usize)->Result[Unit,ReserveError] = {
  check(drop_early(team)==Err(Full))
  check(available(team)==2 && live(team)==2 && pending(team)==0)
  display(wait(team))
  if mode=="overflow" then queue(team,usize_max(),1)? else queue(team,0,137)?
  queue(team,1,4)?
  check(available(team)==0 && pending(team)==2)
  match reserve(team) {
    Ok(b) => check(false),
    Err(reason) => check(reason==Full)
  }
  if mode=="drop" { return Ok() }
  if mode=="cancel" {
    display(wait_for(team,5))
    check(cancel(team,0) && !cancel(team,0) && !cancel(team,2))
  }
  for i in 0..2 { display(wait(team)) }
  print_num(live(team))
  for i in 2..n {
    if available(team)==0 { display(wait(team)) }
    queue(team,i,9)?
  }
  for i in 0..pending(team) { display(wait(team)) }
  display(wait(team))
  Ok()
}

fn run()->Result[Unit,usize] = {
  let mut team=start(parse_num(arg(1)),parse_num(arg(2)),sum)?
  print_num(storage_bytes(team))
  match exercise(team,arg(0),parse_num(arg(3))) {
    Ok => (),
    Err(e) => check(false)
  }
  if arg(0)=="drop" { return Ok() }
  stop(mut team)
  stop(mut team)
  check(available(team)==0 && pending(team)==0 && live(team)==0)
  display(wait(team))
  match reserve(team) { Ok(b) => check(false), Err(e) => check(e==Closed) }
  Ok()
}

fn main()->usize = match run() { Ok => 0, Err(e) => { print_num(e)
  2 } }
"""

STALE = BASE + """
fn stale(in current:Team,mut older:Batch)->Unit = {
  let mut ok=false
  push(mut older,Row(500,1),mut ok)
  if ok { print_line("bad") }
  let mut status=Empty
  send(mut older,mut status)
  if status==Expired && room(older)==0 { print_line("expired") }
  print_num(available(current))
}

fn exercise()->Result[Unit,ReserveError] = {
  let mut older=reserve_old()?
  match start(1,1,sum) {
    Ok(next) => stale(next,mut older),
    Err(e) => print_num(e)
  }
  Ok()
}

fn reserve_old()->Result[Batch,ReserveError] = match start(1,1,sum) {
  Ok(t) => reserve(t),
  Err(e) => Err(Closed)
}

fn main()->Unit = match exercise() { Ok=>(),Err(e)=>print_line("error") }
"""

# Prints to the chosen stream while its workers wait. Every wrong answer counts 1.
PROGRESS = BASE + """
fn say(text:Bytes)->Unit = if arg(0)=="out" then {
  print_line(text)
  flush_stdout()
} else err_line(text)

fn count(in team:Team)->Result[usize,ReserveError] = {
  let mut wrong=0
  for i in 0..3 {
    submit(team,Row(503,i),Row(599,7))?
    say("progress")
    match wait(team) {
      Next(r) => { if r.outcome!=Confirmed(Value(i+7)) { wrong=wrong+1 } },
      Idle | Stopped | Waiting => { wrong=wrong+1 }
    }
  }
  Ok(wrong)
}

fn main()->usize = match start(2,2,sum) {
  Ok(t) => match count(t) { Ok(n) => n, Err(e) => 100 },
  Err(code) => code
}
"""

# A failed check in a worker process, with the caller's text still buffered.
BROKEN = """use std.option.{Option}
use std.workers.{Batch,Team,Job,Answer,Row,Submission,Event,Outcome,ReserveError,start,reserve,push,send,wait}
fn broken(job:Job)->Answer !{} = {
  assert(1+1==3,"broken worker")
  Value(0)
}
fn ask(in team:Team)->Result[Bool,ReserveError] = {
  let mut b=reserve(team)?
  let mut ok=false
  let mut sent=Empty
  push(mut b,Row(1,1),mut ok)
  send(mut b,mut sent)
  match wait(team) { Next(r)=>Ok(r.outcome==Uncertain(None)), Idle | Stopped | Waiting=>Ok(false) }
}
fn main()->Unit = {
  print_line("before")
  match start(1,1,broken) {
    Ok(t)=>{ match ask(t) { Ok(lost)=>print_line(if lost then "lost" else "bad"), Err(e)=>print_line("bad") } },
    Err(code)=>print_num(code)
  }
}
"""

# Test-only instrumentation runs in the actual process after sending the
# publication packet and before issuing the acknowledgement. For the order
# test the first child waits for a byte from its sibling. No timing race.
HOOKS = r"""
#include <sys/resource.h>
static int barrier[2];
static const char *mode;
static int test(const char *name) { return mode && !strcmp(mode,name); }

void slop_crew_trace(const char *event, size_t id, size_t worker, const void *data, size_t count) {
    char log[150];
    int n=snprintf(log,sizeof log,"trace %s %zu %zu %d %p %zu\n",event,id,worker,getpid(),data,count);
    if (n<0 || n>=(int)sizeof log || write(2,log,n)!=n) abort();
    if (!strcmp(event,"send")) {
        if (!(fcntl(slop_crew->slots[worker].fd, F_GETFD) & FD_CLOEXEC)) abort();
        // Workers end with their dispatcher, so SIGQUIT may still kill it.
        struct sigaction now;
        if (sigaction(SIGQUIT,NULL,&now) || now.sa_handler==slop_cancel_signal) abort();
    }
    if (!strcmp(event,"receive") && !id) {
        if (!(fcntl(slop_crew_child->fd, F_GETFD) & FD_CLOEXEC)) abort();
        if (test("before")) _Exit(9);
        if (test("order")) {
            char go;
            if (read(barrier[0],&go,1)!=1 || go!='G') abort();
        }
    }
    if (!strcmp(event,"published") && !id) {
        if (test("lost")) {
            // A real append survives the child and would expose a replay.
            int fd=open(getenv("SLOP_TEST_JOURNAL"),O_WRONLY|O_APPEND);
            if (fd<0 || write(fd,"batch 0\n",8)!=8 || fsync(fd) || close(fd)) abort();
            kill(getpid(),SIGKILL);
        }
        if (test("cancel") || test("drop") || test("interrupt")) raise(SIGSTOP);
    }
    if (!strcmp(event,"ack") && id==1 && test("order"))
        if (write(barrier[1],"G",1)!=1) abort();
    if (!strcmp(event,"send") && id==1 && (test("cancel") || test("drop") || test("interrupt"))) {
        struct pollfd p = {.fd=slop_crew->slots[0].fd,.events=POLLIN};
        if (poll(&p,1,5000)!=1) abort();
        if (test("interrupt")) raise(SIGTERM);
    }
}

int main(int argc,char **argv) {
    mode=getenv("SLOP_TEST_WORKERS");
    if (test("order") && pipe(barrier)) abort();
    if (test("short")) {
        struct rlimit r;
        if (getrlimit(RLIMIT_NOFILE,&r)) abort();
        r.rlim_cur=5;
        if (setrlimit(RLIMIT_NOFILE,&r)) abort();
    }
    if (test("ignored")) signal(SIGCHLD,SIG_IGN);
    int status=fixture_main(argc,argv);
    if (slop_crew || slop_watching || waitpid(-1,NULL,WNOHANG)!=-1 || errno!=ECHILD) abort();
    if (test("ignored") && signal(SIGCHLD,SIG_DFL)!=SIG_IGN) abort();
    if (test("order")) { close(barrier[0]); close(barrier[1]); }
    return status;
}
"""


class WorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name).resolve()
        cls.example = cls.build("example", PROGRAM)
        cls.driver = cls.build("driver", DRIVER)

    @staticmethod
    def translate(source, *args):
        cmd = [compiler_path(), "--json", "--file", ENTRY, "--overlay-stdin", *args]
        return subprocess.run(cmd, input=source.encode(), capture_output=True, timeout=20)

    @classmethod
    def build(cls, name, source, *, fragmented=False):
        result = cls.translate(source)
        if result.returncode:
            raise AssertionError(result.stderr[:500])
        exe = cls.work / name
        code = b"#define SLOP_VEC_TRACE\n#define SLOP_CREW_TRACE\n#define main fixture_main\n"
        c = result.stdout
        if fragmented:
            # Exercise Darwin's stream path on Linux too. Force short reads
            # and writes in both directions, including the publication.
            c = c.replace(b'#include "system.h"', b'''
#include <sys/socket.h>
#define SLOP_CREW_STREAM
#define send(fd,p,n,f) send(fd,p,(n)>3 ? 3 : (n),f)
#define recv(fd,p,n,f) recv(fd,p,(n)>2 ? 2 : (n),f)
#include "system.h"
#undef send
#undef recv
''')
        build_c(exe, code + c + b"\n#undef main\n" + HOOKS.encode())
        return exe

    def invoke(self, exe, mode="", count=2, status=0, workers=2, rows=2):
        args = [exe, mode, str(workers), str(rows), str(count)]
        journal = self.work / "publications"
        journal.write_bytes(b"")
        result = subprocess.run(args, capture_output=True, timeout=15,
                                env=dict(os.environ, SLOP_TEST_WORKERS=mode, SLOP_TEST_JOURNAL=str(journal)))
        self.assertEqual(result.returncode, status, result.stderr[-800:])
        self.assertEqual(journal.read_bytes(), b"batch 0\n" if mode=="lost" else b"")
        log = result.stderr.decode().splitlines()
        events = [line.split()[1:] for line in log if line.startswith("trace ")]
        self.assertEqual(len(log), len(events)+log.count("vec alloc")+log.count("vec free"), log[-10:])
        self.assertEqual(sum(e[0]=="map" for e in events), sum(e[0]=="unmap" for e in events))
        if status != -signal.SIGTERM:
            self.assertEqual(log.count("vec alloc"), log.count("vec free"))
        return result.stdout.decode().splitlines(), events

    def test_one_publication_without_a_reply_is_never_replayed(self):
        for mode in ("lost", "before"):
            for _ in range(5):
                output, trace = self.invoke(self.example, mode, status=1)
                value = "137" if mode == "lost" else "unknown"
                self.assertEqual(output, ["uncertain "+value, "5"])
                by_id = Counter((e[0], e[1]) for e in trace)
                self.assertEqual(by_id["published", "0"], int(mode=="lost"))
                self.assertEqual(by_id["ack", "0"], 0)
                self.assertEqual(by_id["published", "1"], 1)
                self.assertEqual([e[1] for e in trace if e[0]=="send"], ["0", "1"])

    def test_out_of_order_results_are_committed_in_order(self):
        output, trace = self.invoke(self.example, "order")
        self.assertEqual(output, ["137", "5", "142"])
        self.assertEqual([e[1] for e in trace if e[0]=="published"], ["1", "0"])
        self.assertEqual([e[1] for e in trace if e[0]=="retire"], ["0", "1"])

    def test_fragmented_stream_keeps_publication_and_ack_separate(self):
        exe = self.build("stream", PROGRAM, fragmented=True)
        self.assertEqual(self.invoke(exe, "order")[0], ["137", "5", "142"])
        self.assertEqual(self.invoke(exe, "lost", status=1)[0], ["uncertain 137", "5"])

    def test_queue_bound_moves_and_long_lived_processes(self):
        output, trace = self.invoke(self.driver, "normal", count=257)
        self.assertIn(output[0], ("32", "64"))
        self.assertEqual(output[1:5], ["idle", "0 2 137", "1 2 5", "2"])
        self.assertEqual(output[5:-2], [f"{i} 2 {i+9}" for i in range(2,257)])
        self.assertEqual(output[-2:], ["idle", "stopped"])
        self.assertEqual(sum(e[0]=="discard" for e in trace), 2)
        maps = {e[2]:e[4] for e in trace if e[0]=="map"}
        self.assertEqual(len(maps), 2)
        workers = set()
        outstanding = 0
        for event, number, slot, pid, address, rows in trace:
            self.assertEqual(maps[slot], address)
            if event=="send":
                outstanding += 1
            elif event=="retire":
                outstanding -= 1
            elif event=="receive":
                workers.add(pid)
                self.assertEqual(rows, "2")
            self.assertIn(outstanding, range(3))
        self.assertEqual((outstanding, len(workers)), (0, 2))

    def test_cancelling_a_stopped_worker_preserves_its_publication_and_the_sibling(self):
        output, trace = self.invoke(self.driver, "cancel", count=6)
        self.assertEqual(output[1:], ["idle", "waiting", "0 2 lost 137", "1 2 5", "1",
                                     "2 2 11", "3 2 12", "4 2 13", "5 2 14", "idle", "stopped"])
        self.assertEqual(sum(e[0]=="published" and e[1]=="0" for e in trace), 1)
        self.assertEqual(sum(e[0]=="ack" and e[1]=="0" for e in trace), 0)

    def test_scope_exit_reaps_blocked_children_and_signal_cleanup(self):
        output, trace = self.invoke(self.driver, "drop")
        self.assertEqual(output[1:], ["idle"])
        self.assertEqual(sum(e[0]=="unmap" for e in trace), 2)
        self.invoke(self.driver, "interrupt", status=-signal.SIGTERM)
        self.assertEqual(self.invoke(self.driver, "ignored")[0][-2:], ["idle", "stopped"])

    def test_overflow_is_a_confirmed_handler_failure(self):
        output, _ = self.invoke(self.driver, "overflow")
        self.assertEqual(output[1:5], ["idle", "0 2 overflow", "1 2 5", "2"])

    def test_held_ticket_cannot_name_a_slot_of_a_replacement_team(self):
        output, trace = self.invoke(self.build("stale", STALE))
        self.assertEqual(output, ["expired", "1"])
        self.assertEqual(sum(e[0]=="map" for e in trace), 2)

    def test_selection_bitmap_requires_ack_and_only_filters_pay_for_it(self):
        program = self.build("bitmap", BASE.replace("start,reserve", "start_filter,Hit,receive,start,reserve") + """
fn choose(r:Row)->Bool !{} = selected(r.tag)

fn observe(in team:Team)->Unit = {
  print_num(storage_bytes(team))
  let mut hits=Vec[Hit]()
  hits.push(Hit(99,Row(500,1)))
  let mut event=Idle
  match submit(team,Row(599,137),Row(600,4)) {
    Ok => {
      receive(team,0,mut hits,mut event)
      print_num(hits.len)
      print_num(hits[0].index)
      print_num(live(team))
      match reserve(team) {
        Ok(b) => print_num(room(b)),
        Err(e) => { if e==NoWorkers { print_line("gone") } }
      }
    },
    Err(e) => print_line("bad")
  }
}

fn main()->Unit = {
  match start_filter(1,9,choose) { Ok(t)=>observe(t), Err(e)=>print_num(e) }
  match start(1,9,sum) { Ok(t)=>print_num(storage_bytes(t)), Err(e)=>print_num(e) }
}
""")
        for mode in ("", "lost"):
            output, _ = self.invoke(program, mode)
            self.assertIn(int(output[-1]), (72, 144))
            self.assertEqual(int(output[0]), int(output[-1])+2)
            expected = ["1", "99", "0", "gone"] if mode else ["2", "99", "1", "9"]
            self.assertEqual(output[1:-1], expected)

    def test_every_selected_value_and_overflow_position_across_batch_boundaries(self):
        program = self.build("filter", FILTER)
        for workers, width, n in [(1,1,0), (1,1,1), (2,1,10), (2,7,173), (3,8,101),
                                  (1,9,800), (4,129,2047), (3,1025,3027)]:
            with self.subTest(workers=workers, width=width, n=n):
                values = [i+1 for i in range(n) if i%6 in (1,2,4)]
                # For two or more batches, deliberately finish the second first.
                mode = "order" if n > width and workers >= 2 else ""
                output, trace = self.invoke(program, mode, count=n, workers=workers, rows=width)
                self.assertEqual(output, list(map(str, [*values, sum(values)])))
                self.assertEqual(sum(e[0]=="retire" for e in trace), (n+width-1)//width)
        for width in (1, 3, 7, 8, 11, 128):
            output, _ = self.invoke(program, "overflow", count=80, rows=width, status=1)
            self.assertEqual(output, ["overflow 10"])
        output, trace = self.invoke(program, "lost", count=65, rows=11, status=1)
        self.assertEqual(output, ["lost 0"])
        self.assertEqual(sum(e[0]=="published" and e[1]=="0" for e in trace), 1)

    def test_partial_launch_failure_and_invalid_capacity(self):
        for workers, rows in ((0, 1), (33, 1), (1, 0)):
            result, trace = self.invoke(self.driver, workers=workers, rows=rows, status=2)
            self.assertGreater(int(result[0]), 0)
            self.assertEqual(trace, [])
        result, trace = self.invoke(self.driver, "short", status=2)
        self.assertGreater(int(result[0]), 0)
        self.assertIn("map", [e[0] for e in trace])

    def plain(self, name, source):
        result = self.translate(source)
        self.assertEqual(result.returncode, 0, result.stderr[:500])
        build_c(self.work / name, result.stdout)
        return self.work / name

    def test_text_for_a_closed_stream_never_reaches_a_worker(self):
        exe = self.plain("progress", PROGRESS)

        def start(stream, closed, files=None):
            def prepare():
                for fd in closed:
                    os.close(fd)
                if files:
                    resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))
            return subprocess.run([exe, stream], stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
                                  preexec_fn=prepare)

        for closed in (fds for n in range(4) for fds in combinations(range(3), n)):
            for number, stream in ((1, "out"), (2, "err")):
                with self.subTest(closed=closed, stream=stream):
                    p = start(stream, closed)
                    if number in closed:
                        said = b"" if 2 in closed else b"Slop runtime error: output error\n"
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (2, b"", said))
                    else:
                        text = b"progress\n"*3
                        self.assertEqual((p.returncode, p.stdout, p.stderr),
                                         (0, *((text, b"") if stream == "out" else (b"", text))))
        # Neither end of the first socket can move, then only one of them.
        for limit, code in ((3, errno.EINVAL), (4, errno.EMFILE)):
            with self.subTest(limit=limit):
                self.assertEqual(start("err", (0, 1), limit).returncode, code)

    def test_a_failed_worker_does_not_repeat_buffered_text(self):
        p = subprocess.run([self.plain("broken", BROKEN)], capture_output=True, timeout=20)
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (0, b"before\nlost\n", b"Slop runtime error: broken worker\n"))

    def test_inline_worker_keeps_an_immutable_cutoff_in_each_child(self):
        source = PROGRAM.replace("let mut team=start(2,2,sum)?",
                                "let limit=10\n  let mut team=start(2,2,|job| "
                                "if item(job,0).value>=limit then sum(job) else Value(0))?")
        output, _ = self.invoke(self.build("inline", source))
        self.assertEqual(output, ["137", "0", "137"])

    def test_worker_is_pure_and_payload_access_is_private(self):
        changes = [
            ("let mut total=0", "let t=monotonic_ms()\n  let mut total=0", "missing_effect"),
            ("!{} = {\n  let mut total=0", "= {\n  print_line(\"x\")\n  let mut total=0", "callback_effect"),
            ("let mut ok=false", "let gone=move(b)\n  let mut ok=false", "use_after_move"),
            ("send(mut b,mut admission)", "let mut v=Vec[usize]()\n  let view=v.view()\n"
              "  send(mut view,mut admission)", "borrow_mode"),
            ("let mut ok=false", "b.ticket.clear()\n  let mut ok=false", "opaque_field"),
            ("let mut ok=false", "let fake=Batch(Vec[usize]())\n  let mut ok=false", "private_constructor"),
        ]
        for before, after, code in changes:
            with self.subTest(change=after):
                source = PROGRAM.replace(before, after, 1)
                self.assertNotEqual(source, PROGRAM)
                result = self.translate(source)
                self.assertEqual(result.returncode, 1, result.stderr[:300])
                self.assertEqual(json.loads(result.stderr)["code"], code)
        result = self.translate(PROGRAM, "--target", "wasm32-wasi")
        self.assertEqual(json.loads(result.stderr)["code"], "unsupported_target")
