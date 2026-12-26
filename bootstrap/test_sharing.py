"""heap_share: copies of a program add to one heap and one map, and the caller keeps all of it or nothing."""

import os
from pathlib import Path
import resource
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.sources import compiler_path

ROOT = Path(__file__).resolve().parents[1]
WORDS = 1 << 22
PAGE = 1 << 18  # words in 2 MiB, where a shared part can start
KNOWN = (f"-DSLOP_HEAP_WORDS={WORDS}", "-D_GNU_SOURCE", "-fPIE", "-pie")
FIXED = (*KNOWN, "-DSLOP_NUMBERED_KEYS")
HEAD = f"""
type G={{h:WordHeap,names:WordMap,n:usize}}
fn start(n:usize)->G = {{
  let g=G(word_heap({WORDS}),word_map(),n)
  for i in 0..700 {{ map_put(g.names,key(i*3),9) }}
  g
}}
fn key(i:usize)->Bytes = join_bytes(if i%3==0 then "a long key that takes more than one word " else "k",number_text(i))
// The first 64 shared words are a table for the caller and all copies.
fn open(g:G,at:usize)->Bool = heap_share(g.h,g.names,at) && heap_part(g.h,64)==at
fn say(b:Bool)->Unit = print_line(if b then "yes" else "no")
fn main()->Unit = run(start(20000))
"""
# Every copy numbers the same keys in its own order, and some that only it has.
# It keeps the numbers in words of its own and leaves their address in the table.
FILL = f"""
fn fill(g:G,me:usize)->Bytes = {{
  let part=heap_part(g.h,g.n)
  heap_set(g.h,{PAGE}+me,part)
  for i in 0..g.n {{
    let k=(i*7+me*1231)%g.n
    heap_set(g.h,part+k,map_number(g.names,key(k)))
    if i%50==0 {{
      heap_set(g.h,{PAGE}+16+me,map_number(g.names,key(1000000*(me+1)+i)))
      let before=heap_add(g.h,{PAGE}+32,1)
    }}
  }}
  ""
}}
fn check(g:G)->Unit = {{
  let mut bad=0
  for me in 0..8 {{
    let part=heap_get(g.h,{PAGE}+me)
    for k in 0..g.n {{
      let id=heap_get(g.h,part+k)
      if id==0 || id>map_len(g.names) || map_key(g.names,id-1)!=key(k) || map_number(g.names,key(k))!=id {{ bad=bad+1 }}
    }}
  }}
  for i in 0..map_len(g.names) {{
    let k=map_key(g.names,i)
    if map_number(g.names,k)!=i+1 || map_get(g.names,k)!=(if i<700 then 9 else 0) {{ bad=bad+1 }}
  }}
  print_num(bad)
}}
"""


