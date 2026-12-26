"""The replicated key-value store as real processes, and its simulation with planted bugs."""

from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import errno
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
from typing import NamedTuple
import unittest

from tools import test_replicated_log
from tools.test_linearize import PLAYER, Call, commands, register
from tools.test_replicated_log import MEMORY, ROOT, compile_program
from tools.test_sim import COUNT


RAFT, STORE, NODE = (f"examples/replicated_kv/{name}.slop" for name in ("raft", "store", "node"))
TEST = "examples/replicated_kv_test.slop"

# Play the seeds in the arguments on a simulated network. Write down what each server gets and sends, one event after
# another, and its two files whenever its program stops.
PARITY = r"""
use examples.replicated_kv.node.{Server,new_server,start,tick,receive}
use examples.replicated_kv.raft.{Problem,base,command,next_field,size}
use std.fs.{ReplaceError}
use std.io.{FileError}
use std.sim.{peek,steps,trace}
use std.sim_net.{Event,Fault,Net,Node,Setup,What,disk,load_net,network,next_event,random_faults,running,save_net,send_net}

// A server of the simulation and the lines that it sent during one event
type Place = {node:Node,sent:Buffer}

fn load_it(p:Place,path:Bytes)->Result[Bytes,FileError] !{alloc,state} = load_net(p.node,path)
fn save_it(p:Place,path data:Bytes)->Result[Unit,ReplaceError] !{alloc,state} = save_net(p.node,path,data)
fn send_it(p:Place,to:usize,line:Bytes)->Unit !{alloc,state} = {
  buf_append(p.sent,say("out",p.node.id,join_bytes(number_text(to),join_bytes("\t",line))))
  send_net(p.node,to,line)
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

// The client is node 3 and has three callers. own has the server that it asks and its
// ticks, and then the number of the last request of each caller and a 1 while that one
// waits. seen has the text that a get last found for each key.
type Client = {own:Words,lines:Strings,seen:Strings}

fn add_field(b:Buffer,text:Bytes)->Unit !{alloc,state} = {
  buf_append(b,text)
  buf_push(b,9)
}

// Some keys and texts end with a CR, and the tab after them keeps it from being the end
// of a real line.
fn begin_call(client:Client,caller:usize)->Unit !{alloc,state} = {
  let n=word_get(client.own,2+2*caller)+1
  let kind=(n+caller)%5
  let what=if kind==0 then "get" else if kind==1 then "put" else if kind==2 then "cas" else if kind==3 then "get2" else "put2"
  let names="abc"
  let line=buffer()
  let place=n/3%2
  add_field(line,what)
  add_field(line,names[caller..caller+1])
  add_field(line,number_text(n))
  add_field(line,if place==0 then "x" else "y\r")
  if what=="cas" { add_field(line,text_get(client.seen,place)) }
  if what!="get" && what!="get2" { add_field(line,if n%8==0 then "" else join_bytes("text ",join_bytes(number_text(10*n+caller),if n%4==0 then "\r" else ""))) }
  if what=="get2" || what=="put2" { add_field(line,if place==0 then "y\r" else "x") }
  if what=="put2" { add_field(line,if n%4==0 then "" else number_text(n)) }
  text_set(client.lines,caller,buf_bytes(line))
  word_set(client.own,2+2*caller,n)
  word_set(client.own,3+2*caller,1)
}

fn ask_all(net:Net,client:Client)->Unit !{alloc,state} = {
  for caller in 0..3 {
    if word_get(client.own,3+2*caller)==1 { send_net(Node(net,3),word_get(client.own,0),text_get(client.lines,caller)) }
  }
}

fn client_tick(net:Net,client:Client)->Unit !{alloc,state} = {
  let ticks=word_get(client.own,1)+1
  word_set(client.own,1,ticks)
  for caller in 0..3 {
    if word_get(client.own,3+2*caller)==0 && word_get(client.own,2+2*caller)<20 {
      begin_call(client,caller)
      send_net(Node(net,3),word_get(client.own,0),text_get(client.lines,caller))
    }
  }
  if ticks%8==0 {
    word_set(client.own,0,(word_get(client.own,0)+1)%3)
    ask_all(net,client)
  }
}

fn client_hears(net:Net,client:Client,line:Bytes)->Unit !{alloc,state} = {
  if starts_with(line,0,"elsewhere\t") && line[10]>48 && usize(line[10]-49)!=word_get(client.own,0) {
    word_set(client.own,0,usize(line[10]-49))
    ask_all(net,client)
  }
  if starts_with(line,0,"done\t") {
    let caller=usize(line[5]-97)
    let mut rest=line[7..line.len]
    if parse_num(next_field(mut rest))==word_get(client.own,2+2*caller) {
      word_set(client.own,3+2*caller,0)
      let mut request=text_get(client.lines,caller)
      if next_field(mut request)=="get" { text_set(client.seen,word_get(client.own,2+2*caller)/3%2,rest) }
    }
  }
}

fn write_state(net:Net,i:usize)->Unit = {
  let text=peek(disk(net,i),"log")
  let mut from=0
  while from<text.len decreases text.len-from {
    let end=find_byte(text,from,10)
    print_bytes(say("log",i,text[from..end]))
    from=end+1
  }
  let state=peek(disk(net,i),"log.snapshot")
  if state!="" { print_bytes(say("snapshot",i,state[0..state.len-1])) }
  print_bytes(say("end",i,""))
}

fn member(a b c:Server,i:usize)->Server !{} = if i==0 then a else if i==1 then b else c

fn play(net:Net)->Unit = {
  let client=Client(words(8),strings(),strings())
  for i in 0..2 { text_set(client.seen,i,"") }
  let sent=buffer()
  let mut a=new_server(0,3,8)
  let mut b=a
  let mut c=a
  for step in 0..usize_max() {
    buf_clear(sent)
    let event=next_event(net)
    let i=match event { Start(node) => node, Tick(node) => node, Message(mail) => mail.to, Over => 4 }
    if i==4 { break }
    let before=steps(disk(net,i))
    let place=Place(Node(net,i),sent)
    match event {
      Start(node) => {
        if i<3 {
          let server=new_server(i,3,8)
          if i==0 { a=server }
          if i==1 { b=server }
          if i==2 { c=server }
          let how=trace(disk(net,i))
          print_bytes(say("start",i,if starts_with(how,how.len -| 14,"power failure\n") then "power" else ""))
          check(net,i,before,start(place,server,"log",load_it,save_it),"",sent)
        }
      },
      Tick(node) => {
        if i==3 { client_tick(net,client) }
        else { check(net,i,before,tick(place,member(a,b,c,i),"log",save_it,send_it),"tick",sent) }
      },
      Message(mail) => {
        if i==3 { client_hears(net,client,mail.data) } else {
          let server=member(a,b,c,i)
          let had=size(server.raft)
          let last=if had>base(server.raft) then command(server.raft,had) else ""
          let line=join_bytes(number_text(mail.from),join_bytes("\t",mail.data))
          check(net,i,before,receive(place,server,"log",mail.from,mail.data,save_it,send_it),line,sent)
          if running(net,i) && had>base(server.raft) && (size(server.raft)<had || command(server.raft,had)!=last) { print_bytes(say("replaced",i,"")) }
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
      play(network(setup,seed,list))
    }
  }
}
"""

# Each bug has the kind of failure that the hunt should name, the most faults that its shortest list may have and
# the edits that plant it. The normal test finds all of them but one. Some start with a later seed here, because the
# first failure takes longer to simplify.
SAVE = """  if get(raft,new_state())==1 {
    save_one(world,join_bytes(path,".snapshot"),snapshot_text(raft),store)?
    set(raft,new_state(),0)
  }
""", """  if get(raft,new_log())==1 {
    save_one(world,path,log_text(raft),store)?
    set(raft,new_log(),0)
  }
"""
SEND = """  save_raft(world,raft,path,store)?
""", """  for i in 0..word_len(raft.receivers) { send(world,word_get(raft.receivers,i),text_get(raft.lines,i)) }
  word_truncate(raft.receivers,0)
"""


def seeds(first, count=600):
    """Begin with another seed than 1, and take this many of them for a group of three."""
    return [(TEST, "hunt(setup,1,seeds,check)", f"hunt(setup,{first},seeds,check)"), (TEST, "fine(setup(3),share(runs,0,12),play)", f"fine(setup(3),{count},play)")]


BUGS = {
    # Another leader can have changed the text in the meantime.
    "answers a read right away": ("a wrong answer", 2, [
        (RAFT, " && is_confirmed(raft,read.round)", "")]),
    "reads before an entry of its own is committed": ("a wrong answer", 3, [
        (RAFT, "  if committed(raft)<first then first else committed(raft)\n", "  committed(raft)\n")]),
    "answers another client": ("a strange answer", 0, [
        (NODE, "  buf_append(line,request.client)", '  buf_append(line,join_bytes("X",request.client[1..request.client.len]))')]),
    "answers before the commit": ("a wrong answer", 0, [
        (NODE, "command_for(request))\n", 'command_for(request))\n  reply(server,from,request,"ok")\n')]),
    "commits without most of the group": ("a wrong answer", 2, [(RAFT, "  2*have>raft.nodes\n", "  2*have>=raft.nodes-1\n")]),
    "swaps in two steps": ("a wrong answer", 0, [
        (NODE, """ else { ask_for_change(server,from,request) }""", """ else {
      let swap=request.what=="cas" && text_of(server.store,request.key)==request.a
      ask_for_change(server,from,if swap then Request("put",request.client,request.number,request.key,request.b,"","") else request)
    }""")]),
    "does a repeated request again": ("a wrong answer", 2, [
        (STORE, "  if request.number<=last_number(store,request.client) { return () }\n", ""), *seeds(101, 300)]),
    "takes a snapshot without the last answers": ("the copies differ", 0, [
        (STORE, "for i in 0..map_len(store.clients) {\n    buf_append", "for i in 0..0 {\n    buf_append")]),
    "saves a snapshot that it gets without a look at it": ("the copies differ", 0, [
        (NODE, "    if !load_state(server.store,state) { return false }\n", "")]),
    "cuts the log before the snapshot is safe": ("a file is damaged", 1, [(RAFT, "".join(SAVE), "".join(reversed(SAVE)))]),
    "takes a file for safe that the disk may not have": ("a node forgets", 1, [
        (RAFT, "  Err(e) => Err(NotSaved(e))\n", "  Err(e) => match e { NotReplaced(why) => Err(NotSaved(e)), DurabilityUnknown(why) => Ok() }\n")]),
    "trusts what it reads after a power cut": ("a node forgets", 1, [
        (NODE, "  save_raft(world,raft,path,store)\n", "  Ok()\n")]),
    "forgets its vote": ("a node forgets", 2, [
        (RAFT, "    set(raft,vote(),from+1)\n    set(raft,new_log(),1)\n", "    set(raft,vote(),from+1)\n")]),
    "votes without a look at the log": ("a wrong answer", 1, [(RAFT, "  if enough && free {", "  if free {")]),
    "sends before it saves": ("no progress", 3, [(RAFT, "".join(SEND), "".join(reversed(SEND)))]),
}

# Read the first key when the request arrives and the second after the majority
# answers. A write can commit in between, even if no messages are lost.
TORN = [
    (NODE, "reads:Strings,waiting:Words", "reads:Strings,waiting:Words,early:Strings"),
    (NODE, "word_map(),words(0),strings(),words(0))", "word_map(),words(0),strings(),words(0),strings())"),
    (NODE, "  text_set(server.reads,word_len(server.waiting)/4,line)", """  text_set(server.reads,word_len(server.waiting)/4,line)
  match read_request(line) {
    Some(request) => text_set(server.early,word_len(server.waiting)/4,text_of(server.store,request.key)),
    None => ()
  }"""),
    (NODE, "        let value=text_of(server.store,request.key)",
     '        let value=if request.what=="get2" then text_get(server.early,i) else text_of(server.store,request.key)'),
    (NODE, "      text_set(server.reads,i-count,text_get(server.reads,i))",
     "      text_set(server.reads,i-count,text_get(server.reads,i))\n      text_set(server.early,i-count,text_get(server.early,i))"),
]


