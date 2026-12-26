"""std.sim_net on its own: what each fault does, what a check can't do, and hunting for failures."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).absolute()

# Read the numbers of a network and its faults from arguments, such as "2 0 300 100" and "Crash 30 0 0 50 1".
GIVEN = """use std.lines.{next_line}
use std.sim_net.{Fault,Setup,What}

pub fn word(mut rest:Bytes)->Bytes !{state} = {
  let end=find_byte(rest,0,32)
  let word=rest[0..end]
  rest=if end<rest.len then rest[end+1..rest.len] else ""
  word
}

pub fn number(mut rest:Bytes)->usize !{state} = parse_num(word(mut rest))

fn what(name:Bytes)->What = {
WHAT  assert(false,"no such fault")
  Crash
}

pub fn given_setup(text:Bytes)->Setup = {
  let mut rest=text
  let servers=number(mut rest)
  let clients=number(mut rest)
  let trouble=number(mut rest)
  Setup(servers,clients,trouble,number(mut rest))
}

pub fn given_faults(text:Bytes)->Vec[Fault] = {
  let mut faults=Vec[Fault]()
  let mut rest=text
  while rest.len>0 decreases rest.len {
    let mut line=next_line(mut rest)
    let kind=what(word(mut line))
    let at=number(mut line)
    let node=number(mut line)
    let to=number(mut line)
    let span=number(mut line)
    let more=number(mut line)
    faults.push(Fault(kind,u16(at),u8(node),u8(to),u16(span),u16(more)))
  }
  move(faults)
}
""".replace("WHAT", "".join(f'  if name=="{name}" {{ return {name} }}\n' for name in (
    "Crash PowerCut DiskError DiskFull Pause Drift Forward Back Alone Cut Late Twice".split())))

# Run a network and print what each program sees, an empty line and the trace. The first three arguments
# are the seed, the setup and the faults. Each of the others has a time, a node and what the program of
# that node does at its first tick or start from then on.
PLAY = """use given.{given_faults,given_setup,number,word}
use std.fs.{ReplaceError}
use std.io.{FileError}
use std.sim.{crash_after,files,move_sim,overwrite_sim,peek}
use std.sim_net.{Event,Mail,Net,Node,disk,load_net,network,next_event,now_net,running,save_net,send_net}
use std.sim_net.{stop_net,time_net,trace_net,watch}

fn say(net:Net,node:usize,text:Bytes)->Unit =
  print_line(join_bytes(number_text(time_net(net)),join_bytes(" node ",join_bytes(number_text(node),join_bytes(" ",text)))))

fn act(net:Net,i:usize,line:Bytes)->Unit = {
  let node=Node(net,i)
  let mut rest=line
  let verb=word(mut rest)
  if verb=="send" {
    let to=number(mut rest)
    send_net(node,to,rest)
  } else if verb=="save" {
    let reply=match save_net(node,"log",rest) {
      Ok => "saved",
      Err(problem) => match problem {
        NotReplaced(e) => join_bytes("kept ",number_text(e.code)),
        DurabilityUnknown(e) => join_bytes("unsure ",number_text(e.code))
      }
    }
    if running(net,i) { say(net,i,reply) }
  } else if verb=="replace" {
    // A program that syncs nothing
    let written=overwrite_sim(disk(net,i),"new",rest)
    let code=move_sim(disk(net,i),"new","log")
  } else if verb=="load" {
    match load_net(node,"log") {
      Ok(text) => say(net,i,join_bytes("loads ",text)),
      Err(e) => say(net,i,join_bytes("can't load ",number_text(e.code)))
    }
  } else if verb=="loads" {
    for j in 0..number(mut rest) { let reply=load_net(node,"log") }
  } else if verb=="crash" { crash_after(disk(net,i),number(mut rest)) } else {
    assert(verb=="stop","no such action")
    stop_net(net,i)
  }
}

fn main()->Unit = {
  let setup=given_setup(arg(1))
  let faults=given_faults(arg(2))
  let net=network(setup,u64(parse_num(arg(0))),faults)
  watch(net)
  let done=words(argc())
  for step in 0..usize_max() {
    let event=next_event(net)
    if event==Over { break }
    let i=match event {
      Start(node) => {
        say(net,node,"starts")
        let names=files(disk(net,node))
        for j in 0..names.len { say(net,node,join_bytes("has ",join_bytes(names[j],join_bytes("=",peek(disk(net,node),names[j]))))) }
        node
      },
      Tick(node) => {
        say(net,node,join_bytes("ticks at ",number_text(now_net(Node(net,node)))))
        node
      },
      Message(mail) => {
        say(net,mail.to,join_bytes("gets ",join_bytes(mail.data,join_bytes(" from ",number_text(mail.from)))))
        setup.servers
      },
      Over => setup.servers
    }
    for j in 3..argc() {
      let mut line=arg(j)
      let time=number(mut line)
      let node=number(mut line)
      if node==i && time<=time_net(net) && word_get(done,j)==0 {
        word_set(done,j,1)
        act(net,i,line)
      }
    }
  }
  print_line("")
  print_bytes(trace_net(net))
}
"""

CHECKS = """use std.fs.{ReplaceError}
use std.sim_net.{Check,Event,Mail,Net,Node,next_event,nodes,now_net,remark,running,save_net,send_net,time_net}

// Each node greets the next one at every tick. Fail if node 0 starts again and the clock of node 1
// is ahead by more than any drift can do in this time.
fn greet(net:Net,one:Bool)->Bytes !{alloc,state} = {
  let starts=words(nodes(net))
  let right=words(nodes(net))
  let mut jumped=false
  for step in 0..usize_max() {
    let event=next_event(net)
    if event==Over { break }
    match event {
      Start(i) => {
        word_set(starts,i,word_get(starts,i)+1)
        if word_get(starts,i)==1 { word_set(right,i,now_net(Node(net,i))-time_net(net)) }
      },
      Tick(i) => {
        send_net(Node(net,i),(i+1)%nodes(net),"hello")
        if i==1 && now_net(Node(net,1))>=word_get(right,1)+time_net(net)+5000 { jumped=true }
      },
      Message(mail) => (),
      Over => ()
    }
    if jumped && word_get(starts,0)>1 { return join_bytes("both: at ",number_text(time_net(net))) }
  }
  if one && word_get(starts,0)>1 then "one: just a crash" else ""
}
fn both(net:Net)->Bytes !{alloc,state} = greet(net,false)
fn one_or_both(net:Net)->Bytes !{alloc,state} = greet(net,true)

// Return a text if node 0 starts again, but stop if the clock of node 1 goes back.
fn two_ways(net:Net)->Bytes !{alloc,state} = {
  let last=words(1)
  let mut starts=0
  for step in 0..usize_max() {
    let event=next_event(net)
    if event==Over { break }
    match event {
      Start(i) => { if i==0 { starts=starts+1 } },
      Tick(i) => {
        send_net(Node(net,i),0,"hello")
        if i==1 {
          let now=now_net(Node(net,1))
          assert(now>=word_get(last,0),"time went back")
          word_set(last,0,now)
        }
      },
      Message(mail) => (),
      Over => ()
    }
    if starts>1 { return "a second start" }
  }
  ""
}

// Texts that are odd to print
fn colon(net:Net)->Bytes !{alloc,state} = if two_ways(net)=="" then "" else join_bytes(": at ",number_text(time_net(net)))
fn dirty(net:Net)->Bytes !{alloc,state} = {
  let b=buffer()
  for code in 0..32 { buf_push(b,u8(code)) }
  buf_push(b,127)
  buf_append(b,"seed 5\\nü\\nlet mut faults=Vec[Fault]()\\n: 1")
  remark(net,buf_bytes(b))
  buf_bytes(b)
}

// Node 0 counts its ticks and tells node 1. Stop when an event has this name.
fn count(net:Net,last:Bytes)->Bytes !{alloc,state} = {
  let mut ticks=0
  let mut starts=0
  for step in 0..usize_max() {
    let event=next_event(net)
    if event==Over { break }
    let what=match event {
      Start(i) => join_bytes("start ",number_text(starts)),
      Tick(i) => join_bytes("tick ",number_text(ticks)),
      Message(mail) => mail.data,
      Over => ""
    }
    assert(what!=last,"this event breaks it")
    match event {
      Start(i) => { starts=starts+1 },
      Tick(i) => {
        if i==0 {
          ticks=ticks+1
          send_net(Node(net,0),1,join_bytes("number ",number_text(ticks)))
        }
      },
      Message(mail) => (),
      Over => ()
    }
  }
  assert(last!="end","the end breaks it")
  assert(last!="sum" || ticks!=1 && ticks<9,"the sum is wrong")
  ""
}
fn message(net:Net)->Bytes !{alloc,state} = count(net,"number 3")
fn tick(net:Net)->Bytes !{alloc,state} = count(net,"tick 3")
fn start(net:Net)->Bytes !{alloc,state} = count(net,"start 2")
fn the_end(net:Net)->Bytes !{alloc,state} = count(net,"end")
fn the_sum(net:Net)->Bytes !{alloc,state} = count(net,"sum")
fn fine(net:Net)->Bytes !{alloc,state} = count(net,"")

// All nodes send the time to each other at every tick. Fail if node 2 gets one of these messages from
// node 0 late or twice or hears nothing for a while.
fn links(net:Net,all:Bool)->Bytes !{alloc,state} = {
  let heard=words(nodes(net))
  let got=word_map()
  for step in 0..usize_max() {
    let event=next_event(net)
    if event==Over { break }
    match event {
      Start(i) => (),
      Tick(i) => { for to in 0..nodes(net) { if to!=i { send_net(Node(net,i),to,number_text(time_net(net))) } } },
      Message(mail) => {
        if mail.from==0 {
          word_set(heard,mail.to,time_net(net))
          if mail.to==2 {
            let sent=parse_num(mail.data)
            if time_net(net)-sent>50 { return join_bytes("late: ",mail.data) }
            if map_has(got,mail.data) { return join_bytes("twice: ",mail.data) }
            map_put(got,mail.data,1)
          }
        }
      },
      Over => ()
    }
    let silent=word_get(heard,2)+100<time_net(net)
    if silent && (!all || word_get(heard,1)+100<time_net(net)) { return join_bytes("silence: at ",number_text(time_net(net))) }
  }
  ""
}
fn one_link(net:Net)->Bytes !{alloc,state} = links(net,false)
fn two_links(net:Net)->Bytes !{alloc,state} = links(net,true)

// Both nodes start again at the same time.
fn twins(net:Net)->Bytes !{alloc,state} = {
  let mut last=0
  for step in 0..usize_max() {
    let event=next_event(net)
    if event==Over { break }
    match event {
      Start(i) => {
        if time_net(net)>0 {
          if last==time_net(net) { return join_bytes("twins: at ",number_text(last)) }
          last=time_net(net)
        }
      },
      Tick(i) => send_net(Node(net,i),i,"hello"),
      Message(mail) => (),
      Over => ()
    }
  }
  ""
}

