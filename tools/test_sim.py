"""std.sim against a real disk, planted crash bugs and the job runner that has to survive both."""

from concurrent.futures import ThreadPoolExecutor
import errno
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).absolute()
RUNNER, TEST = "examples/jobs/run.slop", "examples/jobs_test.slop"

# Count the steps of replace_durable in an otherwise real program. Stop the process before one of them
# or make it fail. A short first write puts half of the data on the disk, as std.sim does.
COUNT = rb'''
#define SLOP_DURABLE_H
#include "system.h"
#undef SLOP_DURABLE_H
static int count_step(void) {
    static int steps;
    const char *stop=getenv("STOP"), *fail=getenv("FAIL"), *code=getenv("CODE");
    ++steps;
    if (stop && atoi(stop)==steps) _exit(80);
    if (fail && atoi(fail)==steps) { errno=atoi(code); return 1; }
    return 0;
}
static int count_temp(int dir, const char *leaf, const char *prefix, char tmp[32]) {
    return count_step() ? -1 : slop_record_temp(dir,leaf,prefix,tmp);
}
static ssize_t count_write(int fd, const void *data, size_t len) {
    static size_t left;
    size_t now=left ? left : len/2 ? len/2 : len;
    left=left ? 0 : len-now;
    return count_step() ? -1 : write(fd,data,now);
}
static int count_sync(int fd) { return count_step() ? -1 : fsync(fd); }
static int count_rename(int a, const char *from, int b, const char *to) {
    return count_step() ? -1 : renameat(a,from,b,to);
}
static int count_unlink(int dir, const char *name, int flags) {
    return count_step() ? -1 : unlinkat(dir,name,flags);
}
#define slop_record_temp count_temp
#define write count_write
#define fsync count_sync
#define renameat count_rename
#define unlinkat count_unlink
#include "durable.h"
#undef slop_record_temp
#undef write
#undef fsync
#undef renameat
#undef unlinkat
'''

REPLY = """
fn tell(reply:Result[Unit,ReplaceError])->Unit = match reply {
  Ok => print_line("saved"),
  Err(problem) => match problem {
    NotReplaced(e) => print_line(join_bytes("kept ",number_text(e.code))),
    DurabilityUnknown(e) => print_line(join_bytes("unsure ",number_text(e.code)))
  }
}
"""
REAL = "use std.fs.{ReplaceError}\nuse std.files.{Disk,save}\n" + REPLY + """
fn main()->Unit = tell(save(Disk(""),"job",arg(0)))
"""
# Print the reply unless there was a crash, then what a restarted program finds.
SIMULATED = "use std.fs.{ReplaceError}\nuse std.sim.{sim,crash_after,crashed,fail_after,restart,files,load_sim,save_sim}\n" + REPLY + """
fn main()->Unit = {
  let s=sim(0)
  if arg(0)!="none" { tell(save_sim(s,"job",arg(0))) }
  if arg(1)=="STOP" { crash_after(s,parse_num(arg(2))-1) }
  if arg(1)=="FAIL" { fail_after(s,parse_num(arg(2))-1,parse_num(arg(3))) }
  let reply=save_sim(s,"job",arg(4))
  if crashed(s) { print_line("crash") } else { tell(reply) }
  restart(s)
  let names=files(s)
  for i in 0..names.len {
    match load_sim(s,names[i]) {
      Ok(text) => print_line(join_bytes(if names[i]=="job" then "job " else "left ",text)),
      Err(e) => print_line("no file")
    }
  }
}
"""

RANDOM = """use std.parse.{try_parse_num}
use std.sim.{sim,pick}
fn main()->Unit = {
  for i in 0..argc() {
    match try_parse_num[u64](arg(i)) {
      Ok(seed) => {
        let s=sim(seed)
        for j in 0..5 { print_num(pick(s,1000003)) }
      },
      Err(reason) => err_line(reason)
    }
  }
}
"""

TWICE = """use examples.jobs.run.{Job,run_jobs}
use std.lines.{next_line}
use std.sim.{sim,crash_after,restart,work,times,now,load_sim,save_sim}

fn main(in src:[u8])->Unit = {
  let mut list=Vec[Job]()
  let mut rest=src
  while rest.len>0 decreases rest.len {
    let line=next_line(mut rest)
    list.push(Job(line,!starts_with(line,0,"once ")))
  }
  let s=sim(0)
  crash_after(s,parse_num(arg(0)))
  for i in 0..2 {
    match run_jobs(s,"record",list,now,work,load_sim,save_sim) {
      Ok(bad) => (),
      Err(e) => ()
    }
    restart(s)
  }
  for i in 0..list.len { print_num(times(s,list[i].name)) }
  match load_sim(s,"record") {
    Ok(text) => print_bytes(text),
    Err(e) => print_line("no record")
  }
}
"""

