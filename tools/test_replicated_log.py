"""The replicated log as real processes, and its simulation with planted bugs."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import errno
import heapq
import itertools
import os
from pathlib import Path
import random
import re
import selectors
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unittest

from tools.test_sim import COUNT


ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).absolute()
NODE, TEST = "examples/replicated_log/node.slop", "examples/replicated_log_test.slop"
# Every save waits for the disk twice. Keep the state files in memory if nobody has chosen another place.
MEMORY = "/dev/shm" if "TMPDIR" not in os.environ and os.access("/dev/shm", os.W_OK) else None

# Play the seeds in the arguments on a simulated network. Write down what each server gets and sends, one event after
# another, and the state file whenever its program stops.
PARITY = r"""
use examples.replicated_log.node.{Log,Problem,new_log,start,tick,receive,size,entry_term}
use std.fs.{ReplaceError}
use std.io.{FileError}
use std.sim.{peek,steps,trace}
use std.sim_net.{Event,Fault,Net,Node,Setup,What,disk,load_net,network,next_event,random_faults,running,save_net,send_net}

// A server of the simulation and the lines that it sent during one event
type Server = {node:Node,sent:Buffer}

fn load_it(s:Server,path:Bytes)->Result[Bytes,FileError] !{alloc,state} = load_net(s.node,path)
fn save_it(s:Server,path data:Bytes)->Result[Unit,ReplaceError] !{alloc,state} = save_net(s.node,path,data)
fn send_it(s:Server,to:usize,line:Bytes)->Unit !{alloc,state} = {
  buf_append(s.sent,say("out",s.node.id,join_bytes(number_text(to),join_bytes("\t",line))))
  send_net(s.node,to,line)
}

fn say(what:Bytes,id:usize,text:Bytes)->Bytes !{alloc,state} =
  join_bytes(what,join_bytes("\t",join_bytes(number_text(id),join_bytes("\t",join_bytes(text,"\n")))))

// Leave out what a real process can't follow. It has no simulated disk, and it only
// stops between two events, so a crash has to come before the next operation. Every
// save is over then, so a power cut takes nothing from the disk.
fn possible(in all:Vec[Fault])->Vec[Fault] !{alloc,state} = {
  let mut list=Vec[Fault]()
  for i in 0..all.len {
    let f=all[i]
    if f.what==Crash || f.what==PowerCut { list.push(Fault(f.what,f.at,f.node,f.to,f.span,0)) }
    else if f.what!=DiskError && f.what!=DiskFull { list.push(f) }
  }
  move(list)
}

fn requests()->usize !{} = 30

// The client is node 3. Its numbers are the server that it asks, its ticks and one
// more than the last request. Every request has a 1 once it has an answer. Some texts
// end with a CR, and the tab after them keeps it from being the end of a real line.
fn ask_all(net:Net,client:Words,done:Words)->Unit !{alloc,state} = {
  for i in 0..word_get(client,2) {
    if word_get(done,i)==0 {
      let name=number_text(i)
      let text=join_bytes("\ttext ",join_bytes(name,if i%4==0 then "\r\t" else "\t"))
      send_net(Node(net,3),word_get(client,0),if i%3==2 then join_bytes("read\t",name) else join_bytes("write\t",join_bytes(name,text)))
    }
  }
}

fn client_tick(net:Net,client:Words,done:Words)->Unit !{alloc,state} = {
  let ticks=word_get(client,1)+1
  word_set(client,1,ticks)
  if ticks%4==0 && word_get(client,2)<requests() { word_set(client,2,word_get(client,2)+1) }
  if ticks%8==0 {
    word_set(client,0,(word_get(client,0)+1)%3)
    ask_all(net,client,done)
  }
}

fn client_hears(net:Net,client:Words,done:Words,line:Bytes)->Unit !{alloc,state} = {
  if starts_with(line,0,"elsewhere\t") && line[10]>48 && usize(line[10]-49)!=word_get(client,0) {
    word_set(client,0,usize(line[10]-49))
    ask_all(net,client,done)
  }
  if starts_with(line,0,"done\t") { word_set(done,parse_num(line[5..find_byte(line,5,9)]),1) }
}

fn write_state(net:Net,i:usize)->Unit = {
  let text=peek(disk(net,i),"log")
  let mut from=0
  while from<text.len decreases text.len-from {
    let end=find_byte(text,from,10)
    print_bytes(say("file",i,text[from..end]))
    from=end+1
  }
  print_bytes(say("end",i,""))
}

fn member(a b c:Log,i:usize)->Log !{} = if i==0 then a else if i==1 then b else c

fn play(net:Net)->Unit = {
  let client=words(3)
  let done=words(requests())
  let sent=buffer()
  let mut a=new_log(0,3)
  let mut b=a
  let mut c=a
  for step in 0..usize_max() {
    buf_clear(sent)
    let event=next_event(net)
    let i=match event { Start(node) => node, Tick(node) => node, Message(mail) => mail.to, Over => 4 }
    if i==4 { break }
    let before=steps(disk(net,i))
    let server=Server(Node(net,i),sent)
    match event {
      Start(node) => {
        if i<3 {
          let log=new_log(i,3)
          if i==0 { a=log }
          if i==1 { b=log }
          if i==2 { c=log }
          let how=trace(disk(net,i))
          print_bytes(say("start",i,if starts_with(how,how.len -| 14,"power failure\n") then "power" else ""))
          check(net,i,before,start(server,log,"log",load_it,save_it),"",sent)
        }
      },
      Tick(node) => {
        if i==3 { client_tick(net,client,done) }
        else { check(net,i,before,tick(server,member(a,b,c,i),"log",save_it,send_it),"tick",sent) }
      },
      Message(mail) => {
        if i==3 { client_hears(net,client,done,mail.data) } else {
          let log=member(a,b,c,i)
          let had=size(log)
          let last=entry_term(log,had)
          let line=join_bytes(number_text(mail.from),join_bytes("\t",mail.data))
          check(net,i,before,receive(server,log,"log",mail.from,mail.data,save_it,send_it),line,sent)
          if running(net,i) && (size(log)<had || entry_term(log,had)!=last) { print_bytes(say("replaced",i,"")) }
        }
      },
      Over => ()
    }
  }
  for i in 0..3 { if running(net,i) { write_state(net,i) } }
}