// Node 0 forgets everything when it starts again, but that computer never crashes. Node 1 should not
// forget, but it does if it has the bug.
fn memory(net:Net,bug:Bool)->Bytes !{alloc,state} = {
  let starts=words(2)
  for step in 0..usize_max() {
    match next_event(net) {
      Start(i) => {
        if word_get(starts,i)==1 && (i==0 || bug) { return join_bytes("a node forgets: node ",number_text(i)) }
        word_set(starts,i,1)
      },
      Tick(i) => send_net(Node(net,i),i,"hello"),
      Message(mail) => (),
      Over => { break }
    }
  }
  ""
}
fn forgets(net:Net)->Bytes !{alloc,state} = memory(net,true)
fn remembers(net:Net)->Bytes !{alloc,state} = memory(net,false)

// Node 0 has a lease for 100 ms of its own clock from its first tick on. Node 1 takes over after this
// many ms of its clock. If both clocks can be wrong by 10%, 101 is too soon and 130 is fine.
fn lease(net:Net,wait:usize)->Bytes !{alloc,state} = {
  let first=words(2)
  for step in 0..usize_max() {
    match next_event(net) {
      Start(i) => (),
      Tick(i) => {
        if i==0 && word_get(first,0)==0 { for j in 0..2 { word_set(first,j,now_net(Node(net,j))) } }
        if i==1 && word_get(first,0)>0 && now_net(Node(net,1))>=word_get(first,1)+wait {
          return if now_net(Node(net,0))<word_get(first,0)+100 then join_bytes("two owners: at ",number_text(time_net(net))) else ""
        }
      },
      Message(mail) => (),
      Over => { break }
    }
  }
  ""
}
fn too_soon(net:Net)->Bytes !{alloc,state} = lease(net,101)
fn soon_enough(net:Net)->Bytes !{alloc,state} = lease(net,130)

fn wrong_clock(net:Net)->Bytes !{alloc,state} = if now_net(Node(net,0))==1000000 then "" else "a clock is wrong"

fn flood(net:Net)->Bytes !{alloc,state} = {
  for step in 0..usize_max() {
    let event=next_event(net)
    if event==Over { break }
    match event {
      Start(i) => send_net(Node(net,i),i,"more"),
      Tick(i) => (),
      Message(mail) => { for i in 0..2 { send_net(Node(net,mail.to),mail.from,"more") } },
      Over => ()
    }
  }
  ""
}

fn endless(net:Net)->Bytes !{alloc,state} = {
  for step in 0..usize_max() { let event=next_event(net) }
  ""
}

// Node 0 tries again until it can save.
fn stubborn(net:Net)->Bytes !{alloc,state} = {
  for step in 0..usize_max() {
    let event=next_event(net)
    if event==Over { break }
    if event==Tick(0) {
      for tries in 0..usize_max() {
        let done=match save_net(Node(net,0),"log","text") { Ok => true, Err(e) => !running(net,0) }
        if done { break }
      }
    }
  }
  ""
}

// Each node waits for its clock when it starts.
fn waiting(net:Net)->Bytes !{alloc,state} = {
  for step in 0..usize_max() {
    match next_event(net) {
      Start(i) => {
        let from=now_net(Node(net,i))
        for tries in 0..usize_max() { if now_net(Node(net,i))>from { break } }
      },
      Tick(i) => (), Message(mail) => (),
      Over => { return "" }
    }
  }
  ""
}

// Node 0 says hello when it starts again. This has to take 7 ms. If it takes 3 ms, something else fails.
fn exact(net:Net)->Bytes !{alloc,state} = {
  let starts=words(1)
  for step in 0..usize_max() {
    match next_event(net) {
      Start(i) => {
        if i==0 && word_get(starts,0)==1 { send_net(Node(net,0),1,number_text(time_net(net))) }
        if i==0 { word_set(starts,0,word_get(starts,0)+1) }
      },
      Tick(i) => send_net(Node(net,i),i,"0"),
      Message(mail) => {
        if mail.from!=mail.to {
          let took=time_net(net)-parse_num(mail.data)
          if took==3 { return "other: 3 ms" }
          if took==7 { return join_bytes("exact: at ",number_text(time_net(net))) }
        }
      },
      Over => { break }
    }
  }
  ""
}

fn lines(net:Net)->Bytes !{alloc,state} = {
  remark(net,"")
  remark(net,"one\\n  two\\n\\nthree\\n")
  remark(net,"four")
  "five\\nsix"
}

pub fn check(name:Bytes)->Check = {
NAMES  assert(false,"no such check")
  fine
}
""".replace("NAMES", "".join(f'  if name=="{name}" {{ return {name} }}\n' for name in (
    "both one_or_both two_ways colon dirty message tick start the_end the_sum fine one_link two_links "
    "twins forgets remembers too_soon soon_enough wrong_clock flood endless stubborn waiting "
    "exact lines".split())))

# hunt, replay each of many seeds, shrink or show a run, or write down random faults. The arguments are what to do, the
# check, the seed, a number of seeds, the setup and the faults.
RUNS = """use checks.{check}
use given.{given_faults,given_setup}
use std.parse.{try_parse_num}
use std.sim_net.{Fault,Found,Keep,What,hunt,hunt_with,random_faults,replay,report,show,shrink,shrink_more}

fn seed_number(text:Bytes)->u64 = match try_parse_num[u64](text) {
  Ok(n) => n,
  Err(e) => 0
}

fn no_jumps(f:Fault)->Bool !{} = f.what!=Forward && f.what!=Back
fn crashes(f:Fault)->Bool !{} = f.what==Crash && f.node==1
fn power_cuts(f:Fault)->Bool !{} = f.what==PowerCut && f.node==1
fn late_crashes(f:Fault)->Bool !{} = f.what!=Crash || f.at>=50
fn small_drifts(f:Fault)->Bool !{} = f.what==Drift && f.more>=90 && f.more<=110

fn keep(name:Bytes)->Keep = {
  if name=="hunt_crashes" { return crashes }
  if name=="hunt_power_cuts" { return power_cuts }
  if name=="hunt_small_drifts" { return small_drifts }
  if name=="more" { return |f| true }
  if name=="more_late" { return late_crashes }
  assert(name=="hunt_some","no such faults")
  no_jumps
}

fn main()->Unit = {
  let what=arg(0)
  let test=check(arg(1))
  let first=seed_number(arg(2))
  let count=parse_num(arg(3))
  let setup=given_setup(arg(4))
  let faults=given_faults(arg(5))
  if what=="hunt" {
    let found=hunt(setup,first,count,test)
    print_num(found.tries)
    print_bytes(report(found))
  } else if what=="each" {
    for i in 0..count {
      let seed=first+u64(i)
      let list=random_faults(setup,seed)
      let found=replay(setup,seed,list,test)
      let again=replay(setup,seed,list,test)
      assert(again.trace==found.trace,"the second run differs")
      print_bytes(report(found))
      print_line("---")
    }
  } else if starts_with(what,0,"hunt_") {
    let found=hunt_with(setup,first,count,keep(what),test)
    print_num(found.tries)
    print_bytes(report(found))
  } else if what=="each_some" {
    for i in 0..count {
      let seed=first+u64(i)
      let all=random_faults(setup,seed)
      let mut list=Vec[Fault]()
      for j in 0..all.len { if no_jumps(all[j]) { list.push(all[j]) } }
      let found=replay(setup,seed,list,test)
      print_bytes(report(found))
      print_line("---")
    }
  } else if what=="faults" {
    for i in 0..count {
      let seed=first+u64(i)
      let found=Found(setup,seed,seed,random_faults(setup,seed),"some faults","",0)
      print_bytes(report(found))
      print_line("---")
    }
  } else if what=="long" {
    let trace=buffer()
    for i in 1..count+1 {
      buf_append(trace,number_text(i))
      buf_push(trace,10)
    }
    let found=Found(setup,first,first,given_faults(arg(5)),"a long run",buf_bytes(trace),0)
    print_bytes(report(found))
  } else if what=="shrink" {
    let found=shrink(setup,first,faults,test)
    print_num(found.tries)
    print_bytes(report(found))
  } else if starts_with(what,0,"more") {
    let run=replay(setup,first,faults,test)
    let found=shrink_more(run,count,keep(what),test)
    print_num(found.tries)
    print_bytes(report(found))
  } else {
    let found=replay(setup,first,faults,test)
    print_num(found.tries)
    show(found,test)
  }
}
"""

# The code of a report goes into a program as it is.
PASTED = """use checks.{check}
use std.sim_net.{Fault,Net,Setup,What,replay,report}

fn play(net:Net)->Bytes !{alloc,state} = {
  let run=check("CHECK")
  run(net)
}

fn main()->Unit = {
CODE
  print_bytes(report(found))
}
"""

# Only the power cut and the jump matter to the check named both.
FOUR = "Drift 25 1 0 70 300; PowerCut 50 0 0 30 1; Late 90 1 0 50 5; Forward 101 1 0 0 7000"
SHOWN = """a runtime error
first seen with seed 0

let mut faults=Vec[Fault]()
faults.push(Fault(Drift,25,1,0,70,300)) // at 25 ms, node 1 has a clock that runs at 300% of its speed for 70 ms
faults.push(Fault(PowerCut,50,0,0,30,1)) // at 50 ms, node 0 will lose its power after 1 more operation and start again 30 ms later
faults.push(Fault(Late,90,1,0,50,5)) // at 90 ms, messages from node 1 to node 0 take up to 5 ms longer for 50 ms
faults.push(Fault(Forward,101,1,0,0,7000)) // at 101 ms, node 1 has a clock that jumps ahead by 7000 ms
let found=replay(Setup(2,0,300,100),0,faults,play)