# Many real systems read like this. A leader answers at once while most nodes have answered a message that it sent
# during its last five ticks. For six ticks after such a message or a start, a node votes for nobody. This is right as
# long as all programs run and agree on the length of a tick. The tick of each round comes after the other numbers.
LEASE = [
    (RAFT, "fn own()->usize !{} = 11\n",
     "fn own()->usize !{} = 11\nfn ticks()->usize !{} = 16\n// The last tick with a message from a leader\nfn sign()->usize !{} = 17\n"),
    (RAFT, "Raft(id,nodes,words(16),", "Raft(id,nodes,words(18),"),
    (RAFT, "  set(raft,quiet(),get(raft,quiet())+1)\n", "  set(raft,quiet(),get(raft,quiet())+1)\n  set(raft,ticks(),get(raft,ticks())+1)\n"),
    (RAFT, "    set(raft,round_at(),0)\n", "    set(raft,round_at(),0)\n    word_truncate(raft.numbers,18)\n"),
    (RAFT, "fn next_round(raft:Raft)->Unit !{state} = set(raft,round_at(),get(raft,round_at())+1)\n", """fn next_round(raft:Raft)->Unit !{alloc,state} = {
  set(raft,round_at(),get(raft,round_at())+1)
  word_push(raft.numbers,get(raft,ticks()))
}
"""),
    (RAFT, "pub fn is_confirmed(raft:Raft,round:usize)->Bool !{state} = most(raft,raft.heard,round)\n", """pub fn has_lease(raft:Raft)->Bool !{state} = {
  for i in 0..raft.nodes {
    let round=word_get(raft.heard,i)
    if round>0 && most(raft,raft.heard,round) && get(raft,ticks())-word_get(raft.numbers,17+round)<5 { return true }
  }
  false
}
pub fn coming_round(raft:Raft)->usize !{state} = get(raft,round_at())+1
pub fn is_confirmed(raft:Raft,round:usize)->Bool !{state} = has_lease(raft) || most(raft,raft.heard,round)
"""),
    (RAFT, "    set(raft,leader(),from+1)\n", "    set(raft,leader(),from+1)\n    set(raft,sign(),get(raft,ticks()))\n"),
    (RAFT, "  if enough && free {", "  if enough && free && get(raft,ticks())-get(raft,sign())>=6 {"),
    # Without a lease, a read still waits for a round.
    (RAFT, "  let round=start_round(raft)", "  let round=if has_lease(raft) then coming_round(raft) else start_round(raft)"),
]


def edited(folder, edits=()):
    """Copy the example and its test and change them."""
    for file in (RAFT, STORE, NODE, TEST):
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / file, folder / file)
    for file, old, new in edits:
        text = (folder / file).read_text()
        assert text.count(old) == 1, (file, old, text.count(old))
        (folder / file).write_text(text.replace(old, new))
    return folder


def tabs(text):
    """Fields are separated by tabs, but these tests write spaces, which are easier to see."""
    return text.replace(" ", "\t").encode()


def spaces(line):
    return line.decode().replace("\t", " ")


def lines_of(text):
    return text.split("; ") if text else []


def snapshot_of(state):
    return state.with_name(state.name + ".snapshot")


def files_of(state):
    """The bytes of both files, or None for one that isn't there"""
    return [path.read_bytes() if path.exists() else None for path in (state, snapshot_of(state))]


class Known(NamedTuple):
    """What a node knows after the last entry in its log: a text for each key, and each client's last number and answer"""
    last: int
    texts: dict
    answers: dict


def read_files(state):
    """Do what the comments in raft.slop and store.slop say about the two files of a node."""
    # The node saves the snapshot first, so read it last. Then it can only be too new.
    log, snapshot = files_of(state)
    first, *entries = (log or b"term\t0\t0\t0\t0\n").split(b"\n")
    what, last, _, *fields = (snapshot or b"snapshot\t0\t0\t\n").split(b"\t")
    assert (entries.pop(), fields.pop(), what) == (b"", b"\n", b"snapshot"), (state, log, snapshot)
    last, base, texts, answers = int(last), int(first.split(b"\t")[3]), {}, {}
    assert base <= last, (state, log, snapshot)
    while fields:
        if fields[0] == b"key":
            _, key, text, *fields = fields
            texts[key] = text
        else:
            _, client, number, answer, *fields = fields
            answers[client] = int(number), answer
    for entry in entries[last - base:]:
        last += 1
        _, what, *fields, end = entry.split(b"\t") if entry.count(b"\t") > 1 else (0, b"", b"")
        assert end == b"", (state, entry)
        if what:
            client, number, key, *change = fields
            if int(number) > answers.get(client, (0, b""))[0]:
                if what == b"put2":
                    texts[key], other, value = change
                    texts[other] = value
                    answers[client] = int(number), b"ok"
                    continue
                swap = what == b"put" or texts.get(key, b"") == change[0]
                if swap:
                    texts[key] = change[-1]
                answers[client] = int(number), b"ok" if what == b"put" else b"yes" if swap else b"no"
    return Known(last, {key: text for key, text in texts.items() if text}, answers)


def explained(calls):
    """Is there an order of these calls of one key that explains all answers?

    A call never goes before one that had its answer when it began. One without an answer can also be left out. This
    tries the call with the first answer first and never looks at the same calls and the same text twice."""
    calls = sorted(calls, key=lambda call: call.end)
    needed = sum(1 << i for i, call in enumerate(calls) if call.reply is not None)
    seen, todo = set(), [(0, "")]
    while todo:
        now = done, text = todo.pop()
        if done & needed == needed:
            return True
        if now not in seen:
            seen.add(now)
            left = [i for i in range(len(calls)) if not done >> i & 1]
            for i in reversed(left):
                after = register(text, calls[i].call, calls[i].reply) if calls[i].start < calls[left[0]].end else None
                if after is not None:
                    todo.append((done | 1 << i, after))
    return False


class Caller:
    """One client. Its number on the network is also its name."""

    def __init__(self, number):
        self.number, self.name = number, b"c%d" % number
        # The number of its last request, that call in the history and the server that it asks
        self.count, self.call, self.target = 0, None, 0
        # The text that it last saw for each key, and its last put or cas that got an answer
        self.seen, self.changed = {}, (0, b"")


class Live(test_replicated_log.Live):
    """The same three servers and their network, but now with four clients and with snapshots all the time.

    Each client has one request at a time. If no answer comes, it asks again with the same number, maybe another server.
    Every now and then it gives up instead. requests has all calls and answers, and a CR is %0D there."""

    KEYS, LIMIT = (b"x", b"y"), 4

    def __init__(self, program, folder, seed):
        super().__init__(program, folder, seed)
        self.callers = [Caller(number) for number in range(3, 7)]
        self.clock, self.wanted = itertools.count(), 0
        self.given_up, self.snapshots, self.wrong = 0, 0, 0

    def start(self, i):
        environment = {name: value for name, value in os.environ.items() if name not in ("STOP", "FAIL")}
        plotting = self.trouble and self.random.random() < 0.5
        if plotting:
            # Stop before one of the next steps of a save. Each file has six.
            environment["STOP"] = str(self.random.randint(1, self.random.choice((24, 300))))
        with open(self.folder / f"{i}.errors", "ab") as errors:
            server = subprocess.Popen([self.program, self.state(i), str(i), "3", str(self.LIMIT)], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=errors, env=environment, bufsize=0)
        self.servers[i], self.parts[i] = server, b""
        if plotting:
            self.plotting.add(server)
        os.set_blocking(server.stdin.fileno(), False)
        self.selector.register(server.stdout, selectors.EVENT_READ, i)
        self.tick(i, server)

    def arrive(self, source, to, message):
        self.snapshots += message.startswith(b"state\t")
        if to >= 3:
            self.client_hears(self.callers[to - 3], message)
        else:
            self.write(to, b"%d\t%s\n" % (source, message))

    def send(self, source, to, message):
        """Clients still reach a server that is cut off from the others. It must not give them old answers."""
        alone = self.alone
        if max(source, to) >= 3:
            self.alone = None
        super().send(source, to, message)
        self.alone = alone

    # The clients

    def open(self):
        return [caller for caller in self.callers if caller.call is not None]

    def begin(self, left=None):
        """Once there is no more trouble, a number says how many requests are left. Then all callers are busy already."""
        if left is None:
            for caller in self.callers:
                self.next_call(caller)

    def next_call(self, caller):
        caller.call = None
        if not self.trouble and len(self.requests) >= self.wanted:
            return
        caller.count += 1
        key, what = self.random.choice(self.KEYS), self.random.choice((b"get", b"get", b"put", b"cas", b"cas"))
        # Some texts are empty or end with a CR.
        text = b"" if self.random.random() < 0.1 else b"t%d.%d%s" % (caller.number, caller.count, b"\r" * (caller.count % 4 == 0))
        change = {b"get": [], b"put": [text], b"cas": [caller.seen.get(key, b""), text]}[what]
        caller.line = b"\t".join([what, caller.name, b"%d" % caller.count, key, *change, b""])
        caller.key, caller.text = key, text
        caller.call = len(self.requests)
        self.requests.append(Call(caller.call, caller.number, key.decode(), self.word(b"\t".join([what, *change])), next(self.clock)))
        self.ask(caller, caller.call, 0.04)

    @staticmethod
    def word(text):
        return text.decode().replace("\r", "%0D")

    def ask(self, caller, call, patience):
        if caller.call == call:
            self.send(caller.number, caller.target, caller.line)
            self.later(patience, self.ask_another, caller, call, min(1, 1.5 * patience))

    def ask_another(self, caller, call, patience):
        if caller.call == call:
            if self.trouble and patience > 0.1 and self.random.random() < 0.3 and self.given_up < 12:
                self.given_up += 1
                self.next_call(caller)
            else:
                caller.target = self.random.randrange(3)
                self.ask(caller, call, patience)

    def client_hears(self, caller, message):
        what, *fields = message.split(b"\t")
        if what == b"elsewhere":
            leader = int(fields[0]) - 1
            if leader >= 0 and leader != caller.target:
                caller.target = leader
                if caller.call is not None:
                    self.send(caller.number, leader, caller.line)
            return
        assert (what, fields[0], len(fields)) == (b"done", caller.name, 3), message
        count, answer = int(fields[1]), fields[2]
        assert count <= caller.count, ("nobody asked", message)
        assert count != caller.changed[0] or answer == caller.changed[1], ("two answers", message, caller.changed)
        # This can also be the second answer, or one that comes after the caller has given up.
        if count == caller.count and caller.call is not None:
            call = self.requests[caller.call]
            self.requests[caller.call] = call._replace(end=next(self.clock), reply=self.word(answer))
            if call.call == "get":
                caller.seen[caller.key] = answer
            else:
                caller.changed = count, answer
                if answer != b"no":
                    caller.seen[caller.key] = caller.text
            caller.call = None
            self.later(self.random.uniform(0, 0.02), self.next_call, caller)

    # The end

    def logs(self):
        return [read_files(self.state(i)) for i in range(3)]

    def agree(self):
        """Do all servers know the same? The last message that was late can still change something."""
        first, *others = self.logs()
        return time.monotonic() > self.calm_since + 0.1 and all(other == first for other in others)

    def finish(self):
        """End the servers in good order and compare what they know with the answers."""
        for server in self.servers:
            server.stdin.close()
        for i, server in enumerate(self.servers):
            while os.read(server.stdout.fileno(), 65536):
                pass
            self.servers[i] = None
            self.close(server)
            assert server.returncode == 0, (server.returncode, (self.folder / f"{i}.errors").read_text())
        assert self.agree(), self.logs()
        known = self.logs()[0]
        for caller in self.callers:
            # A request without an answer can also be the last one that counts.
            last = known.answers.get(caller.name, (0, b""))
            assert last == caller.changed or caller.changed[0] < last[0] <= caller.count, (caller.name, caller.changed, last)
        # Read each key once more at the end.
        for key in self.KEYS:
            text = self.word(known.texts.get(key, b""))
            self.requests.append(Call(len(self.requests), 7, key.decode(), "get", next(self.clock), next(self.clock), text))

    def check(self, player):
        """Look for an order of all calls that explains the answers, once in here and once with std.linearize."""
        def ask(calls, *more):
            return subprocess.run([player], input=commands(calls, *more).encode(), capture_output=True, check=True).stdout.decode()

        def find(calls):
            return all(explained([call for call in calls if call.key == key.decode()]) for key in self.KEYS)

        said = ask(self.requests, "check 1000000")
        if said.startswith("violation"):
            said += ask(self.requests, f"explain 1000000 {said.split()[1]}")
        assert said == "fine\n" and find(self.requests), f"{said}{commands(self.requests)}"
        # They also agree about histories with a get that has the answer to another one.
        gets = [call for call in self.requests if call.call == "get" and call.reply is not None]
        for _ in range(5):
            one, other = self.random.sample(gets, 2)
            calls = self.requests[:]
            calls[one.n] = one._replace(reply=other.reply)
            fine = find(calls)
            assert ask(calls, "check 1000000").startswith("fine" if fine else "violation"), f"{fine}\n{commands(calls)}"
            self.wrong += not fine