// A program that crashes before the first operation of an event has never seen it.
fn check(net:Net,i before:usize,result:Result[Unit,Problem],line:Bytes,sent:Buffer)->Unit = {
  if running(net,i) {
    match result {
      Ok => (),
      Err(problem) => print_bytes(say("problem",i,""))
    }
    if line!="" { print_bytes(say("in",i,line)) }
    print_bytes(buf_bytes(sent))
  } else {
    assert(steps(disk(net,i))==before+1,"a real program can't stop here")
    if line=="" { print_bytes(say("early",i,"")) }
    write_state(net,i)
  }
}

fn main()->Unit = {
  for i in 0..argc() {
    scratch {
      let setup=Setup(3,1,3000,1000)
      let seed=u64(parse_num(arg(i)))
      let faults=random_faults(setup,seed)
      let list=possible(faults)
      print_bytes(say("seed",parse_num(arg(i)),""))
      play(network(setup,seed,list))
    }
  }
}
"""

# Each bug has the kind of failure that the hunt should name, the most faults that its shortest list may have and
# the edits that plant it.
SAVE = """  if get(log,unsaved())==1 {
    save_log(world,log,path,store)?
    set(log,unsaved(),0)
  }
"""
SEND = """  for i in 0..word_len(log.receivers) { send(world,word_get(log.receivers,i),text_get(log.lines,i)) }
  word_truncate(log.receivers,0)
"""
FOLLOW = """  set(log,role(),follows())
  set(log,leader(),from+1)
  set(log,quiet(),0)