# Put a record on the disk, run two jobs and print what happened.
EDITED = """use examples.jobs.run.{Job,run_jobs}
use std.sim.{sim,place,peek,work,times,now,load_sim,save_sim}

fn main()->Unit = {
  let s=sim(0)
  place(s,"record",arg(0))
  let mut list=Vec[Job]()
  list.push(Job("make",true))
  list.push(Job(arg(1),false))
  match run_jobs(s,"record",list,now,work,load_sim,save_sim) {
    Ok(bad) => print_num(bad),
    Err(e) => print_line("stopped")
  }
  print_num(times(s,"make"))
  print_num(times(s,arg(1)))
  print_bytes(peek(s,"record"))
}
"""

FACTS = """use std.fs.{ReplaceError}
use std.sim.{Sim,sim,crash_after,will_crash,crashed,fail_after,restart,cut_power,lose_power,calm,files,fill_after,steps,pick,place,peek,peek_safe,work,times,now,wait,set_clock,trace,load_sim,save_sim,overwrite_sim,move_sim,remove_sim}

fn put(s:Sim,path data:Bytes)->Unit = match save_sim(s,path,data) {
  Ok => print_line("saved"),
  Err(e) => print_line("not saved")
}

fn ask(s:Sim)->Unit = print_line(if will_crash(s) then "yes" else "no")

fn show(s:Sim)->Unit = {
  let all=files(s)
  for i in 0..all.len { print_line(join_bytes(all[i],join_bytes(" ",peek(s,all[i])))) }
}

// One of six names in three folders
fn any_name(choice:Sim)->Bytes = join_bytes(number_text(pick(choice,3)),if pick(choice,2)==0 then "/a" else "/b")

fn name(i:usize)->Bytes = join_bytes(number_text(i/2),if i%2==0 then "/a" else "/b")

// Change something at random. Two computers with the same seed go the same way.
fn change(s:Sim,choice:Sim,step:usize)->Unit = {
  let kind=pick(choice,9)
  let path=any_name(choice)
  let text=join_bytes("text ",number_text(step))
  let more=pick(choice,12)
  if kind<3 {
    let reply=save_sim(s,path,text)
  } else if kind==3 {
    let reply=overwrite_sim(s,path,text)
  } else if kind==4 {
    let code=move_sim(s,path,any_name(choice))
  } else if kind==5 {
    let code=remove_sim(s,path)
  } else if kind==6 {
    place(s,path,text)
  } else if kind==7 {
    crash_after(s,more)
  } else if step%2==0 { fail_after(s,more,5) } else { fill_after(s,more) }
  if pick(choice,if crashed(s) then 2 else 20)==0 { restart(s) }
}

fn put_safe(s:Sim,path:Bytes)->Unit = {
  match save_sim(s,path,"safe") {
    Ok => (),
    Err(e) => print_line("not saved")
  }
}

// Do both computers have the same files?
fn alike(s t:Sim)->Bool = {
  for i in 0..6 { if peek(s,name(i))!=peek(t,name(i)) { return false } }
  let all=files(s)
  let others=files(t)
  if all.len!=others.len { return false }
  for i in 0..all.len { if all[i]!=others[i] || peek(s,all[i])!=peek(t,all[i]) { return false } }
  true
}

fn main()->Unit = {
  let s=sim(0)
  let fact=arg(0)
  if fact=="folders" {
    // Only the folder of the second file gets synced.
    fail_after(s,4,5)
    put(s,"a/x","1")
    put(s,"b/y","2")
    cut_power(s)
    print_line(peek(s,"a/x"))
    print_line(peek(s,"b/y"))
  } else if fact=="one folder" {
    fail_after(s,4,5)
    put(s,"a/x","1")
    put(s,"a/y","2")
    cut_power(s)
    print_line(peek(s,"a/x"))
    print_line(peek(s,"a/y"))
  } else if fact=="names" {
    place(s,".slop-1.tmp","precious")
    place(s,".slop-2.tmp","precious")
    fail_after(s,1,28)
    put(s,"other","x")
    put(s,"other","x")
    let all=files(s)
    for i in 0..all.len { print_line(all[i]) }
  } else if fact=="clock" {
    crash_after(s,0)
    let gone=work(s,"work")
    let end=now(s)+60
    for i in 0..usize_max() {
      if now(s)>=end { break }
      wait(s,1)
    }
    restart(s)
    print_num(now(s))
    set_clock(s,5)
    wait(s,2)
    print_num(now(s))
    print_num(times(s,"work"))
    // The test can move the clock while the program is down.
    crash_after(s,0)
    let gone_again=work(s,"work")
    set_clock(s,100)
    wait(s,50)
    restart(s)
    print_num(now(s))
  } else if fact=="will it crash" {
    // The crash itself, a restart and the end of all trouble remove the plan.
    ask(s)
    crash_after(s,1)
    ask(s)
    for i in 0..2 {
      let done=work(s,"work")
      ask(s)
    }
    restart(s)
    ask(s)
    for i in 0..2 {
      crash_after(s,usize_max())
      ask(s)
      if i==0 { restart(s) } else { calm(s) }
      ask(s)
    }
  } else if fact=="forever" {
    crash_after(s,0)
    for i in 0..usize_max() { put(s,"a","b") }
  } else if fact=="placed" {
    // Only the placed file is safe. A lost change to its name can't replace it.
    fail_after(s,4,5)
    put(s,"a","1")
    fail_after(s,4,5)
    put(s,"b","2")
    place(s,"b","3")
    cut_power(s)
    print_line(peek(s,"a"))
    print_line(peek(s,"b"))
  } else if fact=="moved" {
    // A move or a removal is only safe once something syncs the folder.
    place(s,"new/a","1")
    place(s,"a","0")
    place(s,"b","2")
    print_num(move_sim(s,"new/a","a"))
    print_num(remove_sim(s,"b"))
    print_num(remove_sim(s,"b"))
    print_num(move_sim(s,"b","a"))
    print_num(move_sim(s,"a","a"))
    print_line(join_bytes(peek(s,"a"),peek(s,"b")))
    cut_power(s)
    print_line(join_bytes(peek(s,"new/a"),join_bytes(peek(s,"a"),peek(s,"b"))))
    print_num(move_sim(s,"new/a","a"))
    put(s,"c","3")
    cut_power(s)
    let all=files(s)
    for i in 0..all.len { print_line(join_bytes(all[i],peek(s,all[i]))) }
  } else if fact=="moved to another folder" {
    // The move is one step for the disk. A sync of the old folder keeps the new name too.
    place(s,"new/a","1")
    print_num(move_sim(s,"new/a","a"))
    put(s,"new/b","2")
    cut_power(s)
    let all=files(s)
    for i in 0..all.len { print_line(join_bytes(all[i],peek(s,all[i]))) }
  } else if fact=="moved in turn" {
    // Syncing one folder keeps the second move, so it keeps the first one too.
    place(s,"log/new","old")
    place(s,"next","new")
    print_num(move_sim(s,"log/new","log/old"))
    print_num(move_sim(s,"next","log/new"))
    put(s,"list","1")
    cut_power(s)
    show(s)
  } else if fact=="moved twice" {
    // The file must not keep both of its last names. The later move into tmp is not safe.
    place(s,"tmp/a","1")
    place(s,"tmp/b","2")
    print_num(move_sim(s,"tmp/a","new/a"))
    print_num(move_sim(s,"new/a","cur/a"))
    print_num(move_sim(s,"tmp/b","tmp/a"))
    put(s,"cur/list","3")
    cut_power(s)
    show(s)
  } else if fact=="moved back" {
    // Saving a file in b keeps the first move. Saving one in c doesn't keep the second.
    place(s,"a/x","1")
    print_num(move_sim(s,"a/x","b/x"))
    put(s,"b/list","2")
    print_num(move_sim(s,"b/x","a/x"))
    put(s,"c/list","3")
    cut_power(s)
    show(s)
  } else if fact=="taken" {
    // The program takes a file, and then the next one arrives under the same name.
    place(s,"inbox","1")
    print_num(move_sim(s,"inbox","work"))
    place(s,"inbox","2")
    cut_power(s)
    show(s)
  } else if fact=="one name each" {
    // Move files between folders and stop at any point. No file is lost or gets a second name.
    let mut bad=0
    for seed in 0..3001 {
      scratch {
        let t=sim(u64(seed))
        let choice=sim(u64(seed)+1)
        let mut placed=0
        for i in 0..15 {
          let name=any_name(choice)
          let kind=pick(choice,5)
          if kind==0 {
            match save_sim(t,join_bytes(name[0..2],"list"),"-") {
              Ok => (),
              Err(e) => ()
            }
          } else if peek(t,name)=="" {
            if kind==1 {
              placed=placed+1
              place(t,name,number_text(placed))
            } else { let code=move_sim(t,any_name(choice),name) }
          }
          if pick(choice,8)==0 {
            restart(t)
            crash_after(t,pick(choice,20))
          }
        }
        if pick(choice,2)==0 { cut_power(t) } else { restart(t) }
        let all=files(t)
        for number in 1..placed+1 {
          let mut found=0
          for i in 0..all.len { if peek(t,all[i])==number_text(number) { found=found+1 } }
          if found!=1 { bad=bad+1 }
        }
      }
    }
    print_num(bad)
  } else if fact=="named like a new file" {
    // The new file needs a name other than the one that it replaces in the end.
    crash_after(s,2)
    put(s,".slop-0.tmp","text")
    restart(s)
    show(s)
  } else if fact=="full disk and names" {
    // Neither the name of a file nor the way to create it matters on a full disk.
    place(s,"missing report","1")
    place(s,"report","2")
    fill_after(s,0)
    print_num(move_sim(s,"report","a"))
    print_num(move_sim(s,"missing report","b"))
    put(s,"c","")
    match overwrite_sim(s,"d","") {
      Ok => print_line("saved"),
      Err(e) => print_line("not saved")
    }
    match overwrite_sim(s,"report","") {
      Ok => print_line("saved"),
      Err(e) => print_line("not saved")
    }
    show(s)
  } else if fact=="full at any step" {
    // Every step of a save needs space, apart from the removal of the new file.
    for i in 0..7 {
      let t=sim(0)
      fill_after(t,i)
      put(t,"b","text")
      print_num(steps(t))
      show(t)
    }
  } else if fact=="old versions" {
    // Only the last version takes memory, even if another folder is never synced or the
    // power fails before each new version is safe.
    place(s,"a/x","1")
    place(s,"a/y","1")
    print_num(remove_sim(s,"a/x"))
    let text=buffer()
    for i in 0..1000000 { buf_push(text,120) }
    for i in 0..200 {
      scratch {
        match save_sim(s,"b",buf_bytes(text)) {
          Ok => (),
          Err(e) => print_line("not saved")
        }
      }
    }
    for i in 0..100 {
      scratch {
        crash_after(s,5)
        match save_sim(s,"b",buf_bytes(text)) {
          Ok => print_line("saved"),
          Err(e) => ()
        }
        cut_power(s)
      }
    }
    print_num(peek(s,"b").len)
  } else if fact=="same choices" {
    // Freeing the old file must not change what happens later with the same seed.
    let mut bad=0
    for i in 2..1002 {
      scratch {
        let t=sim(u64(i/2))
        let u=sim(u64(i/2))
        let text=if i%2==0 then "" else "text"
        let first=overwrite_sim(t,"a",text)
        let second=overwrite_sim(u,"a",text)
        let replaced=save_sim(t,"a","new")
        let added=save_sim(u,"b","new")
        restart(t)
        restart(u)
        if pick(t,1000)!=pick(u,1000) { bad=bad+1 }
      }
    }
    print_num(bad)
  } else if fact=="safe" {
    // peek_safe always shows what a power failure would leave, and it changes nothing.
    let mut wrong=0
    let mut unsafe=0
    let mut gone=0
    let mut differ=0
    for seed in 0..2000 {
      scratch {
        let t=sim(u64(seed))
        let u=sim(u64(seed))
        let choice=sim(u64(seed)+7)
        let again=sim(u64(seed)+7)
        for step in 0..12 {
          change(t,choice,step)
          change(u,again,step)
          // Look at all files and at names that a file may get back.
          let mut names=files(t)
          for i in 0..6 { names.push(name(i)) }
          let texts=strings()
          for i in 0..names.len {
            let text=peek_safe(t,names[i])
            text_set(texts,i,text)
            if text!=peek(t,names[i]) { if text=="" { gone=gone+1 } else { unsafe=unsafe+1 } }
          }
          if pick(choice,3)==0 {
            cut_power(t)
            for i in 0..names.len {
              if text_get(texts,i)!=peek(t,names[i]) || text_get(texts,i)!=peek_safe(t,names[i]) { wrong=wrong+1 }
            }
          }
          if pick(again,3)==0 { cut_power(u) }
        }
        if trace(t)!=trace(u) || !alike(t,u) { differ=differ+1 }
      }
    }
    print_num(wrong)
    print_num(differ)
    print_num(if unsafe>500 && gone>500 then 1 else 0)
  } else if fact=="everything is lost" {
    // With seed 0, lose_power does the same as cut_power.
    let mut wrong=0
    for seed in 1..2001 {
      scratch {
        let t=sim(0)
        let u=sim(0)
        let choice=sim(u64(seed))
        let again=sim(u64(seed))
        for step in 0..12 {
          change(t,choice,step)
          change(u,again,step)
          if pick(choice,3)==0 { lose_power(t) }
          if pick(again,3)==0 { cut_power(u) }
        }
        if trace(t)!=trace(u) || !alike(t,u) { wrong=wrong+1 }
      }
    }
    print_num(wrong)
  } else if fact=="a part is lost" {
    // Move a new file to the name of another one without any sync. With seeds other than
    // 0, a power failure can undo both changes, just the move or none, and it can damage
    // the text. All of this has to happen.
    let mut both=0
    let mut move_only=0
    let mut whole=0
    let mut empty=0
    let mut cut=0
    for seed in 1..2001 {
      scratch {
        let t=sim(u64(seed))
        calm(t)
        place(t,"a","before")
        put_safe(t,"b")
        let written=overwrite_sim(t,"c","new text")
        let code=move_sim(t,"c","a")
        // This also ends a crash.
        crash_after(t,0)
        let gone=work(t,"work")
        lose_power(t)
        if crashed(t) || peek(t,"b")!="safe" { print_num(seed) }
        let text=peek(t,"a")
        let all=files(t)
        if text=="before" {
          if all.len==2 { both=both+1 } else { move_only=move_only+1 }
        } else if text=="new text" {
          whole=whole+1
        } else if text=="" {
          empty=empty+1
        } else if starts_with("new text",0,text) { cut=cut+1 } else { print_num(seed) }
      }
    }
    print_num(if both>100 && move_only>100 && whole>100 && empty>100 && cut>100 then 1 else 0)
    print_num(both+move_only+whole+empty+cut)
  } else if fact=="lost reply" {
    // After an error, the file can have either name. A missing file never moves.
    let mut kept=0
    let mut moved=0
    for i in 1..21 {
      let t=sim(u64(i))
      place(t,"a","1")
      calm(t)
      fail_after(t,0,5)
      if move_sim(t,"a","b")!=5 { print_line("no error") }
      if peek(t,"a")=="1" && peek(t,"b")=="" { kept=1 }
      if peek(t,"a")=="" && peek(t,"b")=="1" { moved=1 }
      let code=remove_sim(t,"a")+remove_sim(t,"b")
      fail_after(t,0,5)
      if move_sim(t,"a","b")!=5 || peek(t,"b")!="" { print_line("a missing file moved") }
    }
    print_num(kept)
    print_num(moved)
  } else if fact=="filled" {
    place(s,"a","1")
    fill_after(s,2)
    put(s,"b","2")
    put(s,"b","2")
    print_num(remove_sim(s,"a"))
    restart(s)
    put(s,"b","2")
    // The plan can start with an operation that needs no space.
    fill_after(s,0)
    print_num(move_sim(s,"none","c"))
    print_num(remove_sim(s,"b"))
    put(s,"b","2")
    fail_after(s,0,5)
    print_num(remove_sim(s,"b"))
  } else if fact=="full disk" {
    // Look for seeds where the disk stays full. The program can still read.
    let mut full=0
    for i in 1..3001 {
      let t=sim(u64(i))
      place(t,"a","old")
      for j in 0..9 {
        match save_sim(t,"b","text") {
          Ok => (),
          Err(e) => ()
        }
        match load_sim(t,if j%2==0 then "a" else "none") {
          Ok(text) => (),
          Err(e) => { if e.code==28 { print_line("a full disk can be read") } }
        }
      }
      let lines=trace(t)
      if find_bytes(lines,0,"error 28")<lines.len { full=full+1 }
      if find_bytes(lines,0,"tmp: error 28\\n")<lines.len && find_bytes(lines,0,"remove .slop-1.tmp: error 28")<lines.len {
        print_line("a full disk can remove files")
      }
    }
    print_num(if full>500 then 1 else 0)
  } else if fact=="empty names" {
    put(s,"","x")
    match overwrite_sim(s,"","x") {
      Ok => print_line("saved"),
      Err(e) => print_line("not saved")
    }
    let all=files(s)
    print_num(all.len)
  } else if fact=="trace" {
    place(s,"a","old")
    match load_sim(s,"b") {
      Ok(text) => print_line(text),
      Err(e) => print_num(e.code)
    }
    match overwrite_sim(s,"a","new") {
      Ok => print_line("saved"),
      Err(e) => print_line("not saved")
    }
    crash_after(s,5)
    match save_sim(s,"b","text") {
      Ok => print_line("saved"),
      Err(e) => print_line("not saved")
    }
    cut_power(s)
    print_line(peek(s,"a"))
    print_bytes(trace(s))
  } else {
    // A calm computer keeps everything, whatever the seed.
    for i in 1..2001 {
      let t=sim(u64(i))
      calm(t)
      match overwrite_sim(t,"a","b") {
        Ok => (),
        Err(e) => print_line("not saved")
      }
      restart(t)
      if peek(t,"a")!="b" { print_num(i) }
    }
  }
}
"""