"""


class SimNetTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="slop sim net "))).resolve()
        for name, text in (("given", GIVEN), ("play", PLAY), ("checks", CHECKS), ("runs", RUNS)):
            (cls.work / f"{name}.slop").write_text(text)
        with ThreadPoolExecutor(4) as pool:
            cls.player, cls.runner = pool.map(cls.build, ("play", "runs"))

    @classmethod
    def build(cls, name):
        command = [ROOT / "slop", "build", "--no-verify", "--root", cls.work, "--std-root", ROOT / "std", "-o", cls.work / name]
        run = subprocess.run([*command, cls.work / f"{name}.slop"], capture_output=True, text=True, env=dict(os.environ, SLOPC=str(SLOPC)))
        if run.returncode:
            raise AssertionError(run.stderr)
        return cls.work / name

    def start(self, faults="", actions="", seed=0, nodes=2, trouble=210, calm=100):
        return subprocess.run([self.player, str(seed), f"{nodes} 0 {trouble} {calm}", faults.replace("; ", "\n"),
                               *filter(None, actions.split("; "))], capture_output=True, text=True, timeout=30)

    def play(self, *arguments, **options):
        """What the programs see and the trace. Leave out the starts at time 0 and all ticks."""
        run = self.start(*arguments, **options)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        seen, trace = run.stdout.split("\n\n")
        self.ticks = [tuple(map(int, line)) for line in re.findall(r"(?m)^(\d+) node (\d+) ticks at (\d+)$", seen)]
        return [line for line in seen.splitlines() if "ticks" not in line and not re.match(r"0 node \d starts", line)], trace.splitlines()

    def clock(self, node, until):
        """The times of the node's ticks and what its clock showed then"""
        return [(time, clock - 1000000) for time, i, clock in self.ticks if i == node and time <= until]

    def run_checks(self, what, check, seed=0, count=0, faults="", setup="2 0 300 100"):
        return subprocess.run([self.runner, what, check, str(seed), str(count), setup, faults.replace("; ", "\n")],
                              capture_output=True, text=True, timeout=60)

    def read(self, text):
        """The failure in a report, the seed that found it, the faults, the arguments of replay and the trace"""
        head, code, trace = text.split("\n\n", 2)
        # Without a failure, there is no line about the seed.
        wrong, first = head.split("\n") if head != "nothing went wrong" else (head, None)
        start, *faults, end = code.split("\n")
        self.assertEqual(start, "let mut faults=Vec[Fault]()")
        faults = [re.fullmatch(r"faults\.push\((Fault\(\w+(?:,\d+){5}\))\) // at \d+ ms, .+", line)[1] for line in faults]
        return (wrong, first and int(re.fullmatch(r"first seen with seed (\d+)", first)[1]), faults,
                re.fullmatch(r"let found=replay\((Setup\(.+\),\d+),faults,play\)", end)[1], trace)

    def find(self, *arguments, **options):
        """Hunt or shrink. The result is the number of runs and the report."""
        run = self.run_checks(*arguments, **options)
        self.assertEqual((run.returncode, run.stderr), (0, ""))
        tries, _, report = run.stdout.partition("\n")
        return int(tries), report

    def test_crash_between_two_sends(self):
        seen, trace = self.play("Crash 30 0 0 50 1", "40 0 send 1 A; 40 0 send 1 B; 60 1 send 0 C; 90 0 send 1 D; 100 1 send 0 E")
        self.assertEqual(seen, ["41 node 1 gets A from 0", "90 node 0 starts", "91 node 1 gets D from 0", "101 node 0 gets E from 1"])
        self.assertEqual(trace, [
            "    0  node 0 starts",
            "    0  node 1 starts",
            "   30  node 0 will crash after 1 more operation and start again 50 ms later",
            "   40  node 0 crashes before send",
            "   41  0 > 1  A",
            "   61  1 > 0  C  (lost, the node is down)",
            "   90  node 0 starts",
            "   91  0 > 1  D",
            "  101  1 > 0  E",
            "  210  all faults end",
        ])

    def test_crash_or_power_cut_inside_a_save(self):
        """Stop before each operation of a save, and look at what the next start finds."""
        new = ".slop-1.tmp"
        left = [["log=old"], ["log=old", f"{new}="], ["log=old", f"{new}=new "], ["log=old", f"{new}=new text"],
                ["log=old", f"{new}=new text"], ["log=new text"], ["log=new text"]]
        steps = [f"create {new}", f"write {new}", f"write {new}", f"sync {new}", "rename to log", "sync folder of log", "send"]
        for before, step in enumerate(steps):
            for what, first, crash, time in (
                    ("Crash", "", "", 40), ("PowerCut", "", "", 40),
                    # The program saves while it starts. This fault begins after the first crash, or before it and waits.
                    ("Crash", "Crash 10 0 0 20 0; ", "20 0 send 1 B; ", 40),
                    ("Crash", "Crash 25 0 0 50 0; ", "40 0 send 1 B; ", 90), ("PowerCut", "Crash 25 0 0 50 0; ", "40 0 send 1 B; ", 90)):
                with self.subTest(what, first=first, before=before):
                    seen, trace = self.play(f"{first}{what} 30 0 0 30 {before}",
                                            f"0 0 save old; {crash}{time} 0 save new text; {time} 0 send 1 A")
                    # The power cut undoes everything that wasn't synced, such as the rename.
                    found = left[before] if what == "Crash" else ["log=new text" if before == 6 else "log=old"]
                    again = [f"{time} node 0 starts", f"{time} node 0 has log=old"] if first else []
                    saved = [f"{time} node 0 saved"] if before == 6 else []
                    self.assertEqual(seen, ["0 node 0 saved", *again, *saved, f"{time + 30} node 0 starts",
                                            *(f"{time + 30} node 0 has {file}" for file in found)])
                    off, after = (", the power is off", " after a power failure") if what == "PowerCut" else ("", "")
                    will = "lose its power" if what == "PowerCut" else "crash"
                    self.assertIn(f"{time if first else 30:5}  node 0 will {will} after {before} more operation{'s' * (before != 1)} "
                                  "and start again 30 ms later", trace)
                    self.assertIn(f"{time:5}  node 0 crashes before {step}{off}", trace)
                    self.assertIn(f"{time + 30:5}  node 0 starts{after}", trace)

    def test_faults_hit_the_first_start(self):
        actions = "0 0 save new text; 20 0 save more"
        for before, found in enumerate(([], [".slop-0.tmp="], [".slop-0.tmp=new "], [".slop-0.tmp=new text"], [".slop-0.tmp=new text"],
                                        ["log=new text"])):
            with self.subTest(before=before):
                seen, trace = self.play(f"Crash 0 0 0 50 {before}", actions)
                self.assertEqual(seen, ["50 node 0 starts", *(f"50 node 0 has {file}" for file in found), "50 node 0 saved"])
                self.assertEqual(trace[:2], ["    0  node 0 starts", f"    0  node 0 will crash after {before} more operation{'s' * (before != 1)} "
                                             "and start again 50 ms later"])
        self.assertEqual(self.play("DiskError 0 0 0 0 1", actions)[0], ["0 node 0 kept 5", "20 node 0 saved"])
        self.assertEqual(self.play("DiskFull 0 0 0 0 1", actions)[0], ["0 node 0 kept 28", "20 node 0 kept 28"])

    def test_disk_faults_hit_the_next_start(self):
        actions = "0 0 save old; 20 0 send 1 A; 90 0 save new; 100 0 save more"
        for fault, replies in (("DiskError 30 0 0 0 0", ("kept 5", "saved")), ("DiskFull 30 0 0 0 0", ("kept 28", "kept 28"))):
            with self.subTest(fault):
                seen, trace = self.play("Crash 10 0 0 70 0; " + fault, actions)
                self.assertEqual(seen[1:], ["90 node 0 starts", "90 node 0 has log=old", f"90 node 0 {replies[0]}", f"100 node 0 {replies[1]}"])
                self.assertEqual([line[:5] for line in trace if "will have a" in line], ["   90"])
        # More than one fault can wait for the same start.
        seen = self.play("Crash 10 0 0 70 0; DiskError 30 0 0 0 0; Crash 40 0 0 20 1", actions + "; 90 0 send 1 B")[0]
        self.assertEqual(seen[3:], ["90 node 0 kept 5", "110 node 0 starts", "110 node 0 has log=old", "110 node 0 saved"])

    def test_a_second_crash_waits_for_the_first_one(self):
        """The first crash comes after three more operations. The others wait for one start of this node each."""
        seen, trace = self.play("Crash 30 0 0 20 3; Crash 35 0 0 40 0; PowerCut 35 0 0 10 1", nodes=3,
                                actions="0 0 save old; 40 2 stop; 40 0 send 1 A; 40 0 send 1 B; 60 0 send 1 C; 60 0 send 1 D; 80 0 send 1 E; "
                                        "120 0 send 1 F; 120 0 save new; 130 0 send 1 G")
        self.assertEqual(seen, ["0 node 0 saved", "41 node 1 gets A from 0", "41 node 1 gets B from 0", "61 node 1 gets C from 0",
                                "80 node 0 starts", "80 node 0 has log=old", "90 node 2 starts", "120 node 0 starts", "120 node 0 has log=old",
                                "121 node 1 gets F from 0", "130 node 0 starts", "130 node 0 has log=old", "131 node 1 gets G from 0"])
        self.assertEqual(trace[4:], [
            "   30  node 0 will crash after 3 more operations and start again 20 ms later",
            "   40  node 2 stops",
            "   41  0 > 1  A",
            "   41  0 > 1  B",
            "   60  node 0 crashes before send",
            "   61  0 > 1  C",
            "   80  node 0 starts",
            "   80  node 0 will crash after 0 more operations and start again 40 ms later",
            "   80  node 0 crashes before send",
            "   90  node 2 starts",
            "  120  node 0 starts",
            "  120  node 0 will lose its power after 1 more operation and start again 10 ms later",
            "  120  node 0 crashes before create .slop-1.tmp, the power is off",
            "  121  0 > 1  F",
            "  130  node 0 starts after a power failure",
            "  131  0 > 1  G",
            "  210  all faults end",
        ])

    def test_power_cut_while_the_program_is_down(self):
        actions = "0 0 save old; 40 0 save new"
        self.assertEqual(self.play("Crash 30 0 0 50 5", actions)[0][1:], ["90 node 0 starts", "90 node 0 has log=new"])
        # The next crash is a plain one again.
        seen, trace = self.play("Crash 30 0 0 50 5; PowerCut 50 0 0 10 9; Crash 110 0 0 10 5", actions + "; 120 0 save third")
        self.assertEqual(seen[1:], ["90 node 0 starts", "90 node 0 has log=old", "130 node 0 starts", "130 node 0 has log=third"])
        self.assertEqual(trace[4:7], ["   40  node 0 crashes before sync folder of log", "   50  node 0 loses its power while it is down",
                                      "   90  node 0 starts after a power failure"])
        # It lasts for its span if that is longer. The number of operations doesn't matter.
        self.assertEqual(self.play("Crash 30 0 0 50 5; PowerCut 50 0 0 100 9", actions)[0][1:], ["150 node 0 starts", "150 node 0 has log=old"])
        seen, trace = self.play("PowerCut 0 0 0 40 9", "40 0 save new")
        self.assertEqual(seen, ["40 node 0 starts", "40 node 0 saved"])
        self.assertEqual(trace[:3], ["    0  node 0 loses its power while it is down", "    0  node 1 starts",
                                     "   40  node 0 starts after a power failure"])

    def test_a_power_cut_can_keep_a_part(self):
        """Replace a file without any sync. With most seeds, the new name can survive although the text doesn't."""
        actions = "; ".join(f"0 {i} save old; 40 {i} replace new text" + f"; 40 {i} send {i} A" * 3 for i in range(3))

        def found(what, seed):
            faults = "; ".join(f"{what} 30 {i} 0 40 4" for i in range(3))
            lines = [re.fullmatch(r"\d+ node (\d) has (.+)", line) for line in self.play(faults, actions, seed=seed, nodes=3)[0]]
            return [tuple(line[2] for line in lines if line and int(line[1]) == i) for i in range(3)]

        self.assertEqual(found("PowerCut", 0), [("log=old",)] * 3)
        with ThreadPoolExecutor(4) as pool:
            after_crashes = list(pool.map(lambda seed: found("Crash", seed), range(1, 21)))
            lost, again = (list(pool.map(lambda seed: found("PowerCut", seed), range(1, 61))) for _ in range(2))
        self.assertEqual(after_crashes, [[("log=new text",)] * 3] * 20)
        self.assertEqual(lost, again)
        parts = ["new text"[:end] for end in range(9)]
        possible = {("log=old",), *((f"log={part}",) for part in parts), *(("log=old", f"new={part}") for part in parts)}
        seen = {files for three in lost for files in three}
        self.assertLessEqual(seen, possible)
        self.assertLessEqual({("log=old",), ("log=new text",), ("log=",), ("log=old", "new=")}, seen)
        self.assertTrue(any((f"log={part}",) in seen for part in parts[1:-1]), seen)
        # Each computer has its own luck.
        self.assertGreater(sum(len(set(three)) > 1 for three in lost), 20)

    def test_disk_error(self):
        kept, unsure = ("kept 5", "can't save"), ("unsure 5", "may not have saved")
        for more, ((reply, what), text) in enumerate([(kept, "old")] * 4 + [(unsure, "old"), (unsure, "new text")]):
            with self.subTest(more=more):
                seen, trace = self.play(f"DiskError 30 0 0 0 {more}",
                                        "0 0 save old; 40 0 send 1 A; 40 0 save new text; 40 0 load; 60 0 save third")
                self.assertEqual(seen, ["0 node 0 saved", f"40 node 0 {reply}", f"40 node 0 loads {text}", "41 node 1 gets A from 0",
                                        "60 node 0 saved"])
                self.assertEqual(trace[3:], [
                    # A send is no file operation.
                    f"   30  node 0 will have a disk error after {more} more file operation{'s' * (more != 1)}",
                    f"   40  node 0 {what} log: error 5",
                    "   41  0 > 1  A",
                    "   60  node 0 saves log",
                    "  210  all faults end",
                ])

    def test_disk_full_until_the_program_restarts(self):
        seen, trace = self.play("DiskFull 30 0 0 0 1", "0 0 save old; 40 0 save A; 60 0 save B; 60 0 load; 80 0 stop; 140 0 save C")
        self.assertEqual(seen, ["0 node 0 saved", "40 node 0 kept 28", "60 node 0 kept 28", "60 node 0 loads old", "130 node 0 starts",
                                "130 node 0 has log=old", "140 node 0 saved"])
        self.assertEqual(trace[3], "   30  node 0 will have a full disk after 1 more file operation")

    def test_a_new_disk_fault_replaces_the_last_one(self):
        for first in ("DiskError", "DiskFull"):
            with self.subTest(first):
                seen = self.play(f"{first} 10 0 0 0 7; DiskError 30 0 0 0 0", "40 0 save A; 60 0 save B; 80 0 save C")[0]
                self.assertEqual(seen, ["40 node 0 kept 5", "60 node 0 saved", "80 node 0 saved"])

    def test_pause(self):
        seen, trace = self.play("Pause 30 1 0 100 0", "40 0 send 1 A; 40 0 send 1 B; 60 0 send 1 C; 120 0 send 1 D; 140 0 send 1 E")
        self.assertEqual(seen, [*(f"130 node 1 gets {name} from 0" for name in "ABCD"), "141 node 1 gets E from 0"])
        self.assertEqual(self.clock(1, 160), [(20, 20), (130, 130), (140, 140), (160, 160)])
        self.assertEqual(self.clock(0, 160), [(time, time) for time in range(20, 161, 20)])
        self.assertEqual(trace[2:7], ["   30  node 1 is paused for 100 ms", "  130  0 > 1  A  (sent at 40)", "  130  0 > 1  B  (sent at 40)",
                                      "  130  0 > 1  C  (sent at 60)", "  130  0 > 1  D"])
        # The later end counts if there are two.
        for pauses in ("Pause 30 1 0 100 0; Pause 50 1 0 10 0", "Pause 30 1 0 10 0; Pause 40 1 0 90 0"):
            with self.subTest(pauses):
                self.play(pauses)
                self.assertEqual(self.clock(1, 150), [(20, 20), (130, 130), (140, 140)])

    def test_a_program_cannot_start_during_a_pause(self):
        seen, trace = self.play("Pause 0 0 0 90 0", "40 1 send 0 A; 90 0 send 1 B")
        self.assertEqual(seen, ["90 node 0 starts", "91 node 1 gets B from 0"])
        self.assertEqual(self.clock(0, 120), [(100, 100), (120, 120)])
        self.assertEqual(trace[:4], ["    0  node 0 is paused for 90 ms", "    0  node 1 starts", "   41  1 > 0  A  (lost, the node is down)",
                                     "   90  node 0 starts"])
        # The same after a crash. It waits only for the later end.
        for pause, time in ((100, 150), (5, 60)):
            with self.subTest(pause=pause):
                self.assertEqual(self.play(f"Crash 30 0 0 20 0; Pause 50 0 0 {pause} 0", "40 0 send 1 A")[0], [f"{time} node 0 starts"])
                self.assertEqual([time for time, _ in self.clock(0, 170)], [20, 40, *range(time // 20 * 20 + 20, 170, 20)])

    def test_drift(self):
        for percent, during in {
            0: [],
            50: [(50, 40), (90, 60), (130, 80), (170, 100)],
            200: [(time, 30 + 2 * (time - 30)) for time in range(35, 190, 10)],
        }.items():
            with self.subTest(percent=percent):
                trace = self.play(f"Drift 30 0 0 160 {percent}")[1]
                # The clock goes on from where it is when the drift ends after 160 ms.
                after = 30 + 160 * percent // 100 + 10
                self.assertEqual(self.clock(0, 220), [(20, 20), *during, (200, after), (220, after + 20)])
                self.assertEqual(self.clock(1, 220), [(time, time) for time in range(20, 221, 20)])
                text = f"node 0 has a clock that runs at {percent}% of its speed for 160 ms"
                self.assertEqual(trace[2:4], [f"   30  {text}", f"  190  that ends: {text}"])

    def test_one_drift_after_another(self):
        """The second one begins when the first one ends. It makes no difference which is first in the list."""
        faults = ["Drift 30 0 0 50 50", "Drift 80 0 0 40 200"]
        for order in (faults, faults[::-1]):
            with self.subTest(order[0]):
                self.play("; ".join(order))
                self.assertEqual(self.clock(0, 140), [(20, 20), (50, 40), (83, 61), (93, 81), (103, 101), (113, 121), (125, 140)])
        # If they overlap, the clock is right again after the first one ends.
        self.play("Drift 40 0 0 40 200; Drift 60 0 0 100 50")
        self.assertEqual(self.clock(0, 140), [(20, 20), (40, 40), (50, 60), (60, 80), (90, 100), (110, 120), (130, 140)])

    def test_no_tick_is_late(self):
        """A tick comes in the first millisecond in which the clock shows the next multiple of 20. A fast clock can skip that."""
        for percent in (99, 90, 9, 110):
            for start in (0, 11):
                with self.subTest(percent=percent, start=start):
                    self.play(f"Drift 0 0 0 3000 {percent}; PowerCut 0 0 0 {start} 0", trouble=3000)
                    shown = [time * percent // 100 for time in range(3000)]
                    expected = [(time, shown[time]) for time in range(start + 1, 3000) if shown[time] // 20 > shown[time - 1] // 20]
                    self.assertEqual(self.clock(0, 2999), expected)
                    self.assertTrue(percent > 100 or all(clock % 20 == 0 for _, clock in expected))

    def test_clock_jumps(self):
        for fault, later, ticks in (("Forward 30 0 0 0 1000", "ahead by 1000 ms", [(20, 20), (40, 1040), (60, 1060)]),
                                    ("Forward 30 0 0 0 5", "ahead by 5 ms", [(20, 20), (35, 40), (55, 60)]),
                                    ("Back 30 0 0 0 1000", "back by 1000 ms", [(20, 20), (40, -960), (60, -940)])):
            with self.subTest(fault):
                trace = self.play(fault)[1]
                self.assertEqual(self.clock(0, 60), ticks)
                self.assertEqual(self.clock(1, 60), [(20, 20), (40, 40), (60, 60)])
                self.assertEqual(trace[2], f"   30  node 0 has a clock that jumps {later}")

    def test_a_tick_that_is_due_still_comes(self):
        """Trouble ends or a clock changes just then."""
        self.play("Late 60 1 0 0 0; Forward 40 0 0 0 0", trouble=100)
        self.assertEqual(self.clock(0, 120), [(time, time) for time in range(20, 121, 20)])
        self.play("Drift 40 0 0 20 100; Back 80 0 0 0 40; Forward 100 0 0 0 30")
        self.assertEqual(self.clock(0, 130), [(20, 20), (40, 40), (60, 60), (80, 40), (100, 90), (110, 100), (130, 120)])

    def test_numbers_that_are_too_large(self):
        """A clock runs at up to ten times its speed, and there is no node 2 of two."""
        self.play("Drift 30 1 0 20 1000")
        ticks = self.clock(1, 100)
        self.assertEqual(ticks[:4], [(20, 20), (31, 40), (33, 60), (35, 80)])
        trace = self.play("Drift 30 1 0 20 5000")[1]
        self.assertEqual(self.clock(1, 100), ticks)
        self.assertEqual(trace[2], "   30  node 1 has a clock that runs at 1000% of its speed for 20 ms")
        for fault in ("Pause 30 2 0 20 0", "Cut 30 2 0 20 0", "Cut 30 0 2 20 0"):
            run = self.start(fault)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", "Slop runtime error: there is no such node\n"), fault)
        # Only the last three kinds have a second node.
        self.assertEqual(self.play("Alone 30 0 9 20 0")[1][2], "   30  node 0 is cut off for 20 ms")

    def test_messages_with_trouble(self):
        """All three nodes send to each other and to themselves during the fault and after it."""
        pairs = [f"{a}{b}" for a in range(3) for b in range(3)]
        actions = "; ".join(f"{time} {a} send {b} {time}" for time in (40, 100) for a, b in pairs)
        alone = ["01", "02", "10", "20"]
        for fault, lost, late, again in (
                ("Alone 30 0 0 50 0", alone, [], []),
                ("Cut 30 0 1 50 0", ["01"], [], []),
                ("Cut 30 0 0 50 0", ["01", "02"], [], []),
                ("Cut 30 0 1 50 100", [], [], []),
                ("Late 30 0 1 50 300", [], ["01"], []),
                ("Late 30 0 0 50 300", [], ["01", "02"], []),
                ("Twice 30 0 1 50 300", [], [], ["01"]),
                ("Twice 30 0 0 50 300", [], [], ["01", "02"])):
            with self.subTest(fault):
                seen, trace = self.play(fault, actions, nodes=3, calm=200)
                expected = {(341 if pair in late else 41, pair) for pair in pairs if pair not in lost}
                expected |= {(341, pair) for pair in again} | {(101, pair) for pair in pairs}
                got = [re.fullmatch(r"(\d+) node (\d) gets \d+ from (\d)", line).groups() for line in seen]
                self.assertEqual(sorted((int(time), a + b) for time, b, a in got), sorted(expected))
                self.assertEqual([line for line in trace if "(lost)" in line], [f"   40  {a} > {b}  40  (lost)" for a, b in pairs if a + b in lost])
                self.assertIn("   80  that ends: " + trace[3][7:], trace)

    def test_a_late_message_that_comes_twice(self):
        seen, _ = self.play("Late 30 0 1 50 60; Twice 30 0 1 50 30", "40 0 send 1 A")
        self.assertEqual(seen, ["101 node 1 gets A from 0", "131 node 1 gets A from 0"])
        # With other seeds, both copies take the same random way first.
        actions = "; ".join(f"40 0 send 1 {i}" for i in range(50))
        gaps = set()
        for seed in range(1, 6):
            times = []
            for fault in ("", "; Twice 30 0 1 50 30"):
                times.append({})
                for line in self.play("Late 30 0 1 50 60" + fault, actions, seed=seed)[0]:
                    if match := re.fullmatch(r"(\d+) node 1 gets (\d+) from 0", line):
                        times[-1].setdefault(match[2], []).append(int(match[1]))
            once, both = times
            self.assertEqual({text: found[:1] for text, found in both.items()}, once)
            gaps |= {second - first for first, second in both.values()}
        self.assertEqual((min(gaps), max(gaps)), (0, 30))

    def test_no_message_gets_to_a_node_that_is_alone(self):
        """These are on their way when the fault begins. The message from the node itself has left already."""
        seen, _ = self.play("Late 30 0 1 20 100; Late 30 1 1 20 60; Alone 60 1 0 70 0",
                            "40 0 send 1 A; 40 1 send 0 B; 60 1 send 1 C; 140 0 send 1 D")
        self.assertEqual(seen, ["61 node 1 gets C from 1", "101 node 0 gets B from 1", "141 node 1 gets A from 0", "141 node 1 gets D from 0"])
        seen, trace = self.play("Late 30 0 1 20 100; Alone 60 1 0 140 0", "40 0 send 1 A")
        self.assertEqual(seen, [])
        self.assertIn("  141  0 > 1  A  (lost, the node is cut off)", trace)
        # The end of one fault doesn't end another one.
        seen, _ = self.play("Alone 30 1 0 40 0; Alone 50 1 0 60 0", "40 0 send 1 A; 80 0 send 1 B; 120 0 send 1 C")
        self.assertEqual(seen, ["121 node 1 gets C from 0"])

    def test_cut_with_a_percentage(self):
        actions = "; ".join(f"40 0 send 1 {i}" for i in range(400))
        for percent, least, most in ((0, 0, 0), (30, 80, 160), (99, 380, 399), (100, 400, 400)):
            with self.subTest(percent=percent):
                self.assertTrue(least <= len(self.play(f"Cut 30 0 1 50 {percent}", actions)[0]) <= most)

    def test_other_seeds_have_random_times(self):
        actions = "; ".join(f"40 0 send 1 {i}" for i in range(50))
        clocks, starts = [], set()
        for seed in range(1, 11):
            for fault, most in (("", 10), ("Late 0 0 1 200 50", 60)):
                with self.subTest(fault, seed=seed):
                    seen, trace = self.play(fault, actions, seed=seed)
                    sent = min(time for time, node, _ in self.ticks if node == 0 and time >= 40)
                    delays = {int(line.split()[0]) - sent for line in seen if "gets" in line}
                    self.assertTrue(1 <= min(delays) and most * 3 // 4 <= max(delays) <= most, delays)
            for line in trace:
                if match := re.fullmatch(r" *(\d+)  node (\d) starts, its clock is at (\d+)", line):
                    time, node, clock = map(int, match.groups())
                    starts.add(time)
                    self.assertEqual({later - when for when, i, later in self.ticks if i == node}, {clock - time})
            clocks += [clock - 1000000 - time for time, _, clock in self.ticks]
        self.assertTrue(0 <= min(clocks) < 10000 and 50000 < max(clocks) < 60000, (min(clocks), max(clocks)))
        self.assertTrue(max(starts) < 20 and len(starts) > 5, starts)

    def test_a_program_that_ends_is_back_after_50_ms(self):
        """Until then it can't do anything. A crash that was still to come is off."""
        seen, trace = self.play("Crash 30 0 0 9 3",
                                "0 0 save old; 40 0 stop; 40 0 send 1 A; 40 0 save new; 40 0 load; 60 1 send 0 B; 100 0 save C")
        self.assertEqual(seen, ["0 node 0 saved", "40 node 0 can't load 5", "90 node 0 starts", "90 node 0 has log=old", "100 node 0 saved"])
        self.assertEqual(trace[4:7], ["   40  node 0 stops", "   61  1 > 0  B  (lost, the node is down)", "   90  node 0 starts"])

    def test_a_crash_that_the_test_plans(self):
        """It is over at once and the power stays on, whatever other faults this node had before."""
        actions = "0 0 save old; 40 0 send 0 A; 120 0 crash 0; 120 0 send 1 B; 140 0 send 1 C"
        for fault, trouble, before in (
                ("", 210, ["41 node 0 gets A from 0"]),
                ("PowerCut 30 0 0 50 0", 210, ["90 node 0 starts", "90 node 0 has log=old"]),
                # This one never happens.
                ("PowerCut 30 0 0 50 1", 110, ["41 node 0 gets A from 0"])):
            with self.subTest(fault, trouble=trouble):
                seen, trace = self.play(fault, actions, trouble=trouble, calm=200)
                self.assertEqual(seen, ["0 node 0 saved", *before, "120 node 0 starts", "120 node 0 has log=old", "141 node 1 gets C from 0"])
                at = trace.index("  120  node 0 crashes before send")
                self.assertEqual(trace[at + 1], "  120  node 0 starts")
        # The program stops before that power cut comes, so its operation doesn't matter any more.
        trace = self.play("PowerCut 30 0 0 70 1", "0 0 save old; 40 0 stop; 100 0 crash 1; 100 0 send 1 A; 120 0 send 1 B")[1]
        self.assertEqual(trace[-3:], ["  120  node 0 crashes before send", "  120  node 0 starts", "  210  all faults end"])

    def test_a_planned_crash_and_one_from_a_fault(self):
        """The one that the test plans always happens. It comes before the second message, and the power stays on."""
        actions = "0 0 save old; 40 0 crash 1; 60 0 send 1 A; 80 0 send 1 B; 100 0 send 1 C; 120 0 send 1 D; 200 0 send 1 E"
        for what, will, off, after in (("Crash", "crash", "", ""),
                                       ("PowerCut", "lose its power", ", the power is off", " after a power failure")):
            planned = ["   61  0 > 1  A", "   80  node 0 crashes before send", "   80  node 0 starts"]
            with self.subTest(what, begins="later"):
                # The fault waits for the start.
                seen, trace = self.play(f"{what} 50 0 0 70 1", actions)
                self.assertEqual(seen, ["0 node 0 saved", "61 node 1 gets A from 0", "80 node 0 starts", "80 node 0 has log=old",
                                        "101 node 1 gets C from 0", "190 node 0 starts", "190 node 0 has log=old", "201 node 1 gets E from 0"])
                self.assertEqual(trace[3:], [
                    *planned, f"   80  node 0 will {will} after 1 more operation and start again 70 ms later", "  101  0 > 1  C",
                    f"  120  node 0 crashes before send{off}", f"  190  node 0 starts{after}", "  201  0 > 1  E", "  210  all faults end"])
            for more in (0, 9):
                with self.subTest(what, begins="earlier", more=more):
                    # The plan replaces the fault, whichever would come first.
                    seen, trace = self.play(f"{what} 30 0 0 70 {more}", actions)
                    self.assertEqual(seen, ["0 node 0 saved", "61 node 1 gets A from 0", "80 node 0 starts", "80 node 0 has log=old",
                                            *(f"{time} node 1 gets {name} from 0" for time, name in ((101, "C"), (121, "D"), (201, "E")))])
                    self.assertEqual(trace[3:], [f"   30  node 0 will {will} after {more} more operations and start again 70 ms later",
                                                 *planned, "  101  0 > 1  C", "  121  0 > 1  D", "  201  0 > 1  E", "  210  all faults end"])

    def test_what_comes_first_at_the_same_time(self):
        """Faults, then programs that start or tick, then messages"""
        seen, trace = self.play("Crash 40 1 0 50 0; Late 80 0 1 9 9", "40 1 send 0 A; 80 0 send 1 B")
        self.assertEqual(seen, ["90 node 1 starts", "90 node 1 gets B from 0"])
        self.assertEqual(trace[2:4], ["   40  node 1 will crash after 0 more operations and start again 50 ms later",
                                      "   40  node 1 crashes before send"])

    def test_up_to_seven_nodes(self):
        """Each one has its own disk."""
        actions = "; ".join(f"0 {i} save disk {i}; 40 {i} stop" for i in range(7))
        self.assertEqual(self.play("", actions, nodes=7)[0], [*(f"0 node {i} saved" for i in range(7)), *(
            line for i in range(7) for line in (f"90 node {i} starts", f"90 node {i} has log=disk {i}"))])
        for nodes in (0, 8):
            run = self.start(nodes=nodes)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", "Slop runtime error: a simulated network has 1 to 7 nodes\n"))

    def test_all_trouble_ends(self):
        faults = ("Crash 30 0 0 9000 0; Drift 30 1 0 9000 0; DiskFull 30 1 0 0 0; Alone 30 2 0 9000 0; DiskError 30 2 0 0 0; "
                  "Cut 30 3 0 9000 0; Late 30 3 4 9000 900; Crash 30 3 0 0 99; Twice 30 4 3 9000 900; Pause 30 4 0 9000 0; "
                  # These still wait for something, and the last one is too late.
                  "Crash 50 0 0 50 0; DiskFull 50 0 0 0 0; PowerCut 50 3 0 50 0; Alone 110 1 0 50 0")
        nodes = range(5)
        pairs = [(a, b) for a in nodes for b in nodes]
        actions = "; ".join(["40 0 send 1 lost", *(f"120 {a} send {b} A" for a, b in pairs), *(f"120 {a} save text" for a in nodes)])
        seen, trace = self.play(faults, actions, nodes=5, trouble=110)
        self.assertEqual(seen, ["110 node 0 starts", *(f"120 node {a} saved" for a in nodes), *(f"121 node {b} gets A from {a}" for a, b in pairs)])
        self.assertEqual([line for line in trace if line[:5] == "  110"], ["  110  all faults end", "  110  node 0 starts"])
        # All clocks run normally from the time that they had then.
        for a, clock in enumerate((120, 40, 120, 120, 120)):
            ticks = [tick for tick in self.clock(a, 209) if tick[0] > 110]
            self.assertEqual(ticks, [(120 + time, clock + time) for time in range(0, 90, 20)])

    def test_trouble_longer_than_65_seconds(self):
        seen, trace = self.play("Alone 65535 1 0 65535 0", "65500 0 send 1 A; 99900 0 send 1 B; 100000 0 send 1 C", trouble=100000)
        self.assertEqual(seen, ["65501 node 1 gets A from 0", "100001 node 1 gets C from 0"])
        self.assertEqual(trace[3:], ["65535  node 1 is cut off for 65535 ms", "99900  0 > 1  B  (lost)", "100000  all faults end", "100001  0 > 1  C"])

    def test_a_paused_program_gets_its_messages_when_trouble_ends(self):
        """At once and in order. A late message is still late."""
        seen, trace = self.play("Pause 30 1 0 9000 0; Late 50 2 1 20 60", nodes=3, trouble=110,
                                actions="40 0 send 1 A; 40 2 send 1 B; 60 2 send 1 C; 80 0 send 1 D; 100 0 send 1 E; 140 0 send 1 F")
        self.assertEqual(seen, ["110 node 1 gets A from 0", "110 node 1 gets B from 2", "110 node 1 gets D from 0", "110 node 1 gets E from 0",
                                "121 node 1 gets C from 2", "141 node 1 gets F from 0"])
        self.assertEqual(trace[6:8], ["  110  all faults end", "  110  0 > 1  A  (sent at 40)"])
        # A program that starts then gets those that come later.
        seen = self.play("Pause 0 1 0 9000 0", "40 0 send 1 A; 120 0 send 1 B", trouble=110)[0]
        self.assertEqual(seen, ["110 node 1 starts", "121 node 1 gets B from 0"])

    def test_no_power_cut_after_trouble(self):
        """The power would only fail after 99 operations. A disk error leaves a rename that isn't synced."""
        seen, _ = self.play("PowerCut 30 0 0 50 99; DiskError 30 0 0 0 5", "0 0 save old; 40 0 save new; 120 0 stop", trouble=110)
        self.assertEqual(seen, ["0 node 0 saved", "40 node 0 unsure 5", "170 node 0 starts", "170 node 0 has log=new"])
        # One that has happened still counts, but the computer is back at once.
        seen, _ = self.play("PowerCut 30 0 0 9000 5", "0 0 save old; 40 0 save new", trouble=110)
        self.assertEqual(seen, ["0 node 0 saved", "110 node 0 starts", "110 node 0 has log=old"])

    def test_messages_that_wait_go_before_those_that_arrive(self):
        """Node 0 sends A first, but B gets to node 1 before it. A arrives just when the pause ends."""
        seen, _ = self.play("Late 10 0 1 15 79; Pause 30 1 0 70 0", "20 0 send 1 A; 40 0 send 1 B; 99 0 send 1 C")
        self.assertEqual(seen, ["100 node 1 gets B from 0", "100 node 1 gets A from 0", "101 node 1 gets C from 0"])

    def test_messages_that_wait_have_arrived(self):
        """It doesn't matter for them if the node is cut off later."""
        seen, _ = self.play("Pause 30 1 0 70 0; Alone 90 1 0 50 0", "40 0 send 1 A; 100 0 send 1 B")
        self.assertEqual(seen, ["100 node 1 gets A from 0"])

    def test_messages_that_wait_are_lost_if_the_program_stops(self):
        """The next one starts in the same millisecond. It only gets C, which arrives just then, and what comes later."""
        for fault, plan, will, off, after in (
                ("; PowerCut 30 1 0 0 0", "", ["   30  node 1 will lose its power after 0 more operations and start again 0 ms later"],
                 ", the power is off", " after a power failure"),
                ("", "20 1 crash 0; ", [], "", "")):
            with self.subTest(fault=fault, plan=plan):
                seen, trace = self.play("Pause 30 1 0 100 0; Late 110 0 1 20 9" + fault, plan +
                                        "40 0 send 1 A; 60 0 send 1 B; 120 0 send 1 C; 130 1 send 0 X; 140 0 send 1 D; 140 1 send 0 E")
                self.assertEqual(seen, ["130 node 1 starts", "130 node 1 gets C from 0", "141 node 1 gets D from 0", "141 node 0 gets E from 1"])
                self.assertEqual(trace[2:], [
                    "   30  node 1 is paused for 100 ms",
                    *will,
                    "  110  messages from node 0 to node 1 take up to 9 ms longer for 20 ms",
                    "  130  that ends: messages from node 0 to node 1 take up to 9 ms longer for 20 ms",
                    f"  130  node 1 crashes before send{off}",
                    f"  130  node 1 starts{after}",
                    "  130  0 > 1  A  (lost, it waited for a program that stopped)",
                    "  130  0 > 1  B  (lost, it waited for a program that stopped)",
                    "  130  0 > 1  C",
                    "  141  0 > 1  D",
                    "  141  1 > 0  E",
                    "  210  all faults end",
                ])

    def test_messages_wait_in_order_through_two_pauses(self):
        """The end of trouble delivers them "in the same order". The end of the pauses should do so too."""
        for trouble, time in ((110, 110), (210, 150)):
            seen, _ = self.play("Pause 30 1 0 70 0; Pause 50 1 0 100 0", "40 0 send 1 A; 60 0 send 1 B", trouble=trouble)
            self.assertEqual(seen, [f"{time} node 1 gets {name} from 0" for name in "AB"])

    def test_no_message_gets_to_a_paused_program_while_its_node_is_alone(self):
        seen, _ = self.play("Late 10 0 1 20 40; Pause 30 1 0 100 0; Alone 30 1 0 50 0", "20 0 send 1 A; 100 0 send 1 B")
        self.assertEqual(seen, ["130 node 1 gets B from 0"])

    def test_faults_that_wait_for_a_start_keep_their_order(self):
        """The disk error at 60 ms is the new one. It is first in the list, but that shouldn't matter."""
        seen, _ = self.play("Crash 10 0 0 70 0; DiskError 60 0 0 0 0; DiskError 50 0 0 0 5", "20 0 send 1 A; 90 0 save A")
        self.assertEqual(seen, ["90 node 0 starts", "90 node 0 kept 5"])

    def test_a_program_that_goes_on_forever_in_one_event(self):
        """The limit is 100,000 operations, and they count from zero in each event. The clock was read once before."""
        seen, _ = self.play("", "40 0 loads 99998; 60 0 loads 99997; 60 0 save A")
        self.assertEqual(seen, ["60 node 0 saved"])
        run = self.start("", "40 0 loads 99998; 60 0 loads 99998; 60 0 save A")
        self.assertEqual((run.returncode, run.stderr), (2, "Slop runtime error: a program goes on forever in one event\n"))

    def test_a_failed_read_is_in_the_trace(self):
        """A file that is missing is no failure."""
        seen, trace = self.play("DiskError 30 0 0 0 0; Crash 70 0 0 0 0", "20 0 load; 40 0 load; 60 0 save A; 80 0 load")
        self.assertEqual(seen, ["20 node 0 can't load 2", "40 node 0 can't load 5", "60 node 0 saved", "80 node 0 can't load 5",
                                "80 node 0 starts", "80 node 0 has log=A"])
        self.assertEqual(trace[2:], ["   30  node 0 will have a disk error after 0 more file operations", "   40  node 0 can't read log: error 5",
                                     "   60  node 0 saves log", "   70  node 0 will crash after 0 more operations and start again 0 ms later",
                                     "   80  node 0 crashes before read log", "   80  node 0 starts", "  210  all faults end"])

    def test_a_check_cannot_reach_outside(self):
        outside = {
            "monotonic_ms": ("", "let n=monotonic_ms()", "clock"),
            "unix_seconds": ("", "let n=unix_seconds()", "clock"),
            "std/files.slop.load": ("use std.files.{Disk,load}\n", 'let text=load(Disk(""),"a")', "io"),
            "print_line": ("", 'print_line("x")', "io"),
            "env_value": ("", 'let home=env_value("HOME")', "env"),
            "std/process.slop.capture": ("use std.process.{capture}\n", 'let argv=Vec[Bytes]()\n  let report=capture(argv,"")', "io"),
            "": ("", "let n=1", ""),
        }

        def rejected(item):
            (call, (use, body, effect)), helper, bound = item
            folder = Path(tempfile.mkdtemp(dir=self.work))
            (folder / "helper.slop").write_text(f"{use}pub fn helper()->Unit = {{\n  {body}\n}}\n")
            (folder / "bad.slop").write_text(f"""{"use helper.{helper}" if helper else use}
use std.sim_net.{{Net,Setup,hunt}}
fn play(net:Net)->Bytes{" !{alloc,state}" * bound} = {{
  {"helper()" if helper else body}
  ""
}}
fn main()->Unit = {{
  let found=hunt(Setup(1,0,9,9),1,9,play)
  print_line(found.wrong)
}}
""")
            run = subprocess.run([SLOPC, "--no-verify", "--root", folder, "--std-root", ROOT / "std", "--file", folder / "bad.slop"],
                                 capture_output=True, text=True)
            path = " -> ".join(["bad.slop.play", *["helper.slop.helper"] * helper, call])
            message = f"callback exceeds effect bound {effect}"
            if bound:
                extra = {"std/files.slop.load": ",fs", "std/process.slop.capture": ",clock,process"}.get(call, "")
                message = f"missing effect {effect}. Write !{{alloc,state,{effect}{extra}}} after the result type of play instead of !{{alloc,state}}"
            return run.returncode, run.stderr, f"{message} ({path})\n"

        items = [(item, helper, bound) for item in outside.items() for helper in (False, True) for bound in (False, True)]
        with ThreadPoolExecutor(4) as pool:
            for (item, helper, bound), (code, error, message) in zip(items, pool.map(rejected, items)):
                with self.subTest(item[0], helper=helper, bound=bound):
                    if item[0]:
                        self.assertEqual((code, error[-len(message):]), (1, message))
                    else:
                        self.assertEqual((code, error), (0, ""))

    def test_a_seed_always_gives_the_same_run(self):
        first, again = (self.run_checks("each", "fine", 1, 40).stdout for _ in range(2))
        self.assertEqual(first, again)
        reports = first.split("---\n")[:-1]
        self.assertEqual(len(set(reports)), 40)
        # One process can also run a seed after others.
        self.assertEqual(self.run_checks("each", "fine", 40, 1).stdout, reports[-1] + "---\n")
        self.assertTrue(all("all faults end" in report for report in reports))

    def test_faults_do_not_change_other_messages(self):
        actions = "; ".join(f"{time} {a} send {b} {time}" for time in range(20, 200, 20) for a in range(3) for b in range(3) if a != b)
        faults = {"Late 30 0 1 100 90": {"01"}, "Crash 30 2 0 60 3": {"02", "20", "12", "21"},
                  "Cut 30 1 2 100 50": {"12"}, "Twice 40 1 0 60 80": {"10"}}

        def arrivals(faults):
            lines = self.play("; ".join(faults), actions, seed=7, nodes=3)[1]
            found = [re.fullmatch(r"( *\d+)  (\d) > (\d)  (\d+)(  \(sent at \d+\))?", line) for line in lines]
            return {(match[2] + match[3], match[4], match[1]) for match in found if match}

        everything = arrivals(faults)
        for left_out, pairs in faults.items():
            with self.subTest(left_out):
                rest = arrivals([fault for fault in faults if fault != left_out])
                self.assertNotEqual(everything, rest)
                self.assertEqual({key for key in everything if key[0] not in pairs}, {key for key in rest if key[0] not in pairs})
                if left_out.startswith("Cut"):
                    self.assertLess(everything, rest)

    def random_faults(self, setup, first, seeds):
        """The kind and the numbers of each fault, one list for each seed"""
        texts = self.run_checks("faults", "fine", first, seeds, setup=setup).stdout.split("---\n")[:-1]
        self.assertEqual(len(texts), seeds)
        lists = [[re.findall(r"\w+", fault)[1:] for fault in self.read(text)[2]] for text in texts]
        return [[(what, *map(int, numbers)) for what, *numbers in faults] for faults in lists]

    def test_random_faults(self):
        lists = self.random_faults("3 1 3000 1000", 0, 301)
        self.assertEqual(lists[0], [])
        self.assertTrue(all(1 <= len(faults) <= 40 for faults in lists[1:]))
        self.assertEqual(len({what for faults in lists for what, *_ in faults}), 12)
        for fault in sum(lists, []):
            what, at, node, to, span, more = fault
            # Node 3 is a client, so only its messages can have trouble.
            self.assertTrue(node < 3 and to == 0 or what in ("Cut", "Late", "Twice") and node < 4 and to < 4, fault)
        # They come in order. Even if there are only a few, they are often close together.
        gaps = [[later[1] - fault[1] for fault, later in zip(faults, faults[1:])] for faults in lists]
        self.assertGreaterEqual(min(map(min, filter(None, gaps))), 0)
        few = sum(filter(lambda gaps: len(gaps) < 6, gaps), [])
        self.assertGreater(sum(gap < 200 for gap in few), len(few) / 2)

    def test_random_faults_begin_during_trouble(self):
        """If it is longer than 65 seconds, they are spread over the first 65."""
        for trouble in (1, 300, 65535, 65536, 65537, 600000):
            with self.subTest(trouble=trouble):
                end = min(trouble, 65536)
                times = [at for faults in self.random_faults(f"3 1 {trouble} 1000", 1, 300) for _, at, *_ in faults]
                self.assertLess(max(times), end)
                for tenth in range(10):
                    share = sum(tenth * end <= 10 * time < (tenth + 1) * end for time in times) / len(times)
                    self.assertTrue(trouble == 1 or 0.05 < share < 0.2, (tenth, share))

    def test_hunt_and_shrink_keep_just_what_matters(self):
        """Without the crash and the jump there is another failure or none at all."""
        self.assertEqual(self.read(self.run_checks("show", "one_or_both", faults=FOUR).stdout.partition("\n")[2])[0], "both: at 120")
        backwards = "; ".join(FOUR.split("; ")[::-1])
        for what, check, seed, count, given in (
                ("shrink", "both", 0, 0, FOUR), ("shrink", "one_or_both", 0, 0, FOUR), ("shrink", "both", 9, 0, FOUR),
                ("shrink", "both", 0, 0, backwards),
                ("hunt", "both", 1, 2000, ""), ("hunt", "both", 1, 2**64 - 1, ""), ("hunt", "both", 2**64 - 3000, 2000, "")):
            with self.subTest(what, check=check, seed=seed, count=count, given=given):
                tries, report = self.find(what, check, seed, count, faults=given)
                wrong, first, faults, end, _ = self.read(report)
                self.assertEqual((wrong, faults, end), (
                    "both: at 20", ["Fault(Crash,0,0,0,0,0)", "Fault(Forward,1,1,0,0,5000)"], "Setup(2,0,300,100),0"))
                self.assertTrue(first == seed if what == "shrink" else seed <= first < seed + 2000, first)
                # It never tries the same list again.
                self.assertLess(tries, 45 if what == "shrink" else 100)

    def test_faults_that_depend_on_each_other_move_together(self):
        found = self.read(self.find("shrink", "twins", faults="Crash 100 0 0 0 0; Crash 100 1 0 0 0; Pause 180 0 0 20 0")[1])
        self.assertEqual((found[0], found[2]), ("twins: at 20", ["Fault(Crash,0,0,0,0,0)", "Fault(Crash,0,1,0,0,0)"]))

    def test_shrink_more_finds_a_seed_that_needs_fewer_faults(self):
        """With seed 0, a message takes 1 ms, so it needs a fault that makes it late."""
        crash, late, drift = "Crash 100 0 0 30 0", "Late 90 0 0 100 6", "Drift 20 1 0 200 103"
        faults = "; ".join((late, crash, drift))
        both = ["Fault(Late,0,0,1,21,6)", "Fault(Crash,0,0,0,0,0)"]
        self.assertCountEqual(self.read(self.find("shrink", "exact", faults=faults, setup="3 0 300 100")[1])[2], both)
        # The first seed with which the crash is enough
        wrong = ["", *(self.run_checks("show", "exact", seed, faults=crash, setup="3 0 300 100").stdout.split("\n")[1]
                       for seed in range(1, 100))]
        enough = next(seed for seed, text in enumerate(wrong) if text.startswith("exact"))
        self.assertIn("other: 3 ms", wrong[:enough])
        for what, count, simplest in (("more", 200, ["Fault(Crash,0,0,0,0,0)"]), ("more", enough, ["Fault(Crash,0,0,0,0,0)"]),
                                      ("more_late", 200, ["Fault(Crash,50,0,0,0,0)"]), ("more", 0, both), ("more", enough - 1, both)):
            with self.subTest(what, count=count):
                tries, report = self.find(what, "exact", 0, count, faults=faults, setup="3 0 300 100")
                wrong, first, found, end, trace = self.read(report)
                self.assertRegex(wrong, r"^exact: at \d+$")
                self.assertEqual(first, 0)
                self.assertCountEqual(found, simplest)
                self.assertEqual(end == "Setup(3,0,300,100),0", len(found) == 2)
                self.assertTrue(trace.endswith(f"  {wrong}\n"), trace)
                self.assertLess(tries, 3 * count + 150)
        # Without the jump of a clock there is only another failure.
        wrong, first, found, *_ = self.read(self.find("more", "one_or_both", 9, 200, faults=FOUR)[1])
        self.assertRegex(wrong, r"^both: at \d+$")
        self.assertEqual((first, found), (9, ["Fault(Crash,0,0,0,0,0)", "Fault(Forward,1,1,0,0,5000)"]))
        # A run that went well has nothing to make simpler.
        for faults in ("", crash):
            tries, report = self.find("more", "fine", 5, 100, faults=faults)
            self.assertEqual(report, "nothing went wrong in 1 run\n")

    def test_one_link_is_simpler_than_a_whole_node(self):
        for fault, check, wrong, simplest in (
                ("Alone 100 0 0 150 0", "one_link", "silence: at 101", "Fault(Cut,0,0,2,81,0)"),
                ("Alone 100 2 0 150 0", "one_link", "silence: at 101", "Fault(Cut,0,0,2,81,0)"),
                ("Cut 100 0 0 150 30", "one_link", "silence: at 101", "Fault(Cut,0,0,2,81,0)"),
                ("Late 100 0 0 50 60", "one_link", "late: 20", "Fault(Late,0,0,2,21,50)"),
                ("Twice 100 0 0 50 30", "one_link", "twice: 20", "Fault(Twice,0,0,2,21,0)"),
                # Only this one needs all messages from node 0, but not those to it.
                ("Alone 100 0 0 150 0", "two_links", "silence: at 101", "Fault(Cut,0,0,0,101,0)")):
            with self.subTest(fault, check=check):
                found = self.read(self.find("shrink", check, faults=fault, setup="3 0 300 100")[1])
                self.assertEqual((found[0], found[2]), (wrong, [simplest]))
        for seed in range(1, 201, 25):
            with self.subTest(seed=seed):
                _, first, faults, *_ = self.read(self.find("hunt", "one_link", seed, 200, setup="3 0 300 100")[1])
                self.assertTrue(first >= seed and faults)
                for fault in faults:
                    self.assertNotRegex(fault, r"Alone|(Cut|Late|Twice),\d+,(\d),\2,")

    def test_the_code_in_a_report_compiles(self):
        """Put it into the main of a program. That one prints the same report."""
        kinds = {
            "Crash 5 0 0 10 1": "node 0 will crash after 1 more operation and start again 10 ms later",
            "PowerCut 10 1 0 20 2": "node 1 will lose its power after 2 more operations and start again 20 ms later",
            "DiskError 15 0 0 0 1": "node 0 will have a disk error after 1 more file operation",
            "DiskFull 20 1 0 0 40": "node 1 will have a full disk after 40 more file operations",
            "Pause 25 0 0 30 0": "node 0 is paused for 30 ms",
            "Drift 30 1 0 40 5000": "node 1 has a clock that runs at 1000% of its speed for 40 ms",
            "Forward 35 0 0 0 5": "node 0 has a clock that jumps ahead by 5 ms",
            "Back 40 1 0 0 65535": "node 1 has a clock that jumps back by 65535 ms",
            "Alone 45 0 0 50 0": "node 0 is cut off for 50 ms",
            "Cut 50 1 0 60 0": "messages from node 1 to node 0 get lost for 60 ms",
            "Cut 50 1 1 60 10": "messages from node 1 get lost, except 10% for 60 ms",
            "Cut 50 1 0 60 100": "messages from node 1 to node 0 all arrive for 60 ms",
            "Late 55 0 0 70 7": "messages from node 0 take up to 7 ms longer for 70 ms",
            "Twice 60 0 1 65535 1": "messages from node 0 to node 1 come again up to 1 ms later for 65535 ms",
        }
        reports = {"both": self.find("hunt", "both", 2**64 - 3000, 2000)[1],
                   "fine": self.find("show", "fine", 2**64 - 1, faults="; ".join(kinds))[1]}
        _, first, _, end, _ = self.read(reports["fine"])
        self.assertEqual((first, end), (None, "Setup(2,0,300,100),18446744073709551615"))
        self.assertEqual(reports["fine"].split("\n\n")[1].splitlines()[1:-1], [
            f"faults.push(Fault({fault.replace(' ', ',')})) // at {fault.split()[1]} ms, {words}" for fault, words in kinds.items()])
        for check, report in reports.items():
            code = "\n".join("  " + line for line in report.split("\n\n")[1].splitlines())
            (self.work / f"pasted_{check}.slop").write_text(PASTED.replace("CHECK", check).replace("CODE", code))
        with ThreadPoolExecutor(2) as pool:
            programs = list(pool.map(self.build, [f"pasted_{check}" for check in reports]))
        for program, (check, report) in zip(programs, reports.items()):
            with self.subTest(check):
                run = subprocess.run([program], capture_output=True, text=True, timeout=60)
                self.assertEqual((run.returncode, run.stderr), (0, ""))
                # This run is no longer a simpler form of another one.
                self.assertEqual(run.stdout, report if check == "fine" else re.sub(r"seen with seed \d+", "seen with seed 0", report))
                self.assertIn("  300  all faults end\n" if check == "fine" else "both: at 20\n", run.stdout)

    def test_a_long_trace_loses_its_middle(self):
        for count in (200, 201, 450):
            with self.subTest(count=count):
                lines = [f"{line}\n" for line in range(1, count + 1)]
                if count > 200:
                    lines[80:-120] = [f"  ... {count - 200} lines left out\n"]
                self.assertEqual(self.read(self.run_checks("long", "fine", 1, count).stdout)[4], "".join(lines))

    def test_odd_failure_texts(self):
        """A text can be empty before its colon, and its control characters don't get into the report."""
        for what, seed in (("shrink", 0), ("hunt", 1)):
            with self.subTest(what):
                wrong, _, faults, _, trace = self.read(self.find(what, "colon", seed, 2000, faults=FOUR)[1])
                self.assertEqual((wrong, faults), (": at 20", ["Fault(Crash,0,0,0,0,0)"]))
                self.assertTrue(trace.endswith("   20  : at 20\n"), trace)
        text = " " * 33 + "seed 5 ü let mut faults=Vec[Fault]() : 1"
        wrong, _, faults, _, trace = self.read(self.find("hunt", "dirty", 1, 1)[1])
        # Only a remark can have several lines.
        lines = [" " * 10, " " * 22 + "seed 5", "ü", "let mut faults=Vec[Fault]()", ": 1", text]
        self.assertEqual((wrong, faults, trace), (text, [], "".join(f"    0  {line}\n" for line in lines)))

    def test_a_remark_with_several_lines(self):
        """Each one gets the time, also an empty one, but the last line break doesn't start another."""
        wrong, *_, trace = self.read(self.run_checks("show", "lines").stdout.partition("\n")[2])
        self.assertEqual(wrong, "five six")
        self.assertEqual(trace.splitlines()[:6], ["    0", "    0  one", "    0    two", "    0", "    0  three", "    0  four"])

    def test_hunt_finds_the_lowest_seed(self):
        """Also when some of the seeds stop the program"""
        wrong = [self.read(report)[0] for report in self.run_checks("each", "two_ways", 1, 60).stdout.split("---\n")[:-1]]
        self.assertEqual(set(wrong), {"nothing went wrong", "a second start", "a runtime error"})
        for first in range(1, 41, 4):
            with self.subTest(first=first):
                lowest = next(seed for seed in range(first, 61) if wrong[seed - 1] != "nothing went wrong")
                found = self.read(self.find("hunt", "two_ways", first, 61 - first)[1])
                self.assertEqual(found[:2], (wrong[lowest - 1], lowest))

    def test_hunt_with_some_faults(self):
        """Without jumps, no clock goes back. The hunt finds the first seed that fails with the other faults."""
        self.assertEqual(self.find("hunt_some", "both", 1, 2000), (2000, "nothing went wrong in 2000 runs\n"))
        wrong = [self.read(report)[0] for report in self.run_checks("each_some", "two_ways", 1, 60).stdout.split("---\n")[:-1]]
        self.assertEqual(set(wrong), {"nothing went wrong", "a second start"})
        for first in range(1, 41, 4):
            with self.subTest(first=first):
                lowest = next(seed for seed in range(first, 61) if wrong[seed - 1] != "nothing went wrong")
                self.assertEqual(self.read(self.find("hunt_some", "two_ways", first, 61 - first)[1])[:2], ("a second start", lowest))
        # It also looks for the seed of a runtime error with these faults only.
        self.assertEqual(self.read(self.find("hunt_some", "stubborn", 1, 5)[1])[0], "a runtime error")

    def test_hunt_reports_only_faults_that_it_may_use(self):
        """Simpler ones would break a correct program too. So once the bug is fixed, the run in the report is a test that passes."""
        for keep, check, fixed, wrong, simplest in (
                ("crashes", "forgets", "remembers", "a node forgets: node 1", "Crash 0 1 0 0 0"),
                ("power_cuts", "forgets", "remembers", "a node forgets: node 1", "PowerCut 1 1 0 0 0"),
                ("small_drifts", "too_soon", "soon_enough", "two owners: at 119", "Drift 0 0 0 51 90")):
            with self.subTest(keep):
                found = self.read(self.find("hunt_" + keep, check, 1, 2000)[1])
                self.assertEqual((found[0], found[2]), (wrong, [f"Fault({simplest.replace(' ', ',')})"]))
                seed = found[3].split(",")[-1]
                self.assertEqual(self.read(self.find("show", check, seed, faults=simplest)[1])[0], wrong)
                self.assertEqual(self.read(self.find("show", fixed, seed, faults=simplest)[1])[0], "nothing went wrong")
                self.assertEqual(self.find("hunt_" + keep, fixed, 1, 2000), (2000, "nothing went wrong in 2000 runs\n"))

    def test_hunt_without_a_failure(self):
        for seeds, runs in ((2500, "2500 runs"), (1, "1 run")):
            run = self.run_checks("hunt", "fine", 5, seeds)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (0, f"{seeds}\nnothing went wrong in {runs}\n", ""))

    def test_large_seeds(self):
        for seed in (2**32 - 1, 2**32, 10**18 + 1, 2**64 - 10):
            with self.subTest(seed=seed):
                self.assertEqual(self.read(self.find("hunt", "wrong_clock", seed, 5)[1]),
                                 ("a clock is wrong", seed, [], f"Setup(2,0,300,100),{seed}", "    0  a clock is wrong\n"))

    def test_a_hunt_up_to_the_last_seed(self):
        last = 2**64 - 1
        for first, seeds in ((last - 4, 5), (last - 2999, 3000), (last, 1), (last, 0), (0, 0)):
            with self.subTest(first=first, seeds=seeds):
                self.assertEqual(self.find("hunt", "fine", first, seeds), (seeds, f"nothing went wrong in {seeds} run{'s' * (seeds != 1)}\n"))
        for first, seeds in ((last - 4, 6), (last - 2999, 3001), (last, 2), (2, last)):
            with self.subTest(first=first, seeds=seeds):
                run = self.run_checks("hunt", "fine", first, seeds)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, "", "Slop runtime error: there are no seeds after 2^64-1\n"))
        # The very last seed can be the one that fails.
        self.assertEqual(self.read(self.find("hunt", "wrong_clock", last, 1)[1])[:2], ("a clock is wrong", last))

    def test_a_runtime_error_ends_the_trace_at_its_event(self):
        trace = ["    0  node 0 starts", "    0  node 1 starts", "   21  0 > 1  number 1",
                 "   25  node 1 has a clock that runs at 300% of its speed for 70 ms", "   41  0 > 1  number 2",
                 "   50  node 0 will lose its power after 1 more operation and start again 30 ms later", "   61  0 > 1  number 3"]
        down = ["   80  node 0 crashes before send, the power is off", "   90  messages from node 1 to node 0 take up to 5 ms longer for 50 ms",
                "   95  that ends: node 1 has a clock that runs at 300% of its speed for 70 ms",
                "  101  node 1 has a clock that jumps ahead by 7000 ms", "  110  node 0 starts after a power failure"]
        for name, lines in (("message", trace), ("tick", [*trace, "   64  node 1 ticks"]), ("start", [*trace, *down])):
            with self.subTest(name):
                run = self.run_checks("show", name, faults=FOUR)
                self.assertEqual((run.returncode, run.stderr), (2, "Slop runtime error: this event breaks it\n"))
                self.assertEqual(run.stdout, "1\n" + SHOWN + "\n".join([*lines, "       a runtime error\n"]))

    def test_an_assert_after_the_last_event(self):
        """The trace ends where the event comes that makes the difference. A run that ends after one tick also fails, but that
        is another reason. There is no trace if the assert always fails."""
        messages = [f"{20 * i + 1:5}  0 > 1  number {i}" for i in range(1, 9)]
        for name, message, trace in (
                ("the_sum", "the sum is wrong", ["    0  node 0 starts", "    0  node 1 starts", *messages, "  180  node 0 ticks"]),
                ("the_end", "the end breaks it", ["       there is no trace, because the test stops with a runtime error while it writes one"])):
            with self.subTest(name):
                run = self.run_checks("show", name)
                self.assertEqual((run.returncode, run.stderr), (2, f"Slop runtime error: {message}\n"))
                self.assertEqual(self.read(run.stdout.partition("\n")[2])[4], "\n".join([*trace, "       a runtime error\n"]))

    def test_a_program_or_a_check_without_an_end(self):
        for name, message in (("flood", "there are 100,000 messages on their way"),
                              ("endless", "the run is over, but the test goes on")):
            with self.subTest(name):
                run = self.run_checks("show", name)
                self.assertEqual((run.returncode, run.stderr), (2, f"Slop runtime error: {message}\n"))
                self.assertTrue(run.stdout.startswith("1\na runtime error\n") and run.stdout.endswith("       a runtime error\n"), run.stdout)
                self.assertEqual(self.read(self.find("hunt", name, 1, 5)[1])[:3], ("a runtime error", 1, []))
        # This program tries to save again and again, and nothing gets better on a full disk until it starts again.
        found = self.read(self.find("hunt", "stubborn", 1, 5)[1])
        self.assertEqual((found[0], found[2]), ("a runtime error", ["Fault(DiskFull,0,0,0,0,0)"]))
        self.assertTrue(found[4].endswith("   20  node 0 ticks\n       a runtime error\n"), found[4])
        # Time stands still during an event, so this one never sees its clock move.
        self.assertEqual(self.read(self.find("hunt", "waiting", 1, 5)[1])[:3], ("a runtime error", 1, []))
        self.assertEqual(self.run_checks("show", "waiting").stderr, "Slop runtime error: a program goes on forever in one event\n")


if __name__ == "__main__":
    unittest.main()