@unittest.skipUnless(sys.platform == "linux" and sys.maxsize > 1 << 32, "needs 64-bit Linux")
class SharingTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def native(self, body, flags=FIXED):
        made = subprocess.run([compiler_path()], cwd=self.work, input=(HEAD+body).encode(), capture_output=True, timeout=30)
        self.assertEqual((made.returncode, made.stderr), (0, b""))
        exe = self.work / "program"
        subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-pthread", *flags, "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", exe],
                       input=made.stdout, check=True, timeout=60)
        return exe

    def printed(self, exe, *args, code=0, error="", **more):
        done = subprocess.run([exe, *args], cwd=self.work, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, **more)
        self.assertEqual((done.returncode, done.stderr), (code, error), done.stdout)
        return done.stdout.split()

    def test_copies_agree_on_every_number_and_the_caller_keeps_them(self):
        exe = self.native(FILL + f"""
fn run(g:G)->Unit = {{
  say(open(g,{PAGE}))
  let all=buffer()
  say(run_copies(8,all,words(0),g,fill))
  check(g)
  print_num(map_len(g.names))
  print_num(heap_get(g.h,{PAGE}+32))
  let end=heap_part(g.h,0)
  print_num(end-{PAGE})
  // The map and the heap go on as before.
  map_put(g.names,"after",5)
  print_num(map_get(g.names,"after"))
  print_num(map_len(g.names)-map_number(g.names,"after"))
  print_num(heap_get(g.h,end)+heap_get(g.h,{WORDS-1}))
  // Later copies have a view of their own again.
  say(run_copies(3,all,words(0),g,alone))
  print_bytes(buf_bytes(all))
  print_line("")
  print_num(heap_get(g.h,{PAGE}+32))
  // The rest of the heap can be shared once more.
  let next=(end+{PAGE-1})/{PAGE}*{PAGE}
  say(open(g,next))
  say(run_copies(8,all,words(0),g,again))
  check(g)
  print_num(map_len(g.names))
  print_num(heap_get(g.h,next+1))
}}
fn alone(g:G,me:usize)->Bytes = {{
  let before=heap_add(g.h,{PAGE}+32,1+me)
  let id=map_number(g.names,number_text(me+5))
  if id!=map_len(g.names) {{ return "" }}
  number_text(before+heap_get(g.h,{PAGE}+32))
}}
fn again(g:G,me:usize)->Bytes = {{
  for i in 0..5000 {{ let id=map_number(g.names,key(9000000+i)) }}
  let before=heap_add(g.h,heap_part(g.h,1)/{PAGE}*{PAGE}+1,1)
  ""
}}
""")
        size = 20000+8*400
        self.assertEqual(self.printed(exe), [
            "yes", "yes", "0", str(size), "3200", str(64+8*20000), "5", "0", "0",
            "yes", "640164026403", "3200", "yes", "yes", "1", str(size+1+5000), "8"])  # The value of "after" is 5.

    def test_a_failed_copy_leaves_nothing_behind(self):
        # One copy stops in the middle, while others wait for it or still work.
        faults = ("let x=heap_get(g.h,heap_len(g.h))", "let x=map_len(g.names)", 'let x=map_get(g.names,"x")', "let x=heap_part(g.h,heap_len(g.h))",
                  'map_put(g.names,"x",1)', 'print_line("loud")', "let ok=run_copies(0,buffer(),words(0),g,fill)")
        cases = "".join(f"    if at=={i} {{ {fault} }}\n" for i, fault in enumerate(faults))
        exe = self.native(FILL + f"""
fn part(g:G,me:usize)->Bytes = {{
  let at=parse_num(arg(0))
  if me==5 {{
    for i in 0..300 {{ let id=map_number(g.names,key(500000+i)) }}
    heap_set(g.h,heap_part(g.h,9),7)
{cases}  }}
  fill(g,me)
}}
fn run(g:G)->Unit = {{
  say(open(g,{PAGE}))
  heap_set(g.h,{PAGE}+7,7)
  let all=buffer()
  let ends=words(0)
  say(run_copies(8,all,ends,g,part))
  print_num(buf_size(all)+word_len(ends))
  print_num(map_len(g.names))
  let mut left=0
  for i in {PAGE}..heap_len(g.h) {{ left=left|heap_get(g.h,i) }}
  print_num(left)
  print_num(heap_part(g.h,0)-{PAGE})
  print_num(map_number(g.names,"new"))
  say(open(g,{PAGE}))
  say(run_copies(8,all,ends,g,fill))
  check(g)
  print_num(map_len(g.names))
}}
""")
        for at, fault in enumerate(faults):
            with self.subTest(fault=fault):
                self.assertEqual(self.printed(exe, str(at)), ["yes", "no", "0", "700", "0", "0", "701", "yes", "yes", "0", str(20001+3200)])

    def test_keys_that_the_caller_adds_while_the_map_is_shared(self):
        # The copies must not go on in the caller's part of the keys. A failure
        # takes back the keys of the shared map only.
        exe = self.native(FILL + f"""
fn part(g:G,me:usize)->Bytes = {{
  if me==5 && arg(0)=="fail" {{ assert(false,"no") }}
  fill(g,me)
}}
fn run(g:G)->Unit = {{
  let other=word_map()
  let empty=word_map()
  let all=buffer()
  say(heap_share(g.h,empty,{PAGE}))
  let first=map_number(empty,"first")
  say(run_copies(0,all,words(0),g,part))
  print_num(first+map_number(empty,"first"))
  let at=heap_part(g.h,0)
  say(at=={PAGE} && open(g,at))
  let mine=map_number(g.names,"the caller adds this one")
  map_put(other,"colour",7)
  say(run_copies(8,all,words(0),g,part))
  say(map_number(g.names,"the caller adds this one")==mine)
  if arg(0)!="fail" {{ check(g) }}
  map_put(other,"size",8)
  print_num(map_get(other,"colour")*100+map_get(other,"size")*10+map_len(other))
  print_bytes(map_key(other,0))
  print_line("")
}}
""")
        for how, ok, bad in (("work", "yes", ["0"]), ("fail", "no", [])):
            with self.subTest(how=how):
                self.assertEqual(self.printed(exe, how), ["yes", "yes", "2", "yes", ok, "yes", *bad, "782", "colour"])

    def test_words_that_copies_change_together(self):
        exe = self.native(f"""
// Only one copy wins each word. The next copy goes on when the one before is done.
fn turn(g:G,me:usize)->Bytes = {{
  let mut won=0
  for i in 0..1000 {{ if heap_swap(g.h,{PAGE}+64+i,0,me+1) {{ won=won+1 }} }}
  let before=heap_add(g.h,{PAGE},won)
  let mut now=heap_add(g.h,{PAGE}+1,0)
  for i in 0..1000000000 {{
    if now==me {{ break }}
    now=heap_wait(g.h,{PAGE}+1,now)
  }}
  heap_set(g.h,{PAGE}+2,heap_get(g.h,{PAGE}+2)*8+me)
  let last=heap_add(g.h,{PAGE}+1,1)
  ""
}}
fn run(g:G)->Unit = {{
  say(open(g,{PAGE}))
  print_num(heap_part(g.h,1000)-{PAGE})
  say(run_copies(8,buffer(),words(0),g,turn))
  print_num(heap_get(g.h,{PAGE}))
  print_num(heap_get(g.h,{PAGE}+2))
  say(heap_swap(g.h,{PAGE},5,6))
  say(heap_swap(g.h,{PAGE},1000,6))
  print_num(heap_add(g.h,{PAGE},~usize(0)))
  print_num(heap_wait(g.h,{PAGE},4))
  print_num(heap_wait(g.h,{PAGE},5))
}}
""".replace("~usize(0)", str((1 << 64)-1)))
        self.assertEqual(self.printed(exe), ["yes", "64", "yes", "1000", str(0o1234567), "no", "yes", "6", "5", "5"])

    def test_misuse_stops_the_program(self):
        cases = ((f"say(open(g,{PAGE}+1))", "heap_share needs a multiple of 262144 words"),
                 (f"say(open(g,{WORDS+PAGE}))", "heap_share needs a multiple of 262144 words"),
                 (f"say(heap_share(g.h,g.names,{PAGE}) && heap_share(g.h,g.names,{2*PAGE}))", "the heap is already open to copies"),
                 ("print_num(heap_part(g.h,1))", "the heap is not open to copies"),
                 (f"if heap_share(g.h,g.names,{PAGE}) {{ print_num(map_len(g.names)) }}",
                  "copies can only number the keys of a map that they share"),
                 ("print_num(heap_add(g.h,heap_len(g.h),1))", "word index out of range"),
                 ("say(heap_swap(g.h,heap_len(g.h),0,1))", "word index out of range"),
                 ("print_num(heap_wait(g.h,heap_len(g.h),0))", "word index out of range"))
        body = "".join(f"  if at=={i} {{ {case} }}\n" for i, (case, _) in enumerate(cases))
        exe = self.native(f"""fn run(g:G)->Unit = {{
  let at=parse_num(arg(0))
{body}  // There is nothing left to share, or the map belongs to a block that ends.
  if at==100 {{ say(heap_share(g.h,g.names,{WORDS})) }}
  if at==101 {{
    let mut ok=true
    scratch {{ ok=heap_share(g.h,word_map(),{PAGE}) }}
    say(ok)
  }}
}}
""")
        for at, (case, wanted) in enumerate(cases):
            with self.subTest(case=case):
                self.assertEqual(self.printed(exe, str(at), code=2, error=f"Slop runtime error: {wanted}\n"), [])
        for at in ("100", "101"):
            self.assertEqual(self.printed(exe, at), ["no"])

    def test_text_for_a_closed_stream_never_reaches_the_heap(self):
        exe = self.native("""
fn quiet(g:G,me:usize)->Bytes = ""
fn run(g:G)->Unit = {
  let shared=heap_share(g.h,g.names,0)
  heap_set(g.h,heap_part(g.h,1),7)
  let first=arg(0)=="out"
  if first then {
    print_line("text")
    flush_stdout()
  } else err_line("text")
  let kept=run_copies(2,buffer(),words(0),g,quiet) && shared && heap_get(g.h,0)==7
  let answer=if kept then "kept" else "lost"
  if first then err_line(answer) else print_line(answer)
}
""")
        for number, stream in ((1, "out"), (2, "err")):
            for closed in ((), (0,), (number,), (0, number)):
                with self.subTest(stream=stream, closed=closed):
                    p = subprocess.run([exe, stream], cwd=self.work, stdin=subprocess.DEVNULL, capture_output=True,
                                       text=True, timeout=60, preexec_fn=lambda: [os.close(fd) for fd in closed])
                    want = (0, "text\n", "kept\n") if stream == "out" else (0, "kept\n", "text\n")
                    if number in closed:
                        want = (2, "", "Slop runtime error: output error\n" if stream == "out" else "")
                    self.assertEqual((p.returncode, p.stdout, p.stderr), want)

    def test_other_builds_say_no(self):
        work = f"""fn run(g:G)->Unit = {{
  say(heap_share(g.h,g.names,{PAGE}))
  print_num(map_number(g.names,"k1")+map_number(g.names,"k1"))
  print_num(heap_part(g.h,0)+heap_add(g.h,3,4)+heap_get(g.h,3)+heap_wait(g.h,3,4))
  say(heap_swap(g.h,3,4,1))
}}
"""
        for flags in ((), KNOWN, ("-DSLOP_NUMBERED_KEYS", "-D_GNU_SOURCE")):
            with self.subTest(flags=flags):
                self.assertEqual(self.printed(self.native(work, flags)), ["no", "1402", "8", "yes"])
        # A limit on the size of files covers this memory too. Passing it would end the program.
        limited = lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 30, 1 << 30))
        self.assertEqual(self.printed(self.native(work), preexec_fn=limited), ["no", "1402", "8", "yes"])

        # So does a memory file that gets descriptor 0 and can't move above 2.
        def full():
            os.close(0)
            resource.setrlimit(resource.RLIMIT_NOFILE, (3, 3))
        self.assertEqual(self.printed(self.work / "program", preexec_fn=full), ["no", "1402", "8", "yes"])


if __name__ == "__main__":
    unittest.main()