START = '      add(world,path,store,mut record,"start",start,name)?\n'
WORK = "      last=if work(world,name) then Done else Failed\n"
SAVE = "  Err(e) => Err(NotSaved(e))\n"
AGAIN = '  if record!="" { keep(world,path,store,record)? }\n'
BUGS = {
    "trusts what it read": (RUNNER, AGAIN, ""),
    "ignores that it could not save again": (RUNNER, AGAIN, '  if record!="" { let ignored=keep(world,path,store,record) }\n'),
    "writes in place": (TEST, "load_sim,save_sim)", "load_sim,overwrite_sim)"),
    "never says that it starts": (RUNNER, START, ""),
    "works before it says so": (RUNNER, START + WORK, WORK + START),
    "repeats an unsafe job": (RUNNER, "if last==Started && !jobs[i].safe {", 'if last==Started && name=="" {'),
    "never does an unsafe job": (
        RUNNER, "if last==Started && !jobs[i].safe {", "if (last==Started || last==New) && !jobs[i].safe {"),
    "gives up on a safe job": (RUNNER, "if last==Started && !jobs[i].safe {", "if last==Started {"),
    "subtracts times": (RUNNER, "now(world) -| start", "now(world)-start"),
    "ignores a failed save": (RUNNER, SAVE, "  Err(e) => Ok()\n"),
    "takes an unsure save for a good one": (
        RUNNER, SAVE, "  Err(e) => match e {\n    NotReplaced(f) => Err(NotSaved(e)),\n    DurabilityUnknown(f) => Ok()\n  }\n"),
    "takes a read error for a missing file": (RUNNER, "if e.code!=2 {", "if e.code==1 {"),
    "calls a failed job done": (RUNNER, 'if last==Done then "done" else "failed"', '"done"'),
    "stops at a failed job": (RUNNER, "    if last!=Done { bad=bad+1 }\n", "    if last!=Done { return Ok(1) }\n"),
    "never reports a bad job": (RUNNER, "  Ok(bad)\n", "  Ok(0)\n"),
    "does not report an unsure job": (RUNNER, "if last!=Done {", "if last==Failed {"),
    "leaves out the last job": (RUNNER, "  let mut bad=0\n  for i in 0..jobs.len {", "  let mut bad=0\n  for i in 0..jobs.len-1 {"),
    "compares the end of a name": (
        RUNNER, "line[number+1..line.len]==name", "line.len>=name.len && line[line.len-name.len..line.len]==name"),
}