class Quiet(test_replicated_log.Quiet):
    """The same for servers that take snapshots. The number of a client isn't in the answers that it gets."""

    def __init__(self, program, folder, nodes=3, copies=1, limit=1000, spare=False):
        super().__init__(program, folder, nodes, copies)
        self.limit = limit
        self.spare = spare

    def state(self, i):
        return self.folder / str(i)

    def start(self, *which):
        for i in which:
            command = [self.program, self.state(i), str(i), str(self.nodes), str(self.limit)]
            if self.spare:
                command.append("--spare")
            self.servers[i] = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.waiting[i].clear()

    def exchange(self, i, lines):
        """Take what the server sends until it refuses the last line, an empty request."""
        server = self.servers[i]
        writer = threading.Thread(target=self.write, args=(server.stdin, b"".join(line + b"\n" for line in [*lines, b"999\t"])))
        writer.start()
        for line in iter(server.stdout.readline, b"999\trefused\t\n"):
            assert line.endswith(b"\n"), f"server {i} ended with status {server.wait()}"
            yield line[:-1]
        writer.join()

    def give(self, i, lines):
        for line in self.exchange(i, lines):
            to, message = line.split(b"\t", 1)
            if int(to) >= self.nodes:
                self.heard.append(spaces(message))
            else:
                self.sent[i, int(to), message.split(b"\t")[0].decode()] += 1
                self.waiting[int(to)] += [b"%d\t%s" % (i, message)] * self.copies
        assert sum(self.sent.values()) < 50000, ("more and more messages", self.sent)

    def talk(self, i, lines):
        """Give one server these lines and keep what it sends away from the others."""
        return "; ".join(spaces(line) for line in self.exchange(i, map(tabs, lines_of(lines))))

    def ask(self, i, requests):
        return "; ".join(super().ask(i, *map(tabs, lines_of(requests))))

    def wait_for_votes(self, i):
        """What this server sends when it has waited for a leader for too long"""
        for _ in range(40):
            if asked := self.talk(i, "tick"):
                return asked
        raise AssertionError(f"server {i} never asks for votes")

    def lead(self, i):
        """This server leads term 1, and the messages that say so don't get anywhere."""
        self.wait_for_votes(i)
        self.talk(i, f"{(i + 1) % self.nodes} yes 1")

    def logs(self):
        return [read_files(self.state(i)) for i in range(self.nodes)]