"""
BUGS = {
    "sends before it saves": ("no progress", 2, [(NODE, SAVE + SEND, SEND + SAVE)]),
    "takes a file that it cannot read for a missing one": ("a node forgets", 4, [
        (NODE, "if e.code==2 { return Ok() }", "if e.code==2 || e.code==5 { return Ok() }")]),
    "trusts what it reads after a power cut": ("a node forgets", 2, [
        (NODE, "  save_log(world,log,path,store)\n}\n\n// Save first", "  Ok()\n}\n\n// Save first")]),
    "writes in place": ("a node forgets", 1, [
        (TEST, "use std.sim.{peek_safe,place}", "use std.sim.{peek_safe,place,overwrite_sim}"),
        (TEST, "running,save_net,", "running,"),
        (TEST, "// One run.", "fn save_net(n:Node,path data:Bytes)->Result[Unit,ReplaceError] !{alloc,state} =\n"
         "  overwrite_sim(disk(n.net,n.id),path,data)\n\n// One run.")]),
    "votes without a look at the log": ("an entry is lost", 2, [
        (NODE, "let yes=term==term(log) && enough && free", "let yes=term==term(log) && free")]),
    "votes twice in a term": ("a second vote", 2, [
        (NODE, "let free=get(log,vote())==0 || get(log,vote())==from+1", "let free=true")]),
    # Only a group with an even number of nodes notices this one.
    "leads with half of the votes": ("too few votes", 3, [(NODE, "if 2*yes>log.nodes {", "if 2*yes>=log.nodes {")]),
    "commits without most of the group": ("the logs differ", 2, [
        (NODE, "if 2*have>log.nodes {", "if 2*have>=log.nodes-1 {")]),
    "counts nodes that have an entry of an earlier term": ("committed too early", 3, [
        (NODE, "while n>committed(log) && entry_term(log,n)==term(log) decreases", "while n>committed(log) decreases")]),
    "obeys a leader of an earlier term": ("an old message counts", 2, [
        (NODE, '    tell(log,from,message("no",term(log),0))\n    return ()\n', '    tell(log,from,message("no",term(log),0))\n')]),
    "adds a repeated request again": ("a request is there twice", 2, [
        (NODE, "  let mut n=find(log,name)\n", "  let mut n=0\n")]),
    "answers a client of an entry that is gone": ("a strange answer", 2, [
        (NODE, "  word_truncate(log.waiting,n)\n", ""),
        (NODE, "  word_push(log.waiting,0)\n", "  if word_len(log.waiting)<=place { word_push(log.waiting,0) }\n")]),
    "takes the size of another log for granted": ("a runtime error", 2, [
        (NODE, "if before>0 && (before>size(log) || entry_term(log,before)!=before_term) {", "if before>0 && entry_term(log,before)!=before_term {")]),
    # It asks for votes again before the leader has found the last entry that both have.
    "follows a leader only once its entries fit": ("a leader is ignored", 2, [
        (NODE, FOLLOW, ""), (NODE, "  let mut n=before\n", FOLLOW + "  let mut n=before\n")]),
    "answers a client only if it asks again": ("a slow answer", 0, [(NODE, "  word_set(log.waiting,n-1,from+1)\n", "")]),
}

# Many real systems read like this. A leader answers from memory while another node has confirmed a message that it
# sent during the last five ticks. For six ticks after such a message, a node votes for nobody. In a group of three,
# this is right as long as all programs run and agree on the length of a tick. A read that comes twice can now have
# two answers, so the test allows that.
LEASE = [
    (NODE, "fn unsaved()->usize !{} = 6\n", "fn unsaved()->usize !{} = 6\nfn ticks()->usize !{} = 7\n"
     "// The last tick with a message that another node has confirmed, plus one\nfn confirmed()->usize !{} = 8\n"),
    (NODE, "Log(id,nodes,words(7),", "Log(id,nodes,words(9),"),
    (NODE, "  set(log,quiet(),get(log,quiet())+1)\n",
     "  set(log,quiet(),get(log,quiet())+1)\n  set(log,ticks(),get(log,ticks())+1)\n"),
    (NODE, "    set(log,role(),leads())\n", "    set(log,role(),leads())\n    set(log,confirmed(),0)\n"),
    (NODE, "  put(line,committed(log))\n", "  put(line,committed(log))\n  put(line,get(log,ticks()))\n"),
    (NODE, "  let done=next_number(mut rest)\n",
     "  let done=next_number(mut rest)\n  let sent=number_text(next_number(mut rest))\n"),
    (NODE, 'tell(log,from,message("has",term,n))', 'tell(log,from,join_bytes(message("has",term,n),join_bytes("\\t",sent)))'),
    (NODE, '  if (what=="has" || what=="lacks") && is_leader(log) {', """  if what=="has" && is_leader(log) {
    let mut more=rest
    let sent=next_number(mut more)+1
    if sent>get(log,confirmed()) { set(log,confirmed(),sent) }
  }
  if (what=="has" || what=="lacks") && is_leader(log) {"""),
    (NODE, "  let yes=term==term(log) && enough && free\n", "  let yes=term==term(log) && enough && free && get(log,quiet())>=6\n"),
    (NODE, "  let mut n=find(log,name)\n", """  let sure=get(log,confirmed())>0 && get(log,ticks())+1-get(log,confirmed())<5
  if text=="" && sure && entry_term(log,committed(log))==term(log) {
    let mut last=committed(log)
    while last>1 && entry_text(log,last)=="" decreases last { last=last-1 }
    let line=buffer()
    buf_append(line,"done\\t")
    buf_append(line,name)
    put(line,committed(log))
    buf_push(line,9)
    buf_append(line,entry_text(log,last))
    tell(log,from,buf_bytes(line))
    return ()
  }
  let mut n=find(log,name)
"""),
    (TEST, "if word_get(judge.states,request)==answered() && n!=", "if !reads(request) && word_get(judge.states,request)==answered() && n!="),
    # A read goes to all servers, so it also gets to one that only thinks that it leads. Requests begin one by one.
    (TEST, "  send_net(Node(net,servers(net)),word_get(judge.own,target()),buf_bytes(line))\n",
     "  let to=word_get(judge.own,target())\n"
     "  for i in 0..servers(net) { if i==to || reads(request) { send_net(Node(net,servers(net)),i,buf_bytes(line)) } }\n"),
    (TEST, "450*(next/4)", "110*next"),
    # Only one seed in about 1,500 fails.
    (TEST, "fine(setup(3),1500", "fine(setup(3),6000"),
]


def compile_program(source, root, binary, hook=None):
    native = subprocess.run([SLOPC, "--no-verify", "--root", root, "--std-root", ROOT / "std", "--file", source], capture_output=True)
    if native.returncode:
        raise AssertionError(f"{source}: {native.stderr.decode()}")
    text = native.stdout
    if hook:
        assert text.count(b'#include "system.h"') == 1
        text = text.replace(b'#include "system.h"', hook)
    subprocess.run([*os.environ.get("CC", "cc").split(), "-std=gnu11", "-O1", "-w", "-pthread", "-I", ROOT / "bootstrap",
                    "-x", "c", "-", "-o", binary, "-lm"], input=text, check=True)
    return binary


def check_stdin_error(case):
    """Reading a directory fails immediately. An empty pipe ends normally."""
    folder = case.folder()
    command = [case.program("real"), folder / "state", "0", "1"]
    fd = os.open(folder, os.O_RDONLY)
    try:
        run = subprocess.run(command, stdin=fd, capture_output=True, timeout=10)
    finally:
        os.close(fd)
    error = b"cannot read standard input: " + os.strerror(errno.EISDIR).encode() + b"\n"
    case.assertEqual((run.returncode, run.stdout, run.stderr), (1, b"", error))
    run = subprocess.run(command, input=b"", capture_output=True, timeout=10)
    case.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))


def edited(folder, edits=(), files=(NODE, TEST)):
    """Copy the example and its test and change them."""
    for file in files:
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / file, folder / file)
    for file, old, new in edits:
        text = (folder / file).read_text()
        assert text.count(old) == 1, (file, old, text.count(old))
        (folder / file).write_text(text.replace(old, new))
    return folder


def read_log(path):
    """The entries in a state file, each with its term, name and text."""
    lines = path.read_bytes().split(b"\n") if path.exists() else [b"", b""]
    assert lines.pop() == b"" and all(line.endswith(b"\t") for line in lines[1:]), path
    return [tuple(line.split(b"\t")[:-1]) for line in lines[1:]]


class Request:
    def __init__(self, number, floor):
        # Every third request is a read, and some texts end with a CR.
        self.name = b"%s%d" % (b"r" if number % 3 == 2 else b"w", number)
        self.text = b"" if number % 3 == 2 else b"text %d%s" % (number, b"\r" * (number % 2))
        self.line = b"read\t" + self.name if number % 3 == 2 else b"write\t%s\t%s\t" % (self.name, self.text)
        # This request began after someone was told about the entry with this number.
        self.floor = floor
        self.answer = None


class Live:
    """Three real servers, a client and the network between them. All of it happens in one loop.

    While there is trouble, lines get lost, come late, come twice or overtake others. Servers get SIGKILL at random
    moments, and some of them send it to themselves in the middle of a save. Afterwards, every request has to get its
    answer.
    """

    CLIENT = 3

    def __init__(self, program, folder, seed):
        self.program, self.folder, self.random = program, folder, random.Random(seed)
        self.selector = selectors.DefaultSelector()
        self.plan, self.numbers = [], itertools.count()
        self.servers, self.parts, self.alone = [None] * 3, [b""] * 3, None
        self.trouble, self.tick_length = True, 0.003
        self.shot, self.plotting, self.kills, self.stops = set(), set(), 0, 0
        self.requests, self.target = [], 0
        for i in range(3):
            (folder / str(i)).mkdir()

    def state(self, i):
        return self.folder / str(i) / "log"

    def later(self, seconds, action, *arguments):
        heapq.heappush(self.plan, (time.monotonic() + seconds, next(self.numbers), action, arguments))

    # The servers

    def start(self, i):
        environment = {name: value for name, value in os.environ.items() if name not in ("STOP", "FAIL")}
        plotting = self.trouble and self.random.random() < 0.5
        if plotting:
            # Stop before one of the next steps of a save. Each save has six.
            environment["STOP"] = str(self.random.randint(1, self.random.choice((12, 150))))
        with open(self.folder / f"{i}.errors", "ab") as errors:
            server = subprocess.Popen([self.program, self.state(i), str(i), "3"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=errors, env=environment, bufsize=0)
        self.servers[i], self.parts[i] = server, b""
        if plotting:
            self.plotting.add(server)
        os.set_blocking(server.stdin.fileno(), False)
        self.selector.register(server.stdout, selectors.EVENT_READ, i)
        self.tick(i, server)

    def tick(self, i, server):
        if self.servers[i] is server:
            self.write(i, b"tick\n")
            self.later(self.tick_length * self.random.uniform(0.9, 1.1), self.tick, i, server)

    def write(self, i, line):
        """A line to a server that is down or too slow is lost."""
        try:
            if self.servers[i]:
                os.write(self.servers[i].stdin.fileno(), line)
        except (BlockingIOError, BrokenPipeError):
            pass

    def read(self, i):
        data = os.read(self.servers[i].stdout.fileno(), 65536)
        if not data:
            return self.ended(i)
        # A server that dies can leave a part of a line behind.
        *lines, self.parts[i] = (self.parts[i] + data).split(b"\n")
        for line in lines:
            to, message = line.split(b"\t", 1)
            self.send(i, int(to), message)

    def ended(self, i):
        server, self.servers[i] = self.servers[i], None
        self.close(server)
        if server.returncode != -signal.SIGKILL:
            raise AssertionError(f"server {i} ended with status {server.returncode}: {(self.folder / f'{i}.errors').read_text()}")
        if server in self.shot:
            self.kills += 1
        else:
            self.stops += 1
        self.later(self.random.uniform(0, 0.06) if self.trouble else 0, self.start, i)

    def close(self, server):
        self.selector.unregister(server.stdout)
        server.stdin.close()
        server.stdout.close()
        server.wait()

    def shoot(self, i):
        if self.servers[i]:
            self.shot.add(self.servers[i])
            self.servers[i].kill()

    # The network

    def send(self, source, to, message):
        delays = [0.0005]
        if self.trouble:
            if self.random.random() < 0.08 or self.alone in (source, to):
                return
            delays = [self.random.uniform(0, 0.06 if self.random.random() < 0.05 else 0.004)
                      for _ in range(2 if self.random.random() < 0.1 else 1)]
        for delay in delays:
            self.later(delay, self.arrive, source, to, message)

    def arrive(self, source, to, message):
        if to == self.CLIENT:
            self.client_hears(message)
        else:
            self.write(to, b"%d\t%s\n" % (source, message))

    def strike(self):
        if self.trouble:
            self.shoot(self.random.randrange(3))
            self.later(self.random.uniform(0.04, 0.3), self.strike)

    def cut_off(self):
        """Every now and then, one server hears nothing and nobody hears it."""
        self.alone = self.random.choice((None, None, 0, 1, 2)) if self.trouble else None
        if self.trouble:
            self.later(self.random.uniform(0.02, 0.2), self.cut_off)

    # The client

    def open(self):
        return [request for request in self.requests if request.answer is None]

    def begin(self, left=None):
        """Begin a request if fewer than four of them wait. With a number, stop after that many."""
        if self.trouble or left:
            if len(self.open()) < 4:
                floor = max((request.answer[0] for request in self.requests if request.answer), default=0)
                self.requests.append(Request(len(self.requests), floor))
                self.ask(self.requests[-1], 0.04)
                left = left and left - 1
            self.later(self.random.uniform(0.002, 0.02), self.begin, left)

    def ask(self, request, patience):
        if request.answer is None:
            self.send(self.CLIENT, self.target, request.line)
            self.later(patience, self.ask_another, request, min(1, 1.5 * patience))

    def ask_another(self, request, patience):
        if request.answer is None:
            self.target = self.random.randrange(3)
            self.ask(request, patience)

    def client_hears(self, message):
        what, *fields = message.split(b"\t")
        if what == b"elsewhere":
            leader = int(fields[0]) - 1
            if leader >= 0 and leader != self.target:
                self.target = leader
                for request in self.open():
                    self.send(self.CLIENT, leader, request.line)
            return
        assert what == b"done" and len(fields) == 3, message
        request = next((request for request in self.requests if request.name == fields[0]), None)
        assert request, ("nobody asked", message)
        answer = int(fields[1]), fields[2]
        assert request.answer in (None, answer), ("two answers", request.name, request.answer, answer)
        assert answer[0] > request.floor, ("an answer was old", request.name, answer, request.floor)
        request.answer = answer

    # The run

    def play(self, limit=60):
        for i in range(3):
            self.start(i)
        self.strike()
        self.cut_off()
        self.begin()
        end = time.monotonic() + limit
        while self.trouble or len(self.requests) < self.wanted or self.open() or not self.agree():
            if time.monotonic() > end:
                raise AssertionError(f"no end after {limit} s: {self.kills} kills, {self.stops} stops, "
                                     f"{len(self.open())} of {len(self.requests)} requests open, logs {self.logs()}")
            if self.trouble and self.kills >= 10 and self.stops >= 5:
                self.calm()
            if not self.trouble:
                # On a busy computer, the servers need longer ticks to get anywhere.
                self.tick_length = min(0.05, 0.003 * 2 ** int((time.monotonic() - self.calm_since) / 2))
            self.step()
        self.finish()

    def calm(self):
        self.trouble, self.alone, self.calm_since = False, None, time.monotonic()
        self.wanted = len(self.requests) + 12
        for i, server in enumerate(self.servers):
            if server in self.plotting:
                self.shoot(i)
        self.begin(12)

    def step(self):
        for key, _ in self.selector.select(max(0, min(0.05, self.plan[0][0] - time.monotonic()))):
            self.read(key.data)
        now = time.monotonic()
        while self.plan and self.plan[0][0] <= now:
            _, _, action, arguments = heapq.heappop(self.plan)
            action(*arguments)

    def logs(self):
        return [read_log(self.state(i)) for i in range(3)]

    def agree(self):
        """Do all state files have the same entries up to the last one that the client was told about?"""
        last = max(request.answer[0] for request in self.requests)
        first, *others = [log[:last] for log in self.logs()]
        return len(first) == last and all(other == first for other in others)

    def end(self):
        """End the servers in good order."""
        for server in self.servers:
            server.stdin.close()
        for i, server in enumerate(self.servers):
            while os.read(server.stdout.fileno(), 65536):
                pass
            self.servers[i] = None
            self.close(server)
            assert server.returncode == 0, (server.returncode, (self.folder / f"{i}.errors").read_text())
        assert self.agree(), self.logs()

    def finish(self):
        """Compare all answers with the logs at the end."""
        self.end()
        for log in self.logs():
            names = Counter(name for _, name, _ in log if name)
            assert not names or max(names.values()) == 1, names.most_common(1)
            for request in self.requests:
                place, text = request.answer
                assert log[place - 1][1:] == (request.name, request.text), (request.name, place, log[place - 1])
                last = next((text for _, _, text in reversed(log[:place]) if text), b"")
                assert text == last, (request.name, place, text, last)

    def clean(self):
        for server in filter(None, self.servers):
            server.kill()
            self.close(server)
        self.selector.close()


class Quiet:
    """Real servers and a network without trouble. A server gets its next lines when it is done with the ones before,
    so nothing depends on time and each run is the same. Every message can arrive more than once."""

    def __init__(self, program, folder, nodes=3, copies=1):
        self.program, self.folder, self.nodes, self.copies = program, folder, nodes, copies
        self.servers = {}
        self.waiting = {i: [] for i in range(nodes)}
        # How often a server sent each kind of message to each other one, and what the client got
        self.sent, self.heard = Counter(), []

    def start(self, *which):
        for i in which:
            command = [self.program, self.folder / str(i), str(i), str(self.nodes)]
            self.servers[i] = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.waiting[i].clear()

    def stop(self, *which):
        for server in [self.servers.pop(i) for i in which]:
            server.kill()
            server.communicate()

    def give(self, i, lines):
        """Take what the server sends until it refuses the last line, a read without a name."""
        server = self.servers[i]
        writer = threading.Thread(target=self.write, args=(server.stdin, b"".join(line + b"\n" for line in [*lines, b"999\tread"])))
        writer.start()
        for line in iter(server.stdout.readline, b"999\trefused\t\n"):
            assert line.endswith(b"\n"), f"server {i} ended with status {server.wait()}"
            to, message = line[:-1].split(b"\t", 1)
            if int(to) >= self.nodes:
                self.heard.append(message)
            else:
                self.sent[i, int(to), message.split(b"\t")[0].decode()] += 1
                self.waiting[int(to)] += [b"%d\t%s" % (i, message)] * self.copies
        writer.join()
        assert sum(self.sent.values()) < 50000, ("more and more messages", self.sent)

    @staticmethod
    def write(pipe, data):
        try:
            pipe.write(data)
            pipe.flush()
        except BrokenPipeError:
            pass

    def settle(self):
        """Go on until all messages have arrived. Those for a server that is down are lost."""
        while any(self.waiting.values()):
            for i, lines in self.waiting.items():
                self.waiting[i] = []
                if i in self.servers:
                    self.give(i, lines)

    def ask(self, i, *requests):
        """Give a server all requests at once. Return the answers once everything is quiet again."""
        self.heard.clear()
        self.give(i, [b"7\t" + request for request in requests for _ in range(self.copies)])
        self.settle()
        return self.heard[:]

    def tick(self, i, times=1):
        for _ in range(times):
            self.give(i, [b"tick"])
            self.settle()

    def elect(self, i):
        """Only this server gets ticks, so it becomes the leader."""
        self.sent.clear()
        for _ in range(40):
            self.tick(i)
            if any(kind == "add" for _, _, kind in self.sent):
                return self.sent.clear()
        raise AssertionError(f"server {i} never leads")

    def logs(self):
        return [read_log(self.folder / str(i)) for i in range(self.nodes)]

    def clean(self):
        self.stop(*self.servers)


class RealServers:
    """Compile an example, its simulation and a copy that stops in a save, all in the background. Mix this into a TestCase."""
    maxDiff = 4000

    @classmethod
    def setUpClass(cls):
        prefix = f"slop {cls.example.rpartition('_')[2]} "
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix=prefix))).resolve()
        cls.states = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix=prefix, dir=MEMORY))).resolve()
        cls.pool = cls.enterClassContext(ThreadPoolExecutor(max(4, min(8, os.cpu_count() or 4))))
        (cls.work / "parity.slop").write_text(cls.parity)
        cls.edited(cls.work)
        # Each server that stops in a save gets the same signal as one that is stopped from outside.
        hook = b"#include <signal.h>\n" + COUNT.replace(b"_exit(80)", b"raise(SIGKILL)")
        real, test = ROOT / f"examples/{cls.example}.slop", ROOT / f"examples/{cls.example}_test.slop"
        cls.builds = {
            "real": cls.pool.submit(compile_program, real, ROOT, cls.work / "real"),
            "mortal": cls.pool.submit(compile_program, real, ROOT, cls.work / "mortal", hook),
            "test": cls.pool.submit(compile_program, test, ROOT, cls.work / "simulation"),
            "parity": cls.pool.submit(compile_program, cls.work / "parity.slop", cls.work, cls.work / "parity"),
        }

    def program(self, name):
        return self.builds[name].result()

    def check_failure(self, run, state, problem, code=0):
        """Nobody has heard anything from this server."""
        if code:
            problem += b": " + os.strerror(code).encode()
        self.assertEqual((run.returncode, run.stdout, run.stderr), (1, b"", os.fsencode(state) + b": %s\n" % problem))

    def folder(self):
        return Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.states)))


class ReplicatedLogTests(RealServers, unittest.TestCase):
    example, parity, edited = "replicated_log", PARITY, staticmethod(edited)

    def run_real(self, state, lines=b"", node="0", nodes="1"):
        return subprocess.run([self.program("real"), state, node, nodes], input=lines, capture_output=True)

    def quiet(self, *arguments):
        servers = Quiet(self.program("real"), self.folder(), *arguments)
        self.addCleanup(servers.clean)
        return servers

    # What the simulation shows also holds for the real program.

    def test_real_servers_do_what_simulated_ones_do(self):
        """Give the lines of each simulated server to a real process, and to a new one after each crash."""
        def follow(seed):
            run = subprocess.run([self.program("parity"), str(seed)], capture_output=True, check=True)
            seen, leaders, folder = Counter(), set(), self.states / f"seed {seed}"
            folder.mkdir()
            lives = {}
            for line in run.stdout.split(b"\n")[:-1]:
                what, i, text = line.split(b"\t", 2)
                seen[what] += 1
                if what == b"start":
                    lives[i] = {b"in": [], b"out": [], b"file": []}
                    seen[b"power"] += text == b"power"
                elif what in (b"in", b"out", b"file"):
                    lives[i][what].append(text + b"\n")
                    if what == b"out" and text.split(b"\t")[1] == b"add":
                        leaders.add((text.split(b"\t")[2], i))
                elif what == b"end":
                    state = folder / i.decode()
                    real = self.run_real(state, lines=b"".join(lives[i][b"in"]), node=i.decode(), nodes="3")
                    self.assertEqual((real.returncode, real.stderr), (0, b""))
                    self.assertEqual(real.stdout.split(b"\n"), b"".join(lives[i][b"out"]).split(b"\n"), f"seed {seed}, server {i.decode()}")
                    self.assertEqual(state.read_bytes() if state.exists() else b"", b"".join(lives[i][b"file"]))
            self.assertEqual(seen[b"end"], seen[b"start"])
            self.assertEqual(seen[b"problem"], 0)
            # In one term, all messages with entries come from the same server.
            self.assertEqual(len({term for term, _ in leaders}), len(leaders))
            return seen[b"start"] > 3, seen[b"power"] > 0, seen[b"early"] > 0, len(leaders) > 1, seen[b"replaced"] > 0

        # The number of seeds in which servers start again, some of them after a power cut, or crash while they start,
        # and in which there is a second leader or a server replaces an entry. These numbers are always the same.
        # Choose other seeds if a change makes them too small.
        seeds = [sum(found) for found in zip(*self.pool.map(follow, range(1, 31)))]
        self.assertTrue(all(count >= least for count, least in zip(seeds, (15, 10, 4, 15, 3))), seeds)

    def test_three_real_servers_survive_trouble(self):
        """Kill them, lose and delay their messages, and check every answer. This is another run each time."""
        def play(seed):
            folder = self.states / f"live {seed}"
            folder.mkdir()
            live = Live(self.program("mortal"), folder, seed)
            try:
                live.play()
            except Exception as problem:
                raise AssertionError(f"SLOP_LOG_SEED={seed}: {problem!r}") from problem
            finally:
                live.clean()

        first = int(os.environ.get("SLOP_LOG_SEED", random.SystemRandom().randrange(10**9)))
        list(self.pool.map(play, range(first, first + 3)))

    # Real servers on a quiet network

    def test_a_text_that_ends_like_a_line_stays_whole(self):
        texts = [b"one\r", b"\r", b"two\r\r", b"\0\xff \r", b"\xc3\xa9"]
        requests = [b"write\tw%d\t%s\t" % item for item in enumerate(texts)]
        servers = self.quiet()
        servers.start(0, 1, 2)
        servers.elect(0)
        answers = [b"done\tw%d\t%d\t%s" % (i, i + 2, text) for i, text in enumerate(texts)]
        self.assertEqual(servers.ask(0, *requests), answers)
        # The next sign of life tells the others that all of this is committed.
        servers.tick(0, 3)
        log = [(b"1", b"", b""), *((b"1", b"w%d" % i, text) for i, text in enumerate(texts))]
        self.assertEqual(servers.logs(), [log] * 3)
        servers.stop(0, 1, 2)
        servers.start(0, 1, 2)
        servers.elect(2)
        self.assertEqual(servers.ask(2, *requests, b"read\tr"), [*answers, b"done\tr\t8\t" + texts[-1]])
        self.assertEqual(servers.logs(), [[*log, (b"2", b"", b""), (b"2", b"r", b"")]] * 3)

    def test_many_writes_at_once(self):
        """Each entry gets to each other server with about two messages, even if all messages come twice."""
        count, sent = 200, []
        for copies in (1, 2):
            servers = self.quiet(3, copies)
            servers.start(0, 1, 2)
            servers.elect(0)
            answers = servers.ask(0, *(b"write\tw%d\ttext %d" % (i, i) for i in range(count)))
            self.assertEqual(set(answers), {b"done\tw%d\t%d\ttext %d" % (i, i + 2, i) for i in range(count)})
            servers.tick(0, 3)
            self.assertEqual(servers.logs(), [[(b"1", b"", b""), *((b"1", b"w%d" % i, b"text %d" % i) for i in range(count))]] * 3)
            sent.append([servers.sent[0, i, "add"] for i in (1, 2)])
            # Each copy gets an answer of its own, but only the first answer makes the leader go on.
            self.assertLess(max(servers.sent.values()), 2.5 * copies * count, servers.sent)
        self.assertLess(max(sent[0]), 2.5 * count)
        self.assertEqual(sent[0], sent[1])

    def test_a_server_that_was_away_gets_each_entry_once(self):
        servers = self.quiet(3, 2)
        servers.start(0, 1)
        servers.elect(0)
        servers.ask(0, *(b"write\tw%d\ttext" % i for i in range(100)))
        servers.start(2)
        servers.sent.clear()
        servers.tick(0, 6)
        self.assertEqual(servers.logs()[2], servers.logs()[0])
        self.assertLess(servers.sent[0, 2, "add"], 110, servers.sent)

    @unittest.skipUnless(os.path.exists("/proc/self/status"), "needs /proc")
    def test_many_writes_at_once_need_little_memory(self):
        """The state file has 55 KB in the end, and the program writes 3,000 versions of it."""
        servers = self.quiet(1)
        servers.start(0)
        servers.tick(0, 6)
        self.assertEqual(len(servers.ask(0, *(b"write\tw%d\ttext %d" % (i, i) for i in range(3000)))), 3000)
        status = Path(f"/proc/{servers.servers[0].pid}/status").read_text()
        self.assertLess(int(re.search(r"VmHWM:\s*(\d+) kB", status)[1]), 20 << 10)

    # The edges of the real program

    def test_wrong_arguments(self):
        for arguments in ([], ["state"], ["state", "0"], ["state", "3", "3"], ["state", "0", "0"], ["state", "0", "3", "4"],
                          ["state", "x", "3"], ["state", "", "3"], ["state", "-1", "3"], ["state", "1.0", "3"], ["state", "9" * 30, "3"],
                          ["state", "0", "x"], ["state", "0", ""], ["state", "0", "-1"], ["state", "0", "9" * 30], ["state", "0", "100"]):
            with self.subTest(arguments):
                folder = self.folder()
                run = subprocess.run([self.program("real"), *arguments], cwd=folder, input=b"tick\n" * 9, capture_output=True)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, b"", b"usage: replicated_log FILE NODE NODES\n"))
                self.assertEqual(list(folder.iterdir()), [])

    def check_refused(self, state, text):
        state.write_bytes(text)
        run = self.run_real(state, nodes="3", lines=b"tick\n" * 20)
        self.check_failure(run, state, b"this is not the state of a node")
        self.assertEqual(state.read_bytes(), text)

    def test_a_damaged_state_file(self):
        """The program stops and leaves the file as it is."""
        state = self.folder() / "state"
        for text in (b"", b"hello\n", b"term\n", b"term\t1\n", b"term\tx\t0\n", b"term\t1\t4\n", b"term\t1000000000\t0\n", b"\0" * 9,
                     *(b"term\t2\t0\n" + entries for entries in (
                         b"x\n", b"\n", b"\t\t\t\n", b"3\tw\ttext\t\n", b"1000000000\tw\ttext\t\n", b"1\tw\ttext\t\n\n2\t\t\t\n",
                         # The last tab is missing, or the file ends in the middle of a text.
                         b"1\tw\ttext\n", b"1\tw\ttext", b"1\tw\ttext\t\n2\tw2\tte"))):
            with self.subTest(text):
                self.check_refused(state, text)

    def test_a_state_file_that_was_cut(self):
        """Every state file ends with a line break, and each line after the first one has three tabs."""
        first, line, last = b"term\t12\t2\n1\t\t\t\n", b"12\tw0\ttext 0\r\t", b"\n12\tr1\t\t\n"
        whole = first + line + last
        ends = [whole[:end] for end in range(len(whole)) if not whole[:end].endswith(b"\n")]
        state, taken = self.folder() / "state", []
        for cut in ends + [first + line[:end] + last for end in range(len(line))]:
            try:
                self.check_refused(state, cut)
            except AssertionError:
                taken.append(cut)
        self.assertEqual(taken, [])

    def test_stdin_error(self):
        check_stdin_error(self)

    def test_a_state_file_that_does_not_work(self):
        folder = self.folder()
        self.check_failure(self.run_real(folder, lines=b"tick\n" * 9), folder, b"cannot read the state of this node", errno.EISDIR)
        # The first tick that has something to save is the last one.
        state = folder / "missing/state"
        self.check_failure(self.run_real(state, nodes="3", lines=b"tick\n" * 30), state, b"cannot save the state of this node", errno.ENOENT)
        # A node also saves when it starts, because a power failure could still undo what it has read.
        for fail, code in (("1", "28"), ("6", "5")):
            state = folder / "state"
            state.write_bytes(b"term\t1\t0\n")
            run = subprocess.run([self.program("mortal"), state, "0", "3"], env=dict(os.environ, FAIL=fail, CODE=code),
                                 input=b"tick\n" * 30, capture_output=True)
            self.check_failure(run, state, b"cannot save the state of this node", int(code))
            self.assertEqual(state.read_bytes(), b"term\t1\t0\n")

    def test_lines_that_mean_nothing(self):
        state = self.folder() / "state"
        junk = (b"\nx\ntick tock\nTICK\n\t\n\ttick\n9\n9\t\n-1\tadd\t5\t0\t0\t0\n1\t\n1\tadd\n1\tadd\t-1\t0\t0\t0\n"
                b"1\tvote\tx\t0\t0\n0\tvote\t5\t0\t0\n7\tforget\tw\n7\tvote\t5\t0\t0\n\xff\0\t\xfe\0\n"
                # Terms, entries and nodes stay below 1,000,000,000.
                b"1\tvote\t1000000000\t0\t0\n1\tadd\t18446744073709551615\t0\t0\t0\n1\tadd\t99999999999999999999999\t0\t0\t0\n"
                b"1\tvote\t5\t1000000000\t0\n1\thas\t5\t18446744073709551615\n1\thello\t9\t0\n1\thello\t18446744073709551614\n"
                b"1000000000\twrite\tw\tx\n18446744073709551615\tread\tx\n99999999999999999999999\tread\tx\n")
        run = self.run_real(state, nodes="3", lines=junk + b"1\twrite\tw\tx\n2\tread\tr\n")
        self.assertEqual((run.returncode, run.stdout, run.stderr, state.exists()), (0, b"", b"", False))
        # They change nothing for the lines between them.
        good = [b"tick"] * 6 + [b"9\twrite\tw\ttext", b"9\tread\tr"]
        run = self.run_real(state, lines=b"".join(junk + line + b"\n" for line in good))
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"9\tdone\tw\t2\ttext\n9\tdone\tr\t3\ttext\n", b""))

    def check_that_it_goes_on(self, line, answer=b""):
        """The server takes part in elections after this line and again after a restart."""
        state = self.folder() / "state"
        for lines, start in ((line + b"\n", answer), (b"", b"")):
            run = self.run_real(state, nodes="3", lines=lines + b"tick\n" * 17)
            self.assertEqual((run.returncode, run.stderr), (0, b""), line)
            term = int(state.read_bytes().split(b"\t")[1])
            self.assertTrue(run.stdout.startswith(start) and run.stdout.endswith(b"2\tvote\t%d\t0\t0\n" % term), run.stdout)

    def test_lines_with_wrong_numbers(self):
        for line, answer in ((b"1\tadd\t5\t0\t7\t0", b""), (b"1\tadd\t5\t0\t0\t1000000000", b""), (b"1\tadd\t5\t0\t1000000000\t0", b""),
                             (b"1\tadd\t5\t0\t0\t0\t1000000000\tw\ttext\t", b""), (b"1\tvote\t5\t0\t18446744073709551615", b""),
                             (b"1\tadd\t5\t999999999\t5\t0", b"1\tlacks\t5\t0\n"), (b"1\tadd\t5\t0\t0\t999999999", b"1\thas\t5\t0\n"),
                             (b"1\thas\t5\t999999999", b""), (b"1\tlacks\t5\t999999999", b"")):
            with self.subTest(line):
                self.check_that_it_goes_on(line, answer)

    def test_a_line_with_the_last_term(self):
        """The state file can't have a later one, so this may be the end of all elections, but not of the node."""
        state = self.folder() / "state"
        for line in (b"1\tvote\t999999999\t0\t0\n", b""):
            run = self.run_real(state, nodes="3", lines=line + b"tick\n" * 17)
            self.assertEqual((run.returncode, run.stderr), (0, b""))

    def test_an_entry_of_a_later_term(self):
        """No entry in a state file has a later term than the node."""
        self.check_that_it_goes_on(b"1\tadd\t5\t0\t0\t0\t7\tw\ttext\t")

    def test_a_leader_that_hears_wrong_numbers(self):
        servers = self.quiet()
        servers.start(0, 1, 2)
        servers.elect(0)
        servers.give(0, [b"%d\t%s\t1\t%s" % (i, what, last) for i in (0, 1, 2) for what in (b"has", b"lacks", b"yes")
                         for last in (b"2", b"999999999", b"1000000000", b"18446744073709551615", b"-1", b"")])
        self.assertEqual(servers.ask(0, b"write\tw\ttext", b"read\tr"), [b"done\tw\t2\ttext", b"done\tr\t3\ttext"])
        servers.tick(0, 3)
        self.assertEqual(servers.logs(), [[(b"1", b"", b""), (b"1", b"w", b"text"), (b"1", b"r", b"")]] * 3)

    def test_requests_that_make_no_sense(self):
        """A write needs a text and a read has none. Both need a name, and nothing comes after them."""
        bad = {b"write": b"", b"write\t": b"", b"write\t\ttext": b"", b"write\tw": b"w", b"write\tw\t\t": b"w", b"write\tw\t\r\n": b"w",
               b"read": b"", b"read\t\t": b"", b"read\tr\ttext": b"r",
               # The text would be cut at the tab.
               b"write\tw\tone\ttwo": b"w", b"write\tw\tone\t\t": b"w", b"read\tr\t\ttext": b"r"}
        lines = b"".join(b"7\t%s\n" % request for request in bad)
        refused = b"".join(b"7\trefused\t%s\n" % name for name in bad.values())
        state = self.folder() / "state"
        run = self.run_real(state, nodes="3", lines=lines)
        self.assertEqual((run.returncode, run.stdout, run.stderr, state.exists()), (0, refused, b"", False))
        # A leader doesn't add them to its log either.
        run = self.run_real(state, lines=b"tick\n" * 6 + lines + b"7\twrite\tw\ttext\n")
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, refused + b"7\tdone\tw\t2\ttext\n", b""))
        self.assertEqual(state.read_bytes(), b"term\t1\t1\n1\t\t\t\n1\tw\ttext\t\n")

    def test_a_group_of_one(self):
        state = self.folder() / "state"
        # Nobody else has a vote, so this node leads after its first six ticks.
        run = self.run_real(state, lines=b"5\twrite\ta\tearly\n" + b"tick\n" * 6 +
                            b"5\tread\tr0\n5\twrite\ta\tone\r\n6\twrite\ta\ttwo\n5\tread\tr1\n")
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertEqual(run.stdout, b"5\telsewhere\t0\t0\n5\tdone\tr0\t2\t\n5\tdone\ta\t3\tone\n6\tdone\ta\t3\tone\n5\tdone\tr1\t4\tone\n")
        self.assertEqual(state.read_bytes(), b"term\t1\t1\n1\t\t\t\n1\tr0\t\t\n1\ta\tone\t\n1\tr1\t\t\n")
        # It still has everything after a restart. The end of the input cuts off the last line.
        run = self.run_real(state, lines=b"tick\n" * 11 + b"5\twrite\ta\tthree\n5\tread\tr2\n5\twrite\tb\tfour")
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertEqual(run.stdout, b"5\tdone\ta\t3\tone\n5\tdone\tr2\t6\tone\n")
        self.assertEqual(state.read_bytes(), b"term\t2\t1\n1\t\t\t\n1\tr0\t\t\n1\ta\tone\t\n1\tr1\t\t\n2\t\t\t\n2\tr2\t\t\n")

    def test_lines_that_come_in_pieces(self):
        """The program gets at most 64 KiB at once, so most of these pieces end in the middle of a line."""
        texts = [b"%d " % i + b"x" * 1000 for i in range(400)]
        run = self.run_real(self.folder() / "state", lines=b"tick\n" * 6 + b"".join(b"1\twrite\t%d\t%s\n" % item for item in enumerate(texts)))
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertEqual(run.stdout.splitlines(), [b"1\tdone\t%d\t%d\t%s" % (i, i + 2, text) for i, text in enumerate(texts)])

    # The simulation finds bugs that people really make.

    def test_one_run_of_the_simulation(self):
        for arguments in (["3"], ["0", "5"], ["6", "5"], ["x", "5"], ["3", "x"], ["3", "-1"], ["3", "5", "7"], ["3", ""]):
            with self.subTest(arguments):
                run = subprocess.run([self.program("test"), *arguments], capture_output=True, text=True)
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (2, "", "usage: replicated_log_test [SERVERS SEED], with 1 to 5 servers\n"))
        run = subprocess.run([self.program("test"), "2", "5"], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertRegex(run.stdout, r"\Anothing went wrong\n\nlet mut faults=Vec\[Fault\]\(\)\nfaults\.push\(Fault\(")
        self.assertIn("),5,faults,play)\n\n", run.stdout)
        self.assertRegex(run.stdout, r"\n +\d+  node \d leads term \d+\n")

    def hunt(self, name, edits):
        """Build the test with a planted bug and run it twice at the same time."""
        folder = edited(self.work / re.sub(r"\W", "_", name), edits)
        program = compile_program(folder / TEST, folder, folder / "test")
        runs = [subprocess.Popen([program], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        return [(*run.communicate(), run.returncode) for run in runs]

    def check_report(self, run, again, kind, most):
        self.assertEqual(run, again)
        report, errors, status = run
        self.assertEqual(status, 2 if kind == "a runtime error" else 1, report + errors)
        # After a runtime error, the message itself comes last.
        self.assertRegex(errors, r"\ASlop runtime error: .+\n\Z" if kind == "a runtime error" else r"\A\Z")
        wrong, seed, empty, start, *lines = report.split("\n")
        self.assertEqual((wrong.split(":")[0], empty, start), (kind, "", "let mut faults=Vec[Fault]()"), report)
        self.assertRegex(seed, r"\Afirst seen with seed \d+\Z")
        faults = lines[:lines.index("")]
        self.assertRegex(faults.pop(), r"\Alet found=replay\(Setup\(\d,1,(3000,1500|0,4000)\),\d+,faults,play\)\Z")
        for fault in faults:
            self.assertRegex(fault, r"\Afaults\.push\(Fault\([A-Z]\w+(,\d+){5}\)\) // at \d+ ms, (node|messages from node) \d ")
        self.assertLessEqual(len(faults), most, faults)
        # The trace ends with the failure.
        self.assertEqual((lines[-2][7:], lines[-1]), (wrong, ""), report)
        return [re.search(r"Fault\((\w+)", fault)[1] for fault in faults]

    def test_the_simulation_finds_planted_bugs(self):
        runs = self.pool.map(lambda item: self.hunt(item[0], item[1][2]), BUGS.items())
        for (name, (kind, most, _)), (run, again) in zip(BUGS.items(), runs):
            with self.subTest(name):
                self.check_report(run, again, kind, most)

    def test_a_lease_needs_clocks_that_agree(self):
        """Other faults alone can't break the lease, so the shortest list still has a wrong clock or a pause."""
        run, again = self.hunt("lease", LEASE)
        kinds = self.check_report(run, again, "an answer was old", 5)
        self.assertTrue({"Drift", "Pause"} & set(kinds), kinds)

    def test_a_lease_works_if_clocks_agree(self):
        """Leave out just the faults that make the length of a tick differ. Crashes and lost messages can't break the lease."""
        (out, errors, status), again = self.hunt("lease with steady clocks", [
            *LEASE, (TEST, "let found=hunt(setup,1,seeds,check)", "let found=hunt_with(setup,1,seeds,steady,check)"),
            (TEST, "fn fine(setup:Setup,", "fn steady(f:Fault)->Bool !{} = f.what!=Drift && f.what!=Pause\n\nfn fine(setup:Setup,"),
            (TEST, "use std.sim_net.{Check,Event,", "use std.sim_net.{Check,Event,Fault,What,"), (TEST, "disk,hunt,", "disk,hunt_with,")])
        self.assertEqual((out, errors, status), ("no entry was lost, changed or read too late\n", "", 0))


if __name__ == "__main__":
    unittest.main()