def splitmix(state):
    while True:
        state = (state + 0x9E3779B97F4A7C15) % 2**64
        z = (state ^ state >> 30) * 0xBF58476D1CE4E5B9 % 2**64
        z = (z ^ z >> 27) * 0x94D049BB133111EB % 2**64
        yield z ^ z >> 31


class SimTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="slop sim "))).resolve()
        cls.environment = dict(os.environ, SLOPC=str(SLOPC))
        for name, text in (("real", REAL), ("simulated", SIMULATED), ("random", RANDOM), ("facts", FACTS)):
            (cls.work / f"{name}.slop").write_text(text)
        cls.real = cls.counted(cls.work / "real.slop", cls.work)
        cls.simulated = cls.build(cls.work / "simulated.slop", cls.work)

    @classmethod
    def slop(cls, *arguments, **options):
        return subprocess.run([ROOT / "slop", *arguments], capture_output=True, text=True, env=cls.environment, **options)

    @classmethod
    def build(cls, source, root):
        binary = cls.work / f"{source.stem}.bin"
        run = cls.slop("build", "--no-verify", source, "--root", root, "-o", binary)
        if run.returncode:
            raise AssertionError(run.stderr)
        return binary

    @classmethod
    def counted(cls, source, root):
        """Build the program with a replace_durable that can stop or fail at any step."""
        native = subprocess.run([SLOPC, "--no-verify", "--root", root, "--file", source], capture_output=True, check=True)
        binary = cls.work / f"{source.stem}.counted"
        text = native.stdout.replace(b'#include "system.h"', COUNT)
        subprocess.run([*os.environ.get("CC", "cc").split(), "-std=gnu11", "-O1", "-w", "-pthread", "-I", ROOT / "bootstrap",
                        "-x", "c", "-", "-o", binary, "-lm"], input=text, check=True)
        return binary

    def on_disk(self, old, plan, data):
        """Save on the real disk. Return what the simulation prints for the same steps."""
        with tempfile.TemporaryDirectory(dir=self.work) as folder:
            found = ""
            if old is not None:
                (Path(folder) / "job").write_text(old)
                found = "saved\n"
            kind, step, code = plan
            run = subprocess.run([self.real, data], cwd=folder, capture_output=True, text=True,
                                 env=dict(os.environ, **{kind: str(step), "CODE": str(code)}))
            self.assertIn(run.returncode, (0, 80), run.stderr)
            files = sorted(Path(folder).iterdir(), key=lambda path: path.name != "job")
            return found + (run.stdout or "crash\n") + "".join(
                f"{'job' if path.name == 'job' else 'left'} {path.read_text()}\n" for path in files)

    def test_the_simulation_does_what_a_real_disk_does(self):
        """Stop before every step and make every step fail, with and without old contents."""
        plans = [("STOP", step, 0) for step in range(1, 9)]
        plans += [("FAIL", step, code) for step in range(1, 9) for code in (errno.EIO, errno.ENOSPC, errno.EACCES)]
        seen = set()
        for old in (None, "", "old text"):
            for data in ("", "x", "new text"):
                for plan in plans:
                    with self.subTest(old=old, data=data, plan=plan):
                        arguments = ["none" if old is None else old, *map(str, plan), data]
                        run = subprocess.run([self.simulated, *arguments], capture_output=True, text=True, check=True)
                        self.assertEqual(run.stdout, self.on_disk(old, plan, data))
                        seen.add(run.stdout)
        for reply in ("crash\njob old text\nleft new \n", "crash\njob new text\n", "unsure 5\njob new text\n",
                      "kept 28\njob old text\n", "unsure 5\njob old text\n"):
            self.assertIn("saved\n" + reply, seen)

    def test_random_numbers(self):
        seeds = [1, 2, 2**32 - 1, 2**32, 2**63, 2**64 - 1]
        run = subprocess.run([self.build(self.work / "random.slop", self.work), "0", *map(str, seeds)], capture_output=True, text=True, check=True)
        expected = [0] * 5
        for seed in seeds:
            numbers = splitmix(seed)
            # The first three choose what can go wrong with this seed.
            next(numbers), next(numbers), next(numbers)
            expected += [next(numbers) % 1000003 for _ in range(5)]
        self.assertEqual(list(map(int, run.stdout.split())), expected)

    def test_facts(self):
        program = self.build(self.work / "facts.slop", self.work)
        for fact, expected in {
            "folders": "not saved\nsaved\n\n2\n",
            "one folder": "not saved\nsaved\n1\n2\n",
            "names": "not saved\nsaved\n.slop-1.tmp\n.slop-2.tmp\nother\n",
            "clock": "1700000000\n7\n0\n100\n",
            "will it crash": "no\nyes\nyes\nno\nno\nyes\nno\nyes\nno\n",
            "placed": "not saved\nnot saved\n\n3\n",
            "moved": "0\n0\n2\n2\n0\n1\n102\n0\nsaved\na1\nb2\nc3\n",
            "moved to another folder": "0\nsaved\na1\nnew/b2\n",
            "moved in turn": "0\n0\nsaved\nlog/new new\nlog/old old\nlist 1\n",
            "moved twice": "0\n0\n0\nsaved\ntmp/b 2\ncur/a 1\ncur/list 3\n",
            "moved back": "0\nsaved\n0\nsaved\nb/x 1\nb/list 2\nc/list 3\n",
            "one name each": "0\n",
            "taken": "0\ninbox 2\nwork 1\n",
            "same choices": "0\n",
            "safe": "0\n0\n1\n",
            "everything is lost": "0\n",
            "a part is lost": "1\n2000\n",
            "named like a new file": "not saved\n.slop-1.tmp te\n",
            "full disk and names": "28\n28\nnot saved\nnot saved\nsaved\nmissing report 1\nreport \n",
            "full at any step": "not saved\n1\nnot saved\n3\nnot saved\n4\nnot saved\n5\nnot saved\n6\n"
                                "not saved\n6\nb text\nsaved\n6\nb text\n",
            "lost reply": "1\n1\n",
            "filled": "not saved\nnot saved\n0\nsaved\n2\n0\nnot saved\n5\n",
            "full disk": "1\n",
            "empty names": "not saved\nnot saved\n0\n",
            "trace": "2\nsaved\nnot saved\nold\n1 read missing b\n2 empty a\n3 write a\n4 write a\n5 create .slop-1.tmp\n"
                     "6 write .slop-1.tmp\n7 write .slop-1.tmp\n8 sync .slop-1.tmp\n9 rename to b\n10 crash before sync folder of b\n"
                     "10 restart after a power failure\n10 - damaged a\n10 - lost the last change to b\n",
            "calm": "",
        }.items():
            with self.subTest(fact):
                run = subprocess.run([program, fact], capture_output=True, text=True)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (0, expected, ""))
        limit = "" if sys.platform == "darwin" else "ulimit -v 100000; "
        run = subprocess.run(["bash", "-c", limit + '"$0" "old versions"', program], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "0\n1000000\n", ""))
        run = subprocess.run([program, "forever"], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stderr),
                         (2, "Slop runtime error: the program goes on forever after a simulated crash\n"))

    def test_a_record_edited_by_hand(self):
        folder = self.copy("edited")
        (folder / "edited.slop").write_text(EDITED)
        program = self.build(folder / "edited.slop", folder)
        for record, bad, make, mail, last in (
                # Another tool can leave out the last line break or stop in the middle of a line.
                ("start 1 make\ndone 5 make", 0, 0, 1, "done 0 send mail"),
                ("done 5 make\nstart 17000 send ma", 0, 0, 1, "done 0 send mail"),
                ("done 5 make\nstart 1 send mail", 1, 0, 0, "unsure 0 send mail"),
                ("done 5 make\n\ndon\n", 0, 0, 1, "done 0 send mail"),
                ("# rerun make\nto do: send mail\n", 0, 1, 1, "done 0 send mail"),
                ("done 5 make\r\nfailed 1 send mail\r\n", 1, 0, 0, "failed 1 send mail"),
                ("done 1 send mail\ndone 1 not make\n", 0, 1, 0, "done 0 make"),
                ("done 1 make\ndone 1 send mail now\n", 0, 0, 1, "done 0 send mail")):
            with self.subTest(record=record):
                run = subprocess.run([program, record, "send mail"], capture_output=True, text=True, check=True)
                lines = run.stdout.splitlines()
                self.assertEqual((lines[:3], lines[-1]), ([str(bad), str(make), str(mail)], last))
        # A name with a line break would read as two lines, so nothing runs at all.
        for name in ("send\nmail", "send\rmail"):
            run = subprocess.run([program, "done 5 make\n", name], capture_output=True, text=True, check=True)
            self.assertEqual(run.stdout, "stopped\n0\n0\ndone 5 make\n")

    def copy(self, name, change=None):
        folder = self.work / name.replace(" ", "_")
        for file in (RUNNER, TEST):
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / file, folder / file)
        if change:
            file, old, new = change
            text = (folder / file).read_text()
            self.assertEqual(text.count(old), 1, name)
            text = text.replace(old, new)
            (folder / file).write_text(text.replace("load_sim,save_sim}", "load_sim,overwrite_sim}") if "overwrite" in new else text)
        return folder

    def test_the_example_finds_planted_bugs(self):
        def sweep(item):
            name, change = item
            folder = self.copy(name, change)
            run = self.slop("run", "--no-verify", folder / TEST, "--root", folder)
            return name, run.returncode, run.stdout, run.stderr
        with ThreadPoolExecutor(3) as pool:
            for name, code, out, error in pool.map(sweep, BUGS.items()):
                with self.subTest(name):
                    if name == "subtracts times":
                        self.assertEqual((code, error), (2, "Slop runtime error: subtraction underflow\n"))
                    else:
                        # First comes the trace, then the input for slop fuzz.
                        self.assertEqual((code, error), (1, ""))
                        self.assertRegex(out, r"(?s)\A1 .*\n\{\"seed\":.*\]\}\n\Z")

    def test_fuzz_finds_and_replays_a_small_crash(self):
        folder = self.copy("fuzz", BUGS["writes in place"])
        fuzz = ["fuzz", folder / TEST, "survives", "--root", folder, "--json"]
        run = self.slop(*fuzz)
        self.assertEqual(run.returncode, 1, run.stderr)
        found, = json.loads(run.stdout)["functions"]
        # Seed 0 is a quiet computer, so one crash alone breaks this program.
        self.assertEqual((found["input"]["seed"], len(found["input"]["troubles"])), (0, 1), found["input"])
        self.assertEqual(found["outcome"]["out"], {"Repeated": "send mail"})
        for _ in range(2):
            again = self.slop(*fuzz, "--input", json.dumps(found["input"]))
            repeated, = json.loads(again.stdout)["functions"]
            self.assertEqual((again.returncode, repeated["outcome"]), (1, found["outcome"]))
        # The replay for people shows the whole trace.
        again = self.slop(*fuzz[:-1], "--input", json.dumps(found["input"]))
        self.assertIn("\n  stdout:\n    1 read missing record\n    2 empty record\n", again.stdout)
        self.assertEqual(len(re.findall(r"(?m)^    \d+ send mail$", again.stdout)), 2)

    def test_the_example_can_be_skipped_when_nothing_changed(self):
        """Its test reaches neither the disk nor the clock. The real program does."""
        def effects(name):
            run = self.slop("focus", "main", "--file", ROOT / f"examples/{name}.slop", "--root", ROOT, "--json", "--no-verify",
                            "--checked")
            self.assertEqual(run.returncode, 0, run.stderr)
            return {item["name"]: set(item["effects"]) for item in json.loads(run.stdout)["instances"]}["main"]
        self.assertEqual(effects("jobs_test"), {"io", "alloc", "state"})
        self.assertEqual(effects("jobs"), {"io", "fs", "alloc", "args", "clock", "state", "process"})

    def test_a_real_program_that_stops_at_any_step(self):
        """Stop it before each step of each save and run it again. The simulation has to end the same way."""
        program = self.counted(ROOT / "examples/jobs.slop", ROOT)
        (self.work / "examples/jobs").mkdir(parents=True)
        shutil.copy(ROOT / RUNNER, self.work / RUNNER)
        (self.work / "twice.slop").write_text(TWICE)
        simulated = self.build(self.work / "twice.slop", self.work)
        commands = "echo a >> count\nonce echo b >> count\necho c >> count\n"

        def crash(step):
            with tempfile.TemporaryDirectory(dir=self.work) as folder:
                codes = [subprocess.run([program, "record"], input=commands, cwd=folder, capture_output=True, text=True,
                                        env=dict(os.environ, STOP=str(stop))).returncode for stop in (step, 0, 0)]
                counts = (Path(folder) / "count").read_text().split()
                record = (Path(folder) / "record").read_text()
            # The simulation also counts reading the record and the three commands as steps.
            before = step + ((step - 1) // 6 + 1) // 2
            run = subprocess.run([simulated, str(before)], input=commands, capture_output=True, text=True, check=True)
            real = "".join(f"{counts.count(name)}\n" for name in "abc") + record
            return codes, *(re.sub(r"(?m)^(\w+) \d+", r"\1", text) for text in (real, run.stdout))

        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(crash, range(1, 38)))
        # There are six saves with six steps each.
        unsure = [int("unsure" in real) for _, real, _ in results]
        self.assertEqual([codes for codes, _, _ in results], [[80 if step < 36 else 0, *[unsure[step]] * 2] for step in range(37)])
        for step, (_, real, simulated) in enumerate(results, 1):
            self.assertEqual(real, simulated, step)
        starts = {real[:5].replace("\n", "") for _, real, _ in results}
        self.assertEqual(starts, {"111", "211", "101", "112"})


if __name__ == "__main__":
    unittest.main()