class ReplicatedKvTests(unittest.TestCase):
    maxDiff = 4000

    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="slop kv "))).resolve()
        cls.states = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="slop kv ", dir=MEMORY))).resolve()
        cls.pool = cls.enterClassContext(ThreadPoolExecutor(max(4, min(8, os.cpu_count() or 4))))
        (cls.work / "parity.slop").write_text(PARITY)
        (cls.work / "player.slop").write_text(PLAYER)
        edited(cls.work)
        # Each server that stops in a save gets the same signal as one that is stopped from outside.
        hook = b"#include <signal.h>\n" + COUNT.replace(b"_exit(80)", b"raise(SIGKILL)")
        real = ROOT / "examples/replicated_kv.slop"
        cls.builds = {
            "real": cls.pool.submit(compile_program, real, ROOT, cls.work / "real"),
            "mortal": cls.pool.submit(compile_program, real, ROOT, cls.work / "mortal", hook),
            "test": cls.pool.submit(compile_program, ROOT / TEST, ROOT, cls.work / "simulation"),
            "parity": cls.pool.submit(compile_program, cls.work / "parity.slop", cls.work, cls.work / "parity"),
            "player": cls.pool.submit(compile_program, cls.work / "player.slop", cls.work, cls.work / "player"),
        }

    def program(self, name):
        return self.builds[name].result()

    def folder(self):
        return Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.states)))

    def run_real(self, state, lines=b"", node=0, nodes=1, limit=1000, program="real", spare=False, **settings):
        command = [self.program(program), state, str(node), str(nodes), str(limit)]
        if spare:
            command.append("--spare")
        return subprocess.run(command, input=lines, capture_output=True, env=dict(os.environ, **settings))

    def run_well(self, state, lines="", **arguments):
        """What a server sends for these lines until it ends in good order"""
        run = self.run_real(state, b"".join(tabs(line) + b"\n" for line in lines_of(lines)), **arguments)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        return "; ".join(map(spaces, run.stdout.split(b"\n")[:-1]))

    def write_files(self, state, log=None, snapshot=None):
        """The lines of each file, or None if there is none"""
        for path, text in ((state, log), (snapshot_of(state), snapshot)):
            path.unlink(missing_ok=True)
            if text is not None:
                path.write_bytes(b"".join(tabs(line) + b"\n" for line in lines_of(text)))

    def check_files(self, state, log, snapshot=None):
        """Compare the files with these lines."""
        found = [None if text is None else "; ".join(map(spaces, text.split(b"\n")[:-1])) for text in files_of(state)]
        self.assertEqual(found, [log, snapshot])

    def quiet(self, *arguments, **options):
        servers = Quiet(self.program("real"), self.folder(), *arguments, **options)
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
                    lives[i] = {b"in": [], b"out": [], b"log": [], b"snapshot": []}
                    seen[b"power"] += text == b"power"
                    seen[b"known"] += snapshot_of(folder / i.decode()).exists()
                elif what in (b"in", b"out", b"log", b"snapshot"):
                    lives[i][what].append(text + b"\n")
                    kind = text.split(b"\t")[1:3]
                    if what == b"out" and kind[0] == b"add":
                        leaders.add((kind[1], i))
                    seen[b"state"] += what == b"in" and kind[:1] == [b"state"]
                    if what == b"in" and kind and kind[0] in (b"put2", b"get2"):
                        seen[kind[0]] += 1
                elif what == b"end":
                    state, life = folder / i.decode(), {name: b"".join(lines) for name, lines in lives[i].items()}
                    real = self.run_real(state, life[b"in"], int(i), 3, 8)
                    self.assertEqual((real.returncode, real.stderr), (0, b""))
                    where = f"seed {seed}, server {i.decode()}"
                    self.assertEqual(real.stdout.split(b"\n"), life[b"out"].split(b"\n"), where)
                    self.assertEqual([text or b"" for text in files_of(state)], [life[b"log"], life[b"snapshot"]], where)
            self.assertEqual(seen[b"end"], seen[b"start"])
            self.assertEqual(seen[b"problem"], 0)
            self.assertTrue(seen[b"put2"] and seen[b"get2"], seed)
            # In one term, all messages with entries come from the same server.
            self.assertEqual(len({term for term, _ in leaders}), len(leaders))
            return seen[b"power"] > 0, seen[b"early"] > 0, len(leaders) > 1, seen[b"replaced"] > 0, seen[b"known"] > 0, seen[b"state"] > 0

        # The number of seeds in which servers start again after a power cut or crash while they start, in which there
        # is a second leader or a server replaces an entry, and in which one starts with a snapshot or gets one from the
        # leader. These numbers are always the same. Choose other seeds if a change makes them too small.
        seeds = [sum(found) for found in zip(*self.pool.map(follow, range(1, 31)))]
        self.assertTrue(all(count >= least for count, least in zip(seeds, (10, 4, 15, 1, 15, 15))), seeds)

    def test_three_real_servers_survive_trouble(self):
        """Kill them, lose and delay their messages, and check every answer. This is another run each time."""
        def play(seed):
            folder = self.states / f"live {seed}"
            folder.mkdir()
            live = Live(self.program("mortal"), folder, seed)
            try:
                live.play()
                live.check(self.program("player"))
            except Exception as problem:
                raise AssertionError(f"SLOP_KV_SEED={seed}: {type(problem).__name__}: {problem}") from problem
            finally:
                live.clean()
            return live.snapshots, live.wrong

        first = int(os.environ.get("SLOP_KV_SEED", random.SystemRandom().randrange(10**9)))
        with ThreadPoolExecutor(3) as pool:
            found = [sum(numbers) for numbers in zip(*pool.map(play, range(first, first + 6)))]
        self.assertTrue(all(found), f"SLOP_KV_SEED={first}: nobody got a snapshot, or no wrong answer was found, {found}")

    # One real server. The test says what the others send, so nothing depends on time.

    def check_talk(self, servers, *steps):
        for lines, answers in steps:
            self.assertEqual(servers.talk(0, lines), answers, f"after {lines}")

    def test_one_vote_in_each_term(self):
        servers = self.quiet()
        servers.start(0)
        self.check_talk(servers, ("1 vote 5 0 0", "1 yes 5"))
        for _ in range(2):
            self.check_talk(servers, ("2 vote 5 0 0; 1 vote 5 0 0", "2 no 5; 1 yes 5"),
                            # Questions of an earlier term get a no, and answers don't count.
                            ("2 vote 4 0 0; 1 add 4 0 0 0 1; 1 state 4 0 0 1 key x a ", "2 no 5; 1 no 5; 1 no 5"),
                            ("1 yes 4; 1 no 4; 1 has 4 0 1; 1 lacks 4 0 1", ""))
            servers.stop(0)
            servers.start(0)
        self.check_talk(servers, ("2 vote 6 0 0; 1 vote 6 0 0", "2 yes 6; 1 no 6"))
        # A node that asks for votes has already given its own one away.
        self.assertEqual(servers.wait_for_votes(0), "1 vote 7 0 0; 2 vote 7 0 0")
        self.check_talk(servers, ("1 vote 7 0 0", "1 no 7"))
        servers.stop(0)
        servers.start(0)
        self.check_talk(servers, ("1 vote 7 0 0; 1 vote 8 0 0", "1 no 7; 1 yes 8"))
        self.check_files(servers.state(0), "term 8 2 0 0")

    def test_no_vote_for_a_shorter_log(self):
        servers = self.quiet()
        servers.start(0)
        self.check_talk(servers, ("1 add 7 0 0 0 1 5 put c 1 x a ; 1 add 7 1 5 0 2 7 put c 2 x b ", "1 has 7 1 1; 1 has 7 2 2"),
                        # The term of the last entry counts more than the number of entries.
                        ("2 vote 8 0 0; 2 vote 8 1 7; 2 vote 8 2 5; 2 vote 8 9 6", "2 no 8; 2 no 8; 2 no 8; 2 no 8"), ("1 vote 8 2 7", "1 yes 8"),
                        ("2 vote 9 1 8", "2 yes 9"), ("1 vote 10 3 7", "1 yes 10"))
        # The same holds if the last entry is in a snapshot.
        self.check_talk(servers, ("1 state 10 4 9 1 key x c ", "1 has 10 4 1"), ("2 vote 11 3 9; 2 vote 11 9 8", "2 no 11; 2 no 11"), ("2 vote 11 4 9", "2 yes 11"))

    def test_an_election_needs_most_votes(self):
        servers = self.quiet(5)
        servers.start(0)
        ask = "; ".join(f"{i} vote 1 0 0" for i in range(1, 5))
        self.check_talk(servers, ("; ".join(["tick"] * 5), ""), ("tick", ask),
                        # Each node only counts once, and the leader of a later term ends all this.
                        ("1 yes 1; 1 yes 1; 0 yes 1; 2 no 1", ""), ("3 yes 1", "; ".join(f"{i} add 1 0 0 0 1 1 " for i in range(1, 5))),
                        ("4 no 3; 4 yes 1; 4 yes 3; 7 put c 1 x a", "7 elsewhere 0 3"))
        self.assertEqual(servers.wait_for_votes(0), "; ".join(f"{i} vote 4 1 1" for i in range(1, 5)))
        # Another node leads this term already.
        self.check_talk(servers, ("1 yes 4; 2 add 4 0 0 0 1", "2 has 4 0 1"), ("3 yes 4; 4 yes 4; 7 get c 1 x", "7 elsewhere 3 4"))

    def test_synchronized_election_in_a_large_group(self):
        """Nodes 0 and 11 used to tie every term and split the vote between two groups of 11."""
        servers = self.quiet(22)
        servers.start(*range(22))
        for i in range(22):
            servers.give(i, [b"tick"] * 6)
        # Messages within each group arrive first.
        for i, lines in servers.waiting.items():
            lines.sort(key=lambda line: int(line.split(b"\t")[0]) // 11 != i // 11)
        servers.settle()
        self.assertEqual(len({i for i, _, kind in servers.sent if kind == "add"}), 1)

    def test_an_entry_of_an_earlier_term_is_not_committed_alone(self):
        """This is figure 8 of the Raft paper. Most nodes have the entry, but another leader can still replace it."""
        for lucky in (True, False):
            servers = self.quiet()
            servers.start(0)
            self.check_talk(servers, ("1 add 1 0 0 0 1 1 put c 1 x a ", "1 has 1 1 1"))
            self.assertEqual(servers.wait_for_votes(0), "1 vote 2 1 1; 2 vote 2 1 1")
            self.check_talk(servers, ("1 yes 2", "1 add 2 1 1 0 1 2 ; 2 add 2 1 1 0 1 2 "), ("1 lacks 2 0 1", "1 add 2 0 0 0 2 1 put c 1 x a "),
                            # Now node 1 has it too, and still no more than 0 entries are committed.
                            ("1 has 2 1 2", "1 add 2 1 1 0 2 2 "), ("7 put c 1 x a", "1 add 2 2 2 0 3 2 put c 1 x a ; 2 add 2 2 2 0 3 2 put c 1 x a "))
            if lucky:
                # An entry of its own term commits all entries before it.
                self.check_talk(servers, ("1 has 2 2 3", "7 done c 1 ok"))
            else:
                self.check_talk(servers, ("2 add 3 0 0 0 1 3 put d 1 x b ", "2 has 3 1 1"))
                self.check_files(servers.state(0), "term 3 0 0 0; 3 put d 1 x b ")

    def test_the_spare_cannot_complete_a_majority(self):
        servers = self.quiet(5, spare=True)
        servers.start(0, 1, 4)
        servers.tick(4, 40)
        self.assertFalse(servers.sent)
        servers.tick(0, 40)
        self.assertFalse(any(kind == "add" for _, _, kind in servers.sent))
        self.assertNotIn("done", servers.ask(0, "put w 1 x early"))
        servers.start(2)
        servers.elect(0)
        servers.stop(2)
        # The spare follows the log, but even repeated acknowledgments
        # from these three machines cannot commit a write or grant a read.
        self.assertEqual(servers.ask(0, "put w 1 x a; get r 1 x"), "")
        servers.tick(0, 6)
        self.assertEqual(servers.heard, [])
        self.assertIn(b"put\tw\t1\tx\ta", servers.state(4).read_bytes())
        self.assertIn("replaced 2", servers.ask(0, "replace 2"))
        self.assertEqual(servers.ask(0, "get r 2 x"), "done r 2 a")

    def test_replace_a_missing_voter(self):
        """A cold spare joins by snapshot. The old voter no longer counts after it comes back."""
        servers = self.quiet(5, limit=2, spare=True)
        servers.start(0, 1, 2)
        servers.elect(0)
        self.assertEqual(servers.ask(0, "put2 w 1 x a y b"), "done w 1 ok")
        self.assertEqual(servers.ask(0, "cas c 1 x a c"), "done c 1 yes")
        self.assertEqual(servers.ask(0, "replace 3"), "replaced 3")
        # A second proposal learns the outcome instead of replacing another voter.
        self.assertEqual(servers.ask(0, "replace 1"), "replaced 3")
        self.assertEqual(servers.ask(0, "put w 2 y d"), "done w 2 ok")
        servers.start(3, 4)
        servers.tick(0, 15)
        self.assertGreater(servers.sent[0, 4, "state"], 0)
        for i in range(5):
            self.assertIn(b"spare\t3\t", snapshot_of(servers.state(i)).read_bytes())
        servers.stop(*range(5))
        servers.start(0, 1, 3)
        servers.tick(3, 40)
        servers.sent.clear()
        servers.tick(0, 40)
        self.assertFalse(any(kind == "add" for _, _, kind in servers.sent))
        servers.stop(3)
        servers.start(4)
        servers.elect(4)
        self.assertEqual(servers.ask(4, "get2 r 1 x y"), "done r 1 c d")
        self.assertEqual(servers.ask(4, "cas c 1 x a c"), "done c 1 yes")
        self.assertEqual(servers.ask(4, "replace 0"), "replaced 3")
        self.assertEqual(servers.ask(4, "put2 w 3 y e x f"), "done w 3 ok")
        servers.stop(1)
        servers.start(3)
        servers.tick(4, 5)
        self.assertEqual(servers.ask(4, "get r 2 y; put w 4 x z"), "")
        servers.tick(4, 5)
        self.assertEqual(servers.heard, [])

    def test_replace_the_only_node_that_knows_about_it(self):
        """The outgoing leader crashes before sending the entry. Nobody else is up to date."""
        servers = self.quiet(3, spare=True)
        servers.start(0, 1, 2)
        servers.elect(0)
        self.assertEqual(servers.ask(0, "put w 1 x a"), "done w 1 ok")
        dropped = servers.talk(0, "7 replace 0")
        self.assertIn("replace 0", dropped)
        self.assertNotIn("replaced", dropped)
        servers.stop(0)
        servers.start(0)
        servers.elect(0)
        servers.tick(0, 6)
        self.assertIn("elsewhere", servers.ask(0, "get r 1 x"))
        servers.stop(0)
        servers.elect(2)
        self.assertEqual(servers.ask(2, "replace 1"), "replaced 0")
        self.assertEqual(servers.ask(2, "get r 2 x"), "done r 2 a")

    def test_a_late_snapshot_ends_a_campaign(self):
        """A delayed snapshot can tell the candidate its replacement already committed."""
        servers = self.quiet(5, spare=True)
        self.write_files(servers.state(0), "group 5 2 1 0 0; 1 ; 2 replace 0 ")
        servers.start(0)
        self.assertIn("1 vote 3 2 2", servers.wait_for_votes(0))
        self.assertEqual(servers.talk(0, "1 state 2 2 2 7 spare 0 "), "1 no 3")
        self.assertEqual(servers.talk(0, "2 yes 3; 3 yes 3; 4 yes 3"), "")
        self.assertIn("elsewhere", servers.talk(0, "7 put w 1 x late"))

    def test_retirement_is_durable_before_reply(self):
        """Power can fail before anyone hears that the retiring leader committed a change."""
        servers = self.quiet(3, spare=True, limit=1000)
        servers.start(0, 1, 2)
        servers.elect(0)
        self.assertEqual(servers.ask(0, "replace 0"), "replaced 0")
        servers.stop(0, 1, 2)
        servers.start(0, 1, 2)
        self.assertEqual(servers.talk(0, "; ".join(["tick"] * 40)), "")
        self.assertIn(b"spare\t0\t", snapshot_of(servers.state(0)).read_bytes())
        servers.elect(1)
        self.assertEqual(servers.ask(1, "replace 1"), "replaced 0")

    def test_conflicting_replacements_after_a_partition(self):
        """The old leader saves a proposal alone. A different voter wins the other side of the partition."""
        servers = self.quiet(5, spare=True, limit=50)
        servers.start(*range(5))
        servers.elect(0)
        self.assertEqual(servers.ask(0, "put2 w 1 x a y b"), "done w 1 ok")
        stale = servers.talk(0, "7 replace 3")
        self.assertNotIn("replaced", stale)
        # Disconnect 0, retaining its memory and durable log.
        old = servers.servers.pop(0)
        try:
            servers.elect(1)
            self.assertEqual(servers.ask(1, "replace 0"), "replaced 0")
            self.assertEqual(servers.ask(1, "cas c 1 x a d"), "done c 1 yes")
        finally:
            servers.servers[0] = old
        self.assertNotIn("done", servers.talk(0, "7 get2 r 1 x y"))
        for line in lines_of(stale):
            to, message = line.split(" ", 1)
            servers.give(int(to), [tabs("0 " + message)])
        servers.settle()
        servers.tick(1, 12)
        self.assertNotIn("replaced 3", servers.heard)
        self.assertEqual(servers.ask(1, "get2 r 2 x y"), "done r 2 d b")
        for i in range(5):
            log = servers.state(i).read_bytes()
            self.assertNotIn(b"\treplace\t", log)
            self.assertIn(b"spare\t0\t", snapshot_of(servers.state(i)).read_bytes())

    def test_power_loss_while_saving_membership(self):
        """A committed replacement survives a newer snapshot with an older log, including the suffix."""
        messages = ("1 add 1 0 0 0 1 1 put c 1 x a ; 1 add 1 1 1 1 2 1 replace 0 ; "
                    "1 add 1 2 1 1 3 1 cas c 2 x a b ; 1 add 1 3 1 2 4")
        data = b"".join(tabs(line) + b"\n" for line in lines_of(messages))
        want = self.folder() / "want"
        self.run_well(want, messages, spare=True, nodes=3)
        self.check_files(want, "group 3 1 0 2 1; 1 cas c 2 x a b ", "snapshot 2 1 spare 0 key x a client c 1 ok ")
        between = 0
        for stop in itertools.count(1):
            state = self.folder() / "state"
            run = self.run_real(state, data, spare=True, nodes=3, program="mortal", STOP=str(stop))
            if run.returncode == 0:
                break
            self.assertEqual((run.returncode, run.stderr), (-signal.SIGKILL, b""))
            log, snapshot = files_of(state)
            if snapshot and b"\treplace\t" in log:
                between += 1
                # No contact with any peer before we check that 0 cannot run.
                self.assertEqual(self.run_well(state, "; ".join(["tick"] * 40), spare=True, nodes=3), "")
                self.assertEqual(files_of(state), files_of(want))
            self.run_well(state, messages, spare=True, nodes=3)
            self.assertEqual(files_of(state), files_of(want), stop)
        self.assertGreater(between, 0)

    def test_only_one_replacement_fits_the_files(self):
        state = self.folder() / "state"
        for log, snapshot in (("group 3 4 1 2 1; 4 replace 1 ", "snapshot 2 1 spare 0 "),
                              ("group 3 4 1 0 0; 3 replace 0 ; 4 replace 1 ", None),
                              ("group 3 4 1 2 1", "snapshot 2 1 spare 3 "),
                              ("group 3 4 1 2 1", "snapshot 2 1 spare 1"),
                              ("group 3 4 1 2 1", "snapshot 2 1 key x a ")):
            self.write_files(state, log, snapshot)
            run = self.run_real(state, spare=True, nodes=3)
            self.check_failure(run, state, b"this is not the state of a node")
            self.check_files(state, log, snapshot)
        # A snapshot before a pending change keeps the newer configuration from the suffix.
        self.write_files(state, "group 3 4 1 2 1; 4 replace 1 ", "snapshot 2 1 spare 2 ")
        self.assertEqual(self.run_well(state, "; ".join(["tick"] * 20), spare=True, nodes=3), "2 vote 5 3 4")

    def test_spare_mode_is_explicit_and_stable(self):
        servers = self.quiet(5, spare=True)
        servers.start(0)
        for request in ("replace", "replace -1", "replace 4", "replace 5", "replace 3 2", "replace x"):
            self.assertEqual(servers.talk(0, f"7 {request}"), f"7 refused {request}")
        servers.stop(0)
        before = files_of(servers.state(0))
        for args in (["5"], ["7", "--spare"]):
            run = subprocess.run([self.program("real"), servers.state(0), "0", *args], input=b"tick\n", capture_output=True)
            self.assertEqual((run.returncode, run.stdout), (1, b""))
            self.assertEqual(files_of(servers.state(0)), before)
        servers = self.quiet(5)
        servers.start(0)
        self.assertEqual(servers.talk(0, "7 replace 0"), "7 refused replace 0")
        servers.stop(0)
        run = subprocess.run([self.program("real"), servers.state(0), "0", "5", "--spare"], input=b"", capture_output=True)
        self.assertEqual(run.returncode, 1)

    def test_read_index_after_competing_swaps(self):
        """Both clients saw a. Only one can replace it, even across compaction and re-election."""
        servers = self.quiet(limit=2)
        servers.start(0, 1, 2)
        servers.elect(0)
        self.assertEqual(servers.ask(0, "put2 w 1 x a y b"), "done w 1 ok")
        swaps = "cas c 1 x a first; cas d 1 x a second"
        self.assertEqual(servers.ask(0, swaps), "done c 1 yes; done d 1 no")
        servers.tick(0, 6)
        servers.stop(0, 1, 2)
        servers.start(0, 1, 2)
        servers.elect(1)
        self.assertEqual(servers.ask(1, swaps), "done c 1 yes; done d 1 no")
        servers.tick(1, 6)

        def files():
            # Replacing a file with identical contents still counts as a write.
            paths = [path for i in range(3) for path in (servers.state(i), snapshot_of(servers.state(i)))]
            return [(p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in paths]

        before = files()
        for i in range(1, 21):
            self.assertEqual(servers.ask(1, f"get r {i} x; get2 s {i} y x"), f"done r {i} first; done s {i} b first")
        self.assertEqual(files(), before)
        # A successful retry must not repeat the swap, and a failed one stays failed.
        self.assertEqual(servers.ask(1, "put w 2 x a"), "done w 2 ok")
        self.assertEqual(servers.ask(1, swaps + "; get r 21 x"), "done c 1 yes; done d 1 no; done r 21 a")

    def test_read_index_needs_distinct_current_voters(self):
        servers = self.quiet(5)
        servers.start(0)
        servers.wait_for_votes(0)
        servers.talk(0, "1 yes 1; 2 yes 1; 1 has 1 1 1; 2 has 1 1 1")
        self.assertEqual(len(lines_of(servers.talk(0, "7 get2 c 1 x y"))), 4)
        self.check_talk(servers, ("1 has 1 1 2; 1 has 1 1 2; 2 has 1 1 1; 0 has 1 1 2", ""),
                        ("2 has 1 1 2", "7 done c 1  "))

    def test_a_read_waits_for_its_own_round(self):
        servers = self.quiet()
        servers.start(0)
        servers.lead(0)
        # A new leader doesn't know what is committed before the first entry of its own term is.
        self.check_talk(servers, ("7 get c 1 x", "1 add 1 1 1 0 2; 2 add 1 1 1 0 2"), ("1 has 1 0 2; 2 lacks 1 0 2", "2 add 1 0 0 0 3 1 "), ("1 has 1 1 1", "7 done c 1 "),
                        ("7 get c 2 x", "1 add 1 1 1 1 4; 2 add 1 1 1 1 4"),
                        # These are answers to earlier messages, and one that can't be real.
                        ("1 has 1 1 1; 2 has 1 1 3; 1 has 1 1 99", ""), ("1 has 1 1 4", "7 done c 2 "),
                        # A node that lacks entries still follows this leader.
                        ("7 get c 3 x", "1 add 1 1 1 1 5; 2 add 1 1 1 1 5"), ("2 lacks 1 0 5", "7 done c 3 "),
                        ("7 get c 4 x; 8 get d 1 y", "1 add 1 1 1 1 6; 2 add 1 1 1 1 6; 1 add 1 1 1 1 7; 2 add 1 1 1 1 7"),
                        ("2 has 1 1 6", "7 done c 4 "), ("1 has 1 1 7", "8 done d 1 "))
        # The read began after the put was committed, so it has to see it.
        self.check_talk(servers, ("7 put c 5 x a", "1 add 1 1 1 1 8 1 put c 5 x a ; 2 add 1 1 1 1 8 1 put c 5 x a "),
                        ("8 get d 2 x", "1 add 1 2 1 1 9; 2 add 1 2 1 1 9"), ("1 has 1 2 8", "7 done c 5 ok"), ("1 has 1 2 9", "8 done d 2 a"))

    def test_a_node_that_lost_its_term_answers_no_reads(self):
        servers = self.quiet()
        servers.start(0)
        servers.lead(0)
        self.check_talk(servers, ("1 has 1 1 1", ""), ("7 get c 1 x", "1 add 1 1 1 1 2; 2 add 1 1 1 1 2"), ("1 has 1 1 2", "7 done c 1 "),
                        ("7 get c 2 x", "1 add 1 1 1 1 3; 2 add 1 1 1 1 3"), ("1 has 1 1 3", "7 done c 2 "),
                        ("7 get c 3 x", "1 add 1 1 1 1 4; 2 add 1 1 1 1 4"), ("2 no 2", ""),
                        ("1 has 1 1 4; 1 has 2 1 4; 2 has 2 1 4", ""), ("7 get c 3 x", "7 elsewhere 0 2"))
        # Now it leads again, and the old rounds and reads don't count anymore.
        self.assertEqual(servers.wait_for_votes(0), "1 vote 3 1 1; 2 vote 3 1 1")
        self.check_talk(servers, ("1 yes 3", "1 add 3 1 1 1 1 3 ; 2 add 3 1 1 1 1 3 "), ("1 has 3 2 1", ""),
                        ("7 get c 3 x", "1 add 3 2 3 2 2; 2 add 3 2 3 2 2"), ("1 has 1 2 2; 1 has 3 2 1", ""), ("1 has 3 2 2", "7 done c 3 "))

    def test_a_leader_that_was_cut_off_gives_no_old_answer(self):
        servers = self.quiet()
        servers.start(0, 1, 2)
        servers.elect(0)
        self.assertEqual(servers.ask(0, "put c 1 x old; get c 2 x"), "done c 1 ok; done c 2 old")
        # The others hear nothing from node 0 for a while.
        alone = servers.servers.pop(0)
        servers.elect(1)
        self.assertEqual(servers.ask(1, "put c 3 x new; get c 4 x"), "done c 3 ok; done c 4 new")
        servers.servers[0] = alone
        self.assertEqual(servers.ask(0, "get d 1 x"), "")
        # Their answers have told it about the new term.
        self.assertRegex(servers.ask(0, "get d 1 x"), r"\Aelsewhere [02] \d+\Z")
        self.assertEqual(servers.ask(1, "get d 1 x"), "done d 1 new")

    def test_a_leader_that_nobody_answers(self):
        """The others may still hear it, so it has to stop, or they never look for another leader."""
        for alive in (0, 1):
            servers = self.quiet(4)
            servers.start(0)
            servers.wait_for_votes(0)
            servers.talk(0, "1 yes 1; 2 yes 1")
            servers.talk(0, "tick; 1 has 1 1 1; 2 has 1 1 1; tick")
            for _ in range(5):
                # One answer is not enough in a group of four. The answers come late, but there are some.
                self.assertRegex(servers.talk(0, "; ".join(["tick"] * 5)), r"\A1 add 1 1 1 1 \d+; ")
                sent = servers.talk(0, "7 get c 1 x").split("; ")
                self.assertEqual(len(sent), 3)
                round = sent[0].split(" ")[6]
                self.assertEqual(servers.talk(0, f"1 has 1 1 {round}" + f"; 2 has 1 1 {round}" * alive), "7 done c 1 " * alive)
                if not alive:
                    break
            said = []
            while said[-4:] != [""] * 4:
                said.append(servers.talk(0, "tick"))
            # It goes on for 16 ticks after the first message without enough answers.
            self.assertIn(len(said), (range(20, 24) if alive else range(14, 18)), said)
            self.check_talk(servers, ("7 get c 1 x", "7 elsewhere 0 1"))
            # Later, it asks for votes like any other node.
            self.assertEqual(servers.wait_for_votes(0), "; ".join(f"{i} vote 2 1 1" for i in (1, 2, 3)))

    def test_requests_that_come_again_too_early(self):
        servers = self.quiet()
        servers.start(0)
        servers.lead(0)
        add = "1 add 1 1 1 1 2 1 put c 2 x new ; 2 add 1 1 1 1 2 1 put c 2 x new "
        self.check_talk(servers, ("1 has 1 1 1", ""), ("7 put c 2 x new", add),
                        # The entry is in the log already. The answer goes to the client that asked last.
                        ("7 put c 2 x new; 8 put c 2 x new", ""),
                        # An earlier request that comes late doesn't change that.
                        ("9 put c 1 x old", ""), ("1 has 1 2 2", "8 done c 2 ok"))
        self.check_files(servers.state(0), "term 1 1 0 0; 1 ; 1 put c 2 x new ")
        # This leader doesn't know what became of the request, so it adds it once more.
        self.check_talk(servers, ("7 put c 3 x a", "1 add 1 2 1 2 3 1 put c 3 x a ; 2 add 1 2 1 2 3 1 put c 3 x a "), ("2 no 2", ""))
        servers.wait_for_votes(0)
        servers.talk(0, "2 yes 3")
        self.check_talk(servers, ("7 put c 3 x a", "1 add 3 4 3 2 2 3 put c 3 x a ; 2 add 3 4 3 2 2 3 put c 3 x a "), ("7 put c 3 x a", ""),
                        # Now both are committed, and each one gives the same answer.
                        ("2 has 3 5 2", "7 done c 3 ok; 7 done c 3 ok"))

    def test_a_snapshot_that_took_too_long(self):
        """It comes from a leader of an earlier term, but nothing in it can change anymore."""
        servers = self.quiet()
        servers.start(0)
        self.check_talk(servers, ("1 vote 7 9 6", "1 yes 7"), ("2 state 6 4 2 1 key x a client c 3 ok ", "2 no 7"))
        self.check_files(servers.state(0), "term 7 2 4 2", "snapshot 4 2 key x a client c 3 ok ")
        self.check_talk(servers, ("2 state 6 3 2 1 key x old ; 2 state 6 5 7 1 key x wrong ", "2 no 7; 2 no 7"), ("1 add 7 4 2 4 1", "1 has 7 4 1"))
        self.check_files(servers.state(0), "term 7 2 4 2", "snapshot 4 2 key x a client c 3 ok ")

    def test_an_old_request_after_a_newer_one(self):
        """A new leader doesn't know yet that entry 1 is committed when a request from before that arrives. It's in the log then, but it must not count."""
        servers = self.quiet()
        servers.start(0)
        self.check_talk(servers, ("1 add 1 0 0 0 1 1 put c 2 x new ", "1 has 1 1 1"))
        servers.wait_for_votes(0)
        servers.talk(0, "1 yes 2")
        self.check_talk(servers, ("7 put c 1 x old", "1 add 2 2 2 0 2 2 put c 1 x old ; 2 add 2 2 2 0 2 2 put c 1 x old "), ("1 has 2 3 2", ""),
                        ("7 get d 1 x", "1 add 2 3 2 3 3; 2 add 2 3 2 3 3"), ("1 has 2 3 3", "7 done d 1 new"))

    # Groups of real servers without trouble

    def test_the_same_request_again(self):
        """It gets the same answer everywhere and changes nothing. Older ones get none."""
        for limit in (1000, 3):
            with self.subTest(limit=limit):
                servers = self.quiet(limit=limit)
                servers.start(0, 1, 2)
                servers.elect(0)
                for requests, answers in (("put c 1 x a; put c 1 x a; put c 1 x b", "done c 1 ok"), ("get e 1 x; put c 1 x c; put c 1 x a", "done c 1 ok; done c 1 ok; done e 1 a"),
                                          ("cas c 2 x a b; cas c 2 x a b", "done c 2 yes"), ("cas c 2 x a b", "done c 2 yes"), ("cas d 1 x a c; put c 3 x a", "done d 1 no; done c 3 ok"),
                                          ("cas d 1 x a c; get e 2 x", "done d 1 no; done e 2 a"), ("put c 1 x z; cas c 2 x a z; put c 2 x z", ""),
                                          # The first copy is still on its way when the next request takes effect.
                                          ("put c 4 y one; put d 2 y two; put c 4 y one", "done c 4 ok; done d 2 ok"), ("put c 4 y one", "done c 4 ok"), ("get e 3 y", "done e 3 two")):
                    self.assertEqual(servers.ask(0, requests), answers, requests)
                known = servers.logs()[0]
                self.assertEqual((known.texts, known.answers), ({b"x": b"a", b"y": b"two"}, {b"c": (4, b"ok"), b"d": (2, b"ok")}))
                self.assertEqual(snapshot_of(servers.state(0)).exists(), limit == 3)
                for restart in (False, True):
                    if restart:
                        servers.stop(0, 1, 2)
                        servers.start(0, 1, 2)
                    servers.elect(1 + restart)
                    self.assertEqual(servers.ask(1 + restart, "put c 4 y one; cas c 4 y two three; put c 3 x z; cas d 1 x a c; get e 4 y; get e 5 x"),
                                     "done c 4 ok; done c 4 ok; done e 4 two; done e 5 a")
                    servers.tick(1 + restart, 3)
                    self.assertEqual([now[1:] for now in servers.logs()], [known[1:]] * 3)

    def test_atomic_pairs_through_snapshots_and_retries(self):
        servers = self.quiet(limit=2)
        servers.start(0, 1)
        servers.elect(0)
        self.assertEqual(servers.ask(0, "get2 r 1 x y"), "done r 1  ")
        self.assertEqual(servers.ask(0, "put2 c 1 y b x a"), "done c 1 ok")
        self.assertEqual(servers.ask(0, "get2 r 2 x y"), "done r 2 a b")
        self.check_files(servers.state(0), "term 1 1 2 1", "snapshot 2 1 key y b key x a client c 1 ok ")
        # One log entry contains both writes. A duplicate must not undo the intervening swap.
        self.assertEqual(servers.ask(0, "put2 c 2 x  y two"), "done c 2 ok")
        self.check_files(servers.state(0), "term 1 1 2 1; 1 put2 c 2 x  y two ", "snapshot 2 1 key y b key x a client c 1 ok ")
        self.assertEqual(servers.logs()[0].texts, {b"y": b"two"})
        self.assertEqual(servers.ask(0, "cas d 1 y two three; put2 c 2 x  y two"), "done c 2 ok; done d 1 yes")
        servers.start(2)
        servers.tick(0, 10)
        self.assertTrue(snapshot_of(servers.state(2)).exists())
        self.assertEqual(servers.logs(), [Known(4, {b"y": b"three"}, {b"c": (2, b"ok"), b"d": (1, b"yes")})] * 3)
        servers.stop(0, 1, 2)
        servers.start(1, 2)
        servers.elect(2)
        self.assertEqual(servers.ask(2, "put2 c 2 x  y two; put2 c 1 y b x a; get2 r 3 y x"), "done c 2 ok; done r 3 three ")
        self.assertEqual(servers.ask(2, "put2 c 3 y  x end\r ; get2 r 4 x y"), "done c 3 ok; done r 4 end\r ")

    def test_a_torn_read_that_each_key_allows(self):
        """Ask for both keys while the write is still waiting for its majority."""
        folder = edited(self.work / "torn", TORN)
        source = "examples/replicated_kv.slop"
        shutil.copy(ROOT / source, folder / source)
        broken = compile_program(folder / source, folder, folder / "real")

        def run(program):
            servers = Quiet(program, self.folder(), limit=2)
            self.addCleanup(servers.clean)
            servers.start(0, 1, 2)
            servers.elect(0)
            self.assertEqual(servers.ask(0, "put2 w 1 x a y b"), "done w 1 ok")
            self.assertEqual(servers.ask(0, "put2 w 2 x c y d; get2 r 1 x y").split("; ")[0], "done w 2 ok")
            self.assertEqual(len(servers.heard), 2)
            return servers.heard[1].removeprefix("done r 1 ").split(" ")

        def check(calls, model):
            run = subprocess.run([self.program("player")], input=commands(calls, "check 10000", service=model),
                                 capture_output=True, text=True, check=True)
            return run.stdout.strip()

        for program, want in ((self.program("real"), ["c", "d"]), (broken, ["a", "d"])):
            answer = run(program)
            self.assertEqual(answer, want)
            # Each independent read can land on either side of the second write.
            for key, first, second, value in zip("xy", "ab", "cd", answer, strict=True):
                calls = [Call(0, 1, key, f"put\t{first}", 0, 1, "ok"), Call(1, 1, key, f"put\t{second}", 2, 4, "ok"),
                         Call(2, 2, key, "get", 3, 5, value)]
                self.assertEqual(check(calls, "register"), "fine")
            calls = [Call(0, 1, "map", "put2\tx\ta\ty\tb", 0, 1, "ok"), Call(1, 1, "map", "put2\tx\tc\ty\td", 2, 4, "ok"),
                     Call(2, 2, "map", "get2\tx\ty", 3, 5, "\t".join(answer))]
            self.assertEqual(check(calls, "map"), "violation 2" if program == broken else "fine")

        # The simulated workload finds the same bug and explains it with a reproducible run.
        sim = compile_program(folder / TEST, folder, folder / "torn")
        failed = subprocess.run([sim, "5", "5"], capture_output=True, text=True, timeout=60)
        self.assertEqual((failed.returncode, failed.stderr), (1, ""), failed.stdout)
        self.assertRegex(failed.stdout, r"^a wrong answer: client \d called get2 [xy] [xy] on map and got ")
        self.assertIn("replay(Setup(5,2,1500,1500)", failed.stdout)
        self.assertIn("but map could only be", failed.stdout)

    def test_empty_texts(self):
        """A key with the text "" is the same as none, and it needs no room in a snapshot."""
        state = self.folder() / "state"
        requests = ("get c 1 x; cas c 2 x  one; cas c 3 x  two; cas c 4 x one ; get c 5 x; cas c 6 x  ; put c 7 x three; put c 8 x ; get c 9 x; "
                    "cas c 10 x three four; put c 11 y five; cas c 12 y six ")
        answers = ["", "yes", "no", "yes", "", "yes", "ok", "ok", "", "no", "ok", "no"]
        lines = "; ".join(["tick"] * 6 + [f"7 {request}" for request in lines_of(requests)])
        self.assertEqual(self.run_well(state, lines, limit=5), "; ".join(f"7 done c {i} {answer}" for i, answer in enumerate(answers, 1)))
        self.check_files(state, "term 1 1 10 1", "snapshot 10 1 key y five client c 12 no ")

    def test_texts_that_end_like_a_line(self):
        """A CR before the end of an input line isn't part of the text, but one before a tab is."""
        servers = self.quiet(limit=4)
        servers.start(0, 1)
        servers.elect(0)
        texts = ["a", "b\r", "\r", "c\r\r", "\0\x01 \r".replace(" ", "")]
        for i, text in enumerate(texts):
            self.assertEqual(servers.ask(0, f"put c {2 * i + 1} k\r {text} ; get c {2 * i + 2} k\r "), f"done c {2 * i + 1} ok; done c {2 * i + 2} {text}")
        self.assertEqual(servers.ask(0, "put c 11 k d\r; get c 12 k; get c 13 k\r; get c 14 k\r "), f"done c 11 ok; done c 12 d; done c 13 d; done c 14 {texts[-1]}")
        # A node that was away gets this in a snapshot, and one that starts again reads it.
        servers.start(2)
        servers.tick(0, 14)
        servers.stop(0, 1)
        servers.start(1)
        servers.elect(2)
        self.assertEqual(servers.ask(2, "get c 15 k\r ; cas c 16 k d e\r ; get c 17 k "), f"done c 15 {texts[-1]}; done c 16 yes; done c 17 e\r")

    def test_requests_that_make_no_sense(self):
        """The answer has the whole request."""
        bad = ["get2 c 1 x", "get2 c 1 x x", "get2 c 1 x ", "get2 c 1 x y z", "put2 c 1 x a x b", "put2 c 1 x a y", "put2 c 1 x a  b",
               "put2 c 1 x a y b z", "get", "get ", "get c", "get c 1", "get c 1 ", "get  1 x", "get c 0 x", "get c -1 x", "get c x x", "get c 1.0 x", f"get c {2**62 - 1} x", f"get c {9**99} x",
               "get c 1 x y", "get c 1 x  ", "put c 1 x", "put c 1  a", "put c 1 x a b", "put c 1 x a  ", "put c 0 x a", "cas c 1 x a", "cas c 1 x a b c", "cas c 1 x a b  ",
               "cas c 1  a b", "cas  1 x a b", "Get c 1 x", "done c 1 ok", "vote 1 0 0", "hello", " ", "key x a "]
        lines, refused = ("; ".join(f"7 {start}{request}" for request in bad) for start in ("", "refused "))
        state = self.folder() / "state"
        self.assertEqual(self.run_well(state, lines, nodes=3), refused)
        self.check_files(state, "term 0 0 0 0")
        # A leader doesn't add them to its log either.
        self.assertEqual(self.run_well(state, "; ".join([*["tick"] * 6, lines, f"7 put c {2**62 - 2} x a "])), f"{refused}; 7 done c {2**62 - 2} ok")
        self.check_files(state, f"term 1 1 0 0; 1 ; 1 put c {2**62 - 2} x a ")

    def test_a_group_of_one(self):
        state = self.folder() / "state"
        # Nobody else has a vote, so this node leads after its first six ticks.
        self.assertEqual(self.run_well(state, "; ".join(["5 put c 1 x early", *["tick"] * 6, "5 get c 1 x; 5 put c 2 x one; 6 get d 1 x"])),
                         "5 elsewhere 0 0; 5 done c 1 ; 5 done c 2 ok; 6 done d 1 one")
        self.check_files(state, "term 1 1 0 0; 1 ; 1 put c 2 x one ")
        # It still has everything after a restart. The end of the input cuts off the last line.
        run = self.run_real(state, b"tick\n" * 11 + tabs("5 put c 2 x two") + b"\n" + tabs("5 get c 3 x") + b"\n" + tabs("5 put c 4 x three"))
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, tabs("5 done c 2 ok") + b"\n" + tabs("5 done c 3 one") + b"\n", b""))
        self.check_files(state, "term 2 1 0 0; 1 ; 1 put c 2 x one ; 2 ")

    def test_lines_that_come_in_pieces(self):
        """The program gets at most 64 KiB at once, so most of these pieces end in the middle of a line."""
        texts = [f"{i}-" + "x" * 1000 for i in range(400)]
        lines = [f"1 {what}" for i, text in enumerate(texts) for what in (f"put c {2 * i + 1} x {text}", f"get c {2 * i + 2} x")]
        answers = [f"1 done c {what}" for i, text in enumerate(texts) for what in (f"{2 * i + 1} ok", f"{2 * i + 2} {text}")]
        self.assertEqual(self.run_well(self.folder() / "state", "; ".join(["tick"] * 6 + lines), limit=7), "; ".join(answers))
        # A line can also come byte by byte.
        server = subprocess.Popen([self.program("real"), self.folder() / "state", "0", "1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        for byte in b"tick\n" * 6 + tabs("1 put c 1 x text") + b"\n":
            server.stdin.write(bytes([byte]))
        self.assertEqual(server.communicate(), (tabs("1 done c 1 ok") + b"\n", None))

    def test_wrong_arguments(self):
        for arguments in ("", "state", "state 0", "state 3 3", "state 0 0", "state 0 3 4 5", "state 0 1 --spare", "state 0 4 --spare", "state 0 3 1 --wrong", "state x 3", "state  3", "state -1 3", "state 0 x", "state 0 100",
                          f"state {9**30} 3", f"state 0 {9**30}", "state 0 3 0", "state 0 3 x", "state 0 3 -1", "state 0 3 ", f"state 0 3 {9**30}"):
            with self.subTest(arguments):
                folder = self.folder()
                run = subprocess.run([self.program("real"), *(arguments.split(" ") if arguments else [])], cwd=folder, input=b"tick\n" * 9, capture_output=True)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, b"", b"usage: replicated_kv FILE NODE NODES [LIMIT] [--spare]\n"))
                self.assertEqual(list(folder.iterdir()), [])

    def test_lines_that_mean_nothing(self):
        junk = (f"; x; tick tock; TICK;  ;  tick; 9; -1 add 5 0 0 0 1; 1 ; 1 add; 1 add -1 0 0 0 1; 1 vote x 0 0; 0 vote 5 0 0; 1 add {2**62 - 1} 0 0 0 1; "
                f"1 add {2**64 - 1} 0 0 0 1; 1 add {9**30} 0 0 0 1; 1 hello 9 0; {2**62 - 1} get c 1 x; {2**64 - 1} get c 1 x; {9**30} get c 1 x")
        state = self.folder() / "state"
        self.assertEqual(self.run_well(state, junk, nodes=3), "")
        self.check_files(state, "term 0 0 0 0")
        # They change nothing for a leader either.
        servers = self.quiet()
        servers.start(0, 1, 2)
        servers.elect(0)
        self.check_talk(servers, (f"{junk}; 1 has 1 2 1; 1 has 1 1 99; 1 has 1 1; 1 yes 1; 2 no 1; 2 lacks 1 99 1", ""))
        self.assertEqual(servers.ask(0, "put c 1 x text"), "done c 1 ok")
        self.assertEqual(servers.ask(0, "get c 2 x"), "done c 2 text")

    def test_messages_with_wrong_numbers(self):
        """The node takes part in elections after them and again after a restart."""
        for line, answer in (("1 add 5 0 7 0 1", ""), (f"1 add 5 0 0 {2**62 - 1} 1", ""), (f"1 add 5 {2**62 - 2} 5 0 1", "1 lacks 5 0 1"),
                             ("1 add 5 0 0 0", ""), ("1 add 5 0 0 0 1 7 put c 1 x a ", ""), ("1 add 5 0 0 0 1 5 put c 1 x a", ""), ("1 add 5 0 0 0 1 5 put", ""), (f"1 add 5 0 0 0 1 {2**64} put c 1 x a ", ""),
                             (f"1 vote 5 0 {2**62 - 1}", ""), ("1 state 5 3 6 1 key x a ", ""), (f"1 state 5 {2**62 - 1} 5 1 key x a ", ""), ("1 state 5 3 5", ""),
                             (f"1 has 5 {2**62 - 2} 1", ""), (f"1 lacks 5 {2**62 - 2} {2**62 - 2}", "")):
            with self.subTest(line):
                state = self.folder() / "state"
                for more, start in ((f"{line}; ", answer), ("", "")):
                    said = self.run_well(state, more + "; ".join(["tick"] * 17), nodes=3)
                    self.assertTrue(said.startswith(start) and re.search(r"2 vote \d 0 0\Z", said), said)

    # The files

    def test_the_log_gets_short(self):
        ticks, puts = ["tick"] * 6, [f"7 put c {i} x text{i}" for i in range(1, 21)]
        # The first entry is the empty one of the leader. There is a snapshot after every fifth.
        for count in (0, 3, 4, 8, 9, 12, 20):
            with self.subTest(count):
                state = self.folder() / "state"
                self.run_well(state, "; ".join(ticks + puts[:count]), limit=5)
                last = (count + 1) // 5 * 5
                left = [f"1 put c {i} x text{i} " for i in range(max(1, last), count + 1)]
                self.check_files(state, "; ".join([f"term 1 1 {last} {int(last > 0)}", *["1 "] * (last == 0), *left]),
                                 f"snapshot {last} 1 key x text{last - 1} client c {last - 1} ok " if last else None)
        # A node that starts with more entries than another limit allows takes one as soon as they are committed.
        self.run_well(state, "; ".join(["tick"] * 11), limit=1)
        self.check_files(state, "term 2 1 22 2", "snapshot 22 2 key x text20 client c 20 ok ")

    def test_a_server_that_was_away_gets_a_snapshot(self):
        servers = self.quiet(limit=5)
        servers.start(0, 1)
        servers.elect(0)
        servers.ask(0, "; ".join(f"put c {i} x text{i}" for i in range(1, 13)))
        servers.tick(0, 3)
        # The leader doesn't send it to a server that never answers.
        self.assertEqual(servers.sent[0, 2, "state"], 0)
        servers.start(2)
        servers.tick(0, 14)
        # It gets the other entries after that one by one.
        self.assertEqual(servers.sent[0, 2, "state"], 1)
        known = servers.logs()
        self.assertEqual(known, [Known(13, {b"x": b"text12"}, {b"c": (12, b"ok")})] * 3)
        servers.ask(0, "; ".join(f"put c {i} x text{i}" for i in range(13, 40)))
        servers.tick(0, 3)
        self.assertEqual((servers.sent[0, 2, "state"], servers.logs()), (1, [Known(40, {b"x": b"text39"}, {b"c": (39, b"ok")})] * 3))
        self.assertEqual({files_of(servers.state(i))[1] for i in range(3)}, {tabs("snapshot 40 1 key x text39 client c 39 ok ") + b"\n"})

    def test_a_snapshot_is_not_sent_all_the_time(self):
        """It can be large, so node 2 only gets it again if it still lacks entries after a later message."""
        servers = self.quiet(limit=2)
        servers.start(0)
        servers.lead(0)
        state = "key x a client c 1 ok "
        self.check_talk(servers, ("1 has 1 1 1", ""), ("7 put c 1 x a", "1 add 1 1 1 1 2 1 put c 1 x a ; 2 add 1 1 1 1 2 1 put c 1 x a "), ("1 has 1 2 2", "7 done c 1 ok"))
        self.check_files(servers.state(0), "term 1 1 2 1", f"snapshot 2 1 {state}")

        def reads(first, count, extra=0):
            """The round is the number of the request, plus one each time that the leader has gone back."""
            for number in range(first, first + count):
                round = number + extra
                self.check_talk(servers, (f"tick; 7 get c {number} x", f"1 add 1 2 1 2 {round}; 2 add 1 2 1 2 {round}"), (f"1 has 1 2 {round}", f"7 done c {number} a"))

        reads(3, 40)
        self.check_talk(servers, ("2 lacks 1 0 42", f"2 state 1 2 1 43 {state}"))
        reads(43, 40, 1)
        # These are answers to messages that came before the snapshot.
        self.check_talk(servers, ("2 lacks 1 0 41; 2 lacks 1 0 42", ""))
        reads(83, 2, 1)
        self.check_talk(servers, ("2 lacks 1 0 84", f"2 state 1 2 1 86 {state}"), ("2 lacks 1 0 85", ""), ("2 has 1 2 86", ""))
        reads(85, 2, 2)

    def test_a_follower_gets_a_snapshot(self):
        servers = self.quiet()
        servers.start(0)
        state = "state 3 4 2 1 key x a client c 3 ok "
        log, snapshot = "term 3 0 4 2", "snapshot 4 2 key x a client c 3 ok "
        self.check_talk(servers, (f"1 {state}", "1 has 3 4 1"))
        self.check_files(servers.state(0), log, snapshot)
        # An older one changes nothing, and neither does the same one again or an entry that is in it.
        self.check_talk(servers, ("1 state 3 2 1 2 key x old ", "1 has 3 2 2"), ("1 state 3 4 2 3 key x a client c 3 ok ", "1 has 3 4 3"),
                        ("1 add 3 1 1 4 4 1 put c 1 x old ", "1 has 3 4 4"))
        self.check_files(servers.state(0), log, snapshot)
        # After that, single entries follow.
        self.check_talk(servers, ("1 add 3 4 2 4 5 3 put c 4 x b ", "1 has 3 5 5"), ("1 add 3 5 3 5 6", "1 has 3 5 6"))
        self.check_files(servers.state(0), f"{log}; 3 put c 4 x b ", snapshot)
        # This node has applied entry 5 already, so it doesn't need a snapshot with it either.
        self.check_talk(servers, ("1 state 3 4 2 7 key x a client c 3 ok ", "1 has 3 4 7"), ("1 state 3 5 3 8 key x b client c 4 ok ", "1 has 3 5 8"))
        self.check_files(servers.state(0), f"{log}; 3 put c 4 x b ", snapshot)
        servers.stop(0)
        self.assertEqual(servers.logs()[0], Known(5, {b"x": b"b"}, {b"c": (4, b"ok")}))

    def test_a_follower_applies_only_what_it_shares_with_the_leader(self):
        """The leader has committed two entries, but the second one of this node can still be a different one."""
        servers = self.quiet(limit=2)
        servers.start(0)
        log = "1 put c 1 x a ; 1 put d 1 x wrong "
        self.check_talk(servers, ("1 add 2 0 0 0 1 1 put c 1 x a ; 1 add 2 1 1 0 2 1 put d 1 x wrong ", "1 has 2 1 1; 1 has 2 2 2"), ("2 add 3 0 0 2 1 1 put c 1 x a ", "2 has 3 1 1"))
        # It would have a snapshot after two entries.
        self.check_files(servers.state(0), f"term 3 0 0 0; {log}")
        self.check_talk(servers, ("2 add 3 1 1 2 2 3 put d 1 x right ", "2 has 3 2 2"))
        self.check_files(servers.state(0), "term 3 0 2 3", "snapshot 2 3 key x right client c 1 ok client d 1 ok ")

    def test_a_snapshot_in_the_middle_of_the_log(self):
        """Entries after it stay if the last one in it has the same term here."""
        entries = "1 add 2 0 0 0 1 1 put c 1 x a ; 1 add 2 1 1 0 2 1 put c 2 x b ; 1 add 2 2 1 0 3 2 put c 3 x c "
        for last, term, log in ((2, 1, "term 2 0 2 1; 2 put c 3 x c "), (2, 2, "term 2 0 2 2"), (3, 2, "term 2 0 3 2"), (3, 1, "term 2 0 3 1"), (7, 2, "term 2 0 7 2")):
            with self.subTest(last=last, term=term):
                servers = self.quiet()
                servers.start(0)
                self.check_talk(servers, (entries, "1 has 2 1 1; 1 has 2 2 2; 1 has 2 3 3"), (f"1 state 2 {last} {term} 4 key y d ", f"1 has 2 {last} 4"))
                self.check_files(servers.state(0), log, f"snapshot {last} {term} key y d ")

    def test_a_snapshot_that_makes_no_sense(self):
        """The program stops and leaves its files as they were."""
        for snapshot in ("what x a ", "key x a what ", "client c x ok ", f"client c {2**62 - 1} ok "):
            with self.subTest(snapshot):
                state = self.folder() / "state"
                self.write_files(state, "term 3 1 0 0; 2 put c 1 x a ")
                run = self.run_real(state, b"tick\n" + tabs(f"1 state 3 5 3 1 {snapshot}") + b"\ntick\n", nodes=3)
                self.check_failure(run, state, b"this is not the state of a node")
                self.check_files(state, "term 3 1 0 0; 2 put c 1 x a ")

    def test_a_snapshot_that_is_newer_than_the_log(self):
        """The program stopped between the two saves. When it starts, it brings the log up to date."""
        log = "term 3 1 0 0; 1 ; 1 put c 1 x a ; 2 put c 2 x b ; 2 put c 3 x c "
        for old, last, new in ((log, "3 2", "term 3 1 3 2; 2 put c 3 x c "), (log, "4 2", "term 3 1 4 2"),
                               (log, "2 1", "term 3 1 2 1; 2 put c 2 x b ; 2 put c 3 x c "),
                               # The other entries belong to another leader.
                               (log, "3 3", "term 3 1 3 3"), (log, "2 2", "term 3 1 2 2"), (log, "9 3", "term 3 1 9 3"),
                               # The log doesn't begin with entry 1 either.
                               ("term 3 1 2 1; 2 put c 2 x b ; 2 put c 3 x c ", "3 2", "term 3 1 3 2; 2 put c 3 x c "),
                               ("term 3 1 2 1; 2 put c 2 x b ", "8 3", "term 3 1 8 3"),
                               # The node also heard about a new term, in which it hasn't voted.
                               (log, "5 6", "term 6 0 5 6"), ("term 0 0 0 0", "5 6", "term 6 0 5 6")):
            with self.subTest(old=old, last=last):
                state, snapshot = self.folder() / "state", f"snapshot {last} key y d client c 1 ok "
                self.write_files(state, old, snapshot)
                self.assertEqual(self.run_well(state, nodes=3), "")
                self.check_files(state, new, snapshot)
        # The entries that stay aren't committed, but this node still has them for others.
        servers = self.quiet()
        self.write_files(servers.state(0), log, "snapshot 3 2 key x b client c 2 ok ")
        servers.start(0)
        self.assertEqual(servers.wait_for_votes(0), "1 vote 4 4 2; 2 vote 4 4 2")
        self.check_talk(servers, ("1 yes 4", "1 add 4 4 2 3 1 4 ; 2 add 4 4 2 3 1 4 "), ("1 lacks 4 3 1", "1 add 4 3 2 3 2 2 put c 3 x c "))

    def test_a_crash_between_the_two_files(self):
        """Stop a node before each step of its saves. Then it gets the same lines once more and ends up with the same files."""
        lines = ("1 add 2 0 0 0 1 1 put c 1 x a ; 1 add 2 1 1 0 2 2 put2 c 2 x b y together ; 1 add 2 2 2 2 3 2 put c 3 x c ; 2 add 3 0 0 0 1; "
                 "2 state 3 3 3 2 key x d client c 2 ok ; 2 add 3 3 3 4 3 3 put c 4 x e ; 2 add 3 4 3 5 4 3 put c 5 x f ; 2 state 4 8 4 1 key x g client c 8 ok ")
        want, newer = self.folder() / "state", Counter()
        recovered_pairs = 0
        self.run_well(want, lines, nodes=3, limit=2)
        for stop in itertools.count(1):
            state = self.folder() / "state"
            run = self.run_real(state, b"".join(tabs(line) + b"\n" for line in lines_of(lines)), nodes=3, limit=2, program="mortal", STOP=str(stop))
            if run.returncode == 0:
                break
            self.assertEqual((run.returncode, run.stderr), (-signal.SIGKILL, b""))
            log, snapshot = [int(text.split(b"\t")[at]) if text else 0 for text, at in zip(files_of(state), (3, 1))]
            newer[snapshot > log] += 1
            self.run_well(state, nodes=3, limit=2)
            if snapshot == 2:
                # Check before replaying anything. A later snapshot replaces both values.
                self.assertEqual(snapshot_of(state).read_bytes(), tabs("snapshot 2 2 key x b key y together client c 2 ok \n"))
                recovered_pairs += 1
            self.assertEqual(self.run_well(state, lines, nodes=3, limit=2).split("; ")[-1], "2 has 4 8 1")
            self.assertEqual(files_of(state), files_of(want), f"after a stop before step {stop}")
        self.assertGreater(recovered_pairs, 0)
        self.assertGreater(min(newer[True], newer[False]), 15, newer)

    def check_failure(self, run, state, problem, code=0):
        """Nobody has heard anything from this server."""
        if code:
            problem += b": " + os.strerror(code).encode()
        self.assertEqual((run.returncode, run.stdout, run.stderr), (1, b"", os.fsencode(state) + b": %s\n" % problem))

    def refuses(self, state, log, snapshot):
        """Does the program stop and leave both files as they are?"""
        for path, text in ((state, log), (snapshot_of(state), snapshot)):
            path.unlink(missing_ok=True)
            if text is not None:
                path.write_bytes(text)
        run = self.run_real(state, b"tick\n" * 20, nodes=3)
        self.assertIn(run.returncode, (0, 1), run.stderr)
        if run.returncode:
            self.check_failure(run, state, b"this is not the state of a node")
            self.assertEqual(files_of(state), [log, snapshot])
        return run.returncode == 1

    LOG, SNAPSHOT = "term 12 1 3 2; 2 put c 3 x c ; 12 ; 12 put d 1 x d\r ", "snapshot 3 2 key x b key y c\r client c 2 ok "

    def test_files_that_do_not_belong_together(self):
        log, snapshot = ("".join(line + "\n" for line in lines_of(text)) for text in (self.LOG, self.SNAPSHOT))
        self.assertFalse(self.refuses(self.folder() / "state", tabs(log), tabs(snapshot)))
        for one, other in ((log, None), (log, ""), ("", snapshot), ("", None), ("", ""), (None, ""), ("term 1 0 0 0\n", ""),
                           # A node saves its log before the first snapshot, so someone has lost the log.
                           (None, snapshot),
                           # The log goes on after a later entry than the last one in the snapshot, or after another one.
                           (log, "snapshot 2 2 key x b \n"), (log, "snapshot 3 1 key x b \n"), ("term 3 0 3 2\n", None)):
            with self.subTest(log=one, snapshot=other):
                self.assertTrue(self.refuses(self.folder() / "state", *(tabs(text) if text is not None else None for text in (one, other))))

    def test_damaged_files(self):
        log, snapshot = ("".join(line + "\n" for line in lines_of(text)) for text in (self.LOG, self.SNAPSHOT))
        state = self.folder() / "state"
        for text in ("hello\n", "term\n", "term 12 1\n", "term 12 1 3\n", "term x 0 3 2\n", "term 12 4 3 2\n", "term 12 0 x 2\n", "term 12 0 3 13\n", "term 12 0 3 x\n",
                     f"term {2**62 - 1} 0 3 2\n", f"term 12 0 {2**62 - 1} 2\n", "\0" * 9, "snapshot 3 2 \n",
                     *(f"term 12 0 3 2\n{entries}" for entries in ("x\n", "\n", "    \n", "13 \n", "2 put c 1 x a\n", "2 put c 1 x a", "2 \n\n2 \n", "2 put c 1 x a \n2 pu",
                                                                # The terms of the entries never fall.
                                                                "1 put c 1 x a \n", "3 \n2 put c 1 x a \n",
                                                                # Only puts, swaps and empty entries belong in the log.
                                                                "2 get d 1 x \n", "2 get2 d 1 x y \n", "2 junk \n"))):
            with self.subTest(log=text):
                self.assertTrue(self.refuses(state, tabs(text), tabs(snapshot)))
        for text in ("hello\n", "snapshot\n", "snapshot 3\n", "snapshot x 2 \n", "snapshot 3 x \n", f"snapshot {2**62 - 1} 2 \n", "\0" * 9, "term 3 0 3 2\n",
                     f"{snapshot}\n", snapshot + snapshot, "snapshot 3 2 what x b \n", "snapshot 3 2 key x b  \n", "snapshot 3 2 client c x ok \n", "snapshot 3 2 client c\n",
                     "snapshot 3 2 key x b\n", "snapshot 3 2 key x\n", "snapshot 3 2 key x b client c 2 ok\n"):
            with self.subTest(snapshot=text):
                self.assertTrue(self.refuses(state, tabs(log), tabs(text)))

    def test_damaged_snapshot_cannot_trim_the_log(self):
        state = self.folder() / "state"
        log = tabs("term 3 1 0 0\n1 put c 1 x a \n")
        for fields in ("what x a ", "key x ", "key  a ", "client c 1 ", "client c 0 ok ", "client c 1 maybe "):
            with self.subTest(fields):
                self.assertTrue(self.refuses(state, log, tabs(f"snapshot 1 1 {fields}\n")))

    def test_files_that_were_cut(self):
        """Both files end with a line break, and each entry ends with a tab."""
        log, snapshot = (b"".join(tabs(line) + b"\n" for line in lines_of(text)) for text in (self.LOG, self.SNAPSHOT))
        state, taken = self.folder() / "state", []
        for end in range(len(log)):
            if not log[:end].endswith(b"\n") and not self.refuses(state, log[:end], snapshot):
                taken.append(log[:end])
        taken += [snapshot[:end] for end in range(len(snapshot)) if not self.refuses(state, log, snapshot[:end])]
        # The end of a line in the middle of the log is missing.
        first, line, rest = log.split(b"\n", 2)
        for end in range(len(line)):
            if not line[:end].endswith(b"\t") and not self.refuses(state, b"\n".join((first, line[:end], rest)), snapshot):
                taken.append(line[:end])
        self.assertEqual(taken, [])

    def test_stdin_error(self):
        test_replicated_log.check_stdin_error(self)

    def test_files_that_do_not_work(self):
        folder = self.folder()
        self.check_failure(self.run_real(folder, b"tick\n" * 9), folder, b"cannot read the state of this node", errno.EISDIR)
        state = folder / "state"
        snapshot_of(state).mkdir()
        self.check_failure(self.run_real(state, b"tick\n" * 9), state, b"cannot read the state of this node", errno.EISDIR)
        # The first tick that has something to save is the last one.
        state = folder / "missing/state"
        self.check_failure(self.run_real(state, b"tick\n" * 30, nodes=3), state, b"cannot save the state of this node", errno.ENOENT)
        # A node also saves when it starts, because a power failure could still undo what it has read.
        for fail, code in ((1, errno.ENOSPC), (6, errno.EIO), (7, errno.ENOSPC), (12, errno.EIO)):
            state = self.folder() / "state"
            self.write_files(state, self.LOG, self.SNAPSHOT)
            run = self.run_real(state, b"tick\n" * 30, nodes=3, program="mortal", FAIL=str(fail), CODE=str(code))
            self.check_failure(run, state, b"cannot save the state of this node", code)
            self.check_files(state, self.LOG, self.SNAPSHOT)

    def check_life(self, state, run, first, number=None):
        """Every put with an answer is still there after this life of a node, and so is what it replaced. Return the number of the last one."""
        answers = [line.split(b"\t") for line in run.split(b"\n")[:-1]]
        self.assertEqual([(who, what, int(n), answer) for who, what, _, n, answer in answers], [(b"1", b"done", first + i, b"ok") for i in range(len(answers))])
        known = read_files(state)
        last = known.answers.get(b"c", (0, b""))[0]
        self.assertGreaterEqual(last, first + len(answers) - 1)
        self.assertEqual(known.texts, {b"k%d" % key: b"t%d" % max(n for n in range(max(1, last - 2), last + 1) if n % 3 == key)
                                       for key in range(3) if any(n % 3 == key for n in range(max(1, last - 2), last + 1))})
        return last

    @staticmethod
    def puts(first, count):
        return b"".join(b"1\tput\tc\t%d\tk%d\tt%d\n" % (n, n % 3, n) for n in range(first, first + count))

    def test_a_stop_at_each_step_loses_no_answered_put(self):
        """Stop before each step of each save, with a snapshot after every third entry."""
        lines = b"tick\n" * 6 + self.puts(1, 8)

        def life(stop):
            state = self.states / f"stop {stop}"
            run = self.run_real(state, lines, limit=3, program="mortal", STOP=str(stop))
            self.assertEqual((run.returncode, run.stderr), (0, b"") if stop > 78 else (-signal.SIGKILL, b""), stop)
            last = self.check_life(state, run.stdout, 1)
            # The next program goes on from there.
            again = self.run_real(state, b"tick\n" * 40 + self.puts(last + 1, 5), limit=3)
            self.assertEqual((again.returncode, again.stderr), (0, b""))
            self.assertEqual(self.check_life(state, again.stdout, last + 1), last + 5)
            return run.returncode

        ends = list(self.pool.map(life, range(1, 84)))
        self.assertEqual(ends.count(0), 5)

    def test_kills_at_random_moments_lose_no_answered_put(self):
        def lives(seed):
            dice, last, state = random.Random(seed), 0, self.states / f"killed {seed}"
            for _ in range(12):
                with subprocess.Popen([self.program("real"), state, "0", "1", "3"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, bufsize=0) as server:
                    writer = threading.Thread(target=Quiet.write, args=(server.stdin, b"tick\n" * 40 + self.puts(last + 1, 1000)))
                    writer.start()
                    out = server.stdout.readline()
                    time.sleep(dice.uniform(0, 0.02))
                    server.kill()
                    out += server.stdout.read()
                    self.assertEqual((server.stderr.read(), server.wait()), (b"", -signal.SIGKILL))
                    writer.join()
                # The kill can cut off the last line.
                now = self.check_life(state, out[:out.rfind(b"\n") + 1], last + 1)
                self.assertGreater(now, last)
                last = now

        first = random.SystemRandom().randrange(10**9)
        list(self.pool.map(lives, range(first, first + 4)))

    # The simulation finds bugs that people really make.

    def test_one_run_of_the_simulation(self):
        for arguments in (["0"], ["x"], [""], ["0", "5"], ["6", "5"], ["x", "5"], ["3", "x"], ["3", "-1"], ["3", "5", "7"], ["3", ""]):
            with self.subTest(arguments):
                run = subprocess.run([self.program("test"), *arguments], capture_output=True, text=True)
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (2, "", "usage: replicated_kv_test [RUNS]\n       replicated_kv_test SERVERS SEED, with 1 to 5 servers\n"))
        for runs in ("1", "50"):
            run = subprocess.run([self.program("test"), runs], capture_output=True, text=True)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "every answer made sense\n", ""))
        run = subprocess.run([self.program("test"), "3", "5"], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        self.assertRegex(run.stdout, r"\Anothing went wrong\n\nlet mut faults=Vec\[Fault\]\(\)\nfaults\.push\(Fault\(")
        self.assertIn("),5,faults,play)\n\n", run.stdout)
        self.assertRegex(run.stdout, r"\n +\d+  node \d leads term \d+\n")
        self.assertRegex(run.stdout, r"\n +\d+  node \d has a snapshot up to entry \d+\n")

    def test_run_count(self):
        """Count the seeds each hunt actually gets, including a partial batch of 20."""
        folder = edited(self.work / "counts", [(TEST, "  let found=hunt(setup,1,seeds,check)", "  print_num(seeds)\n  let found=hunt(setup,1,0,check)")])
        program = compile_program(folder / TEST, folder, folder / "test")
        last = [0] * 6
        for runs in [*range(1, 42), 50, 999, 1000]:
            counts = list(map(int, subprocess.check_output([program, str(runs)]).splitlines()[:-1]))
            self.assertEqual(sum(counts), runs, counts)
            self.assertTrue(all(a <= b for a, b in zip(last, counts, strict=True)), counts)
            last = counts
        self.assertEqual(last, [100, 600, 100, 50, 50, 100])

    def hunt(self, name, edits):
        """Build the test with a planted bug and run it."""
        folder = edited(self.work / re.sub(r"\W", "_", name), edits)
        run = subprocess.run([compile_program(folder / TEST, folder, folder / "test")], capture_output=True, text=True)
        return run.stdout, run.stderr, run.returncode

    def check_report(self, run, kind, most):
        """The report is short, and its diagram shows why an answer is wrong. Return the kinds of the faults."""
        report, errors, status = run
        self.assertEqual((status, errors), (1, ""), report)
        wrong, seed, empty, start, *lines = report.split("\n")
        self.assertEqual((wrong.split(":")[0], empty, start), (kind, "", "let mut faults=Vec[Fault]()"), report)
        self.assertRegex(seed, r"\Afirst seen with seed \d+\Z")
        faults = lines[:lines.index("")]
        self.assertRegex(faults.pop(), r"\Alet found=replay\(Setup\(\d,2,(1500,1500|0,3000)\),\d+,faults,play\)\Z")
        for fault in faults:
            self.assertRegex(fault, r"\Afaults\.push\(Fault\([A-Z]\w+(,\d+){5}\)\) // at \d+ ms, (node|messages from node) \d ")
        self.assertLessEqual(len(faults), most, faults)
        # The trace ends with the failure.
        self.assertEqual((lines[-2][7:], lines[-1]), (wrong, ""), report)
        history = [line[7:] for line in lines if re.match(r" *\d+  client \d  ", line)]
        if kind == "a wrong answer":
            # The answer that is wrong comes last, and the calls before it show why.
            _, client, call, key, answer = re.fullmatch(r"(.*)client (\d) called (.*) on (\w+) and got (.*)", wrong).groups()
            self.assertRegex(history[-1], rf"\Aclient {client}  {re.escape(call)} +\|-+\|  {re.escape(answer)}\Z")
            self.assertRegex(report, rf"\n +\d+  client {client} called {re.escape(call)} on {key} and got {re.escape(answer)}, but {key} could only be ")
            self.assertLessEqual(len(history), 5, history)
        return [re.search(r"Fault\((\w+)", fault)[1] for fault in faults]

    def check_stale_replay(self, report):
        """Run the exact code printed by the shrinker against both versions."""
        self.assertIn("first seen with seed 45\n", report)
        replay = report.split("\n\n")[1]
        self.assertEqual(replay.count("faults.push("), 1)
        self.assertIn("Fault(Alone,125,0,0,159,0)", replay)
        for name, edits in (("fixed", []), ("stale", BUGS["answers a read right away"][2])):
            folder = edited(self.work / f"replay-{name}", edits)
            source = folder / TEST
            text = source.read_text().split("fn main()->usize = {")[0]
            text = text.replace("Check,Event,", "Check,Event,Fault,What,")
            source.write_text(text + "fn main()->Unit = {\n" + replay + "\n  print_line(found.wrong)\n}\n")
            binary = compile_program(source, folder, folder / "test")
            result = subprocess.check_output([binary], text=True)
            self.assertEqual(result, (report.splitlines()[0] if edits else "") + "\n")

    def test_the_simulation_finds_planted_bugs(self):
        with ThreadPoolExecutor(2) as pool:
            runs = pool.map(lambda item: self.hunt(item[0], item[1][2]), BUGS.items())
            for (name, (kind, most, _)), run in zip(BUGS.items(), runs):
                with self.subTest(name):
                    self.check_report(run, kind, most)
                    if name == "answers a read right away":
                        self.check_stale_replay(run[0])

    def test_a_lease_needs_clocks_that_agree(self):
        """A leader with a lease can give an old answer. Then leave out just the faults that make the length of a tick differ.
        Crashes and lost messages can't break the lease, neither with the same seeds nor with others."""
        steady = [*LEASE, *seeds(2701, 1500),
                  (TEST, "let found=hunt(", "let found=hunt_with("), (TEST, "seeds,check)\n  if", "seeds,steady,check)\n  if"),
                  (TEST, "fn fine(setup:Setup,", "fn steady(f:Fault)->Bool !{} = f.what!=Drift && f.what!=Pause\n\nfn fine(setup:Setup,"),
                  (TEST, "use std.sim_net.{Check,Event,", "use std.sim_net.{Check,Event,Fault,What,"), (TEST, "disk,hunt,", "disk,hunt_with,")]
        with ThreadPoolExecutor(2) as pool:
            broken, fine = pool.map(self.hunt, ("lease", "lease with steady clocks"), ([*LEASE, *seeds(2701, 300)], steady))
        # The shortest list still has a wrong clock or a pause.
        kinds = self.check_report(broken, "a wrong answer", 3)
        self.assertTrue({"Drift", "Pause"} & set(kinds), kinds)
        self.assertEqual(fine, ("every answer made sense\n", "", 0))


if __name__ == "__main__":
    unittest.main()
