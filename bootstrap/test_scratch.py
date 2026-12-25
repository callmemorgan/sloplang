"""Check lexical scratch boundaries, temporary allocations and cleanup order."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER


ENTER = b"scratch enter\n"
LEAVE = b"scratch leave\n"
ALLOC = b"vec alloc\n"
FREE = b"vec free\n"
MAIN = "fn main()->Unit = ()\n"
OWNER = """
fn owned(s:Bytes)->ByteVec = {
  let mut v = byte_vec()
  vec_extend(mut v,s)
  move(v)
}
"""


class ScratchChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def generated(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout)
        return result.stdout

    def check(self, source, expected, trace=None, *, error=None):
        code = self.generated(source)
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        trace_flags = [] if trace is None else ["-DSLOP_SCRATCH_TRACE", "-DSLOP_VEC_TRACE"]
        subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-pthread", *trace_flags, "-I", ROOT / "bootstrap", "-x", "c", "-",
                        "-lm", "-o", exe], cwd=self.work, input=code, check=True, timeout=60)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=15)
        self.assertEqual(run.returncode, 2 if error else 0, run.stderr)
        self.assertEqual(run.stdout, expected)
        if error:
            self.assertTrue(run.stderr.startswith(trace or b""), run.stderr)
            self.assertIn(error, run.stderr)
        else:
            self.assertEqual(run.stderr, trace or b"")

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"(syntax|compile|module) \d+ \d+ .+")
        self.assertNotIn(b"Traceback", result.stderr)
        if reason:
            self.assertIn(reason, result.stderr)

    def reject_escape(self, source):
        # Ensure the change from an ordinary block to scratch is what fails.
        self.generated(source.replace("scratch {", "{"))
        self.reject(source, reason=b"scratch")

    def test_contextual_name_statement_position_and_lexical_scope(self):
        self.check("""
fn scratch(n:usize)->usize = n+1
fn main()->Unit = {
  let mut scratch = scratch(1)
  scratch {
    let temp = number_text(scratch)
    print_line(temp)
    scratch = scratch+1
  }
  let temp = scratch
  print_num(temp)
  scratch {}
}
""", b"2\n3\n", (ENTER + LEAVE)*2)
        for body in ("scratch {}", "{ let n = scratch {} }", "{ return scratch {} }",
                     "{ scratch { let x = 1 }\n print_num(x) }",
                     "{ scratch { break } }", "{ scratch { continue } }"):
            with self.subTest(body=body):
                self.reject("fn main()->Unit = " + body)
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = { scratch {} }", "--compiler")

    def test_nested_fallthrough_and_unit_return_interleave_owner_drops(self):
        prefix = ALLOC + ENTER + ALLOC + ENTER + ALLOC
        early = prefix + b"early\n" + FREE + LEAVE + FREE + LEAVE + FREE
        normal = prefix + FREE + LEAVE + b"middle\n" + FREE + LEAVE + b"end\n" + FREE
        self.check(OWNER + """
fn run(mut n:usize,stop:Bool)->Unit = {
  let a = owned("a")
  scratch {
    let b = owned("b")
    scratch {
      let c = owned("c")
      n = n+vec_len(a)+vec_len(b)+vec_len(c)
      if stop then { return err_line(join_bytes("ear","ly")) } else ()
    }
    err_line("middle")
  }
  err_line("end")
}
fn main()->Unit = {
  let mut total = 0
  run(mut total,true)
  print_num(total)
  run(mut total,false)
  print_num(total)
}
""", b"3\n6\n", early + normal)

    def test_scalar_returns_evaluate_before_freeing_storage(self):
        self.check("""
fn read()->f64 = {
  scratch { return parse_real(join_bytes("2",".5")) }
  real(0)
}
fn first()->u8 = {
  scratch {
    let s = join_bytes("x","y")
    return s[0]
  }
  0
}
fn present()->Bool = {
  scratch { return contains(join_bytes("a","b"),98) }
  false
}
fn size()->usize = {
  scratch { return join_bytes("abc","de").len }
  0
}
fn main()->Unit = {
  print_line(real_text(read()))
  write_byte(first())
  if present() then print_num(size()) else ()
}
""", b"2.5\nx5\n", (ENTER + LEAVE)*4)

    def test_transferred_owner_outlives_its_scratch_input(self):
        self.check(OWNER + """
fn make()->ByteVec = {
  scratch {
    let v = owned(join_bytes("ab","cd"))
    scratch {
      let tmp = owned("unused")
      return move(v)
    }
  }
  byte_vec()
}
fn main()->Unit = {
  let mut v = make()
  err_line("caller")
  scratch {
    let w = vec_view(v)
    print_line(view_bytes(w))
  }
  vec_clear(mut v)
  scratch {
    vec_extend(mut v,join_bytes("e","f"))
    vec_push(mut v,33)
  }
  print_line(vec_bytes(v))
}
""", b"abcd\nef!\n", ENTER + ALLOC + ENTER + ALLOC + FREE + LEAVE + LEAVE
                   + b"caller\n" + (ENTER + LEAVE)*2 + FREE)
        self.reject(OWNER + """
fn bad()->ByteVec = {
  scratch {
    let v = owned("held")
    let view = vec_view(v)
    let kept = move(v)
    print_view(view)
    return move(kept)
  }
  byte_vec()
}
""" + MAIN)
        self.reject(OWNER + """
fn main()->Unit = {
  let mut v = owned("held")
  let view = vec_view(v)
  scratch { vec_clear(mut v) }
  print_view(view)
}
""", reason=b"live")

    def test_error_propagation_crosses_only_active_scopes(self):
        prefix = ALLOC + ENTER + ALLOC + ENTER + ALLOC
        ok = prefix + b"ok\n" + FREE + LEAVE + FREE + LEAVE + b"tail\n" + FREE
        failed = prefix + FREE + LEAVE + FREE + LEAVE + FREE
        self.check(OWNER + """
fn load(ok:Bool)->Result[Bytes,usize] = if ok then Ok(join_bytes("a","b")) else Err(9)
fn run(ok:Bool)->Result[Bytes,usize] = {
  let mut root = owned("!")
  scratch {
    let a = owned("outer")
    scratch {
      let b = owned("inner")
      vec_extend(mut root,load(ok)?)
      err_line("ok")
    }
  }
  err_line("tail")
  Ok(vec_bytes(root))
}
fn main()->Unit = {
  for i in 0..2 {
    match run(i==0) { Ok(s) => print_line(s), Err(n) => print_num(n) }
    err_line("caller")
  }
}
""", b"!ab\n9\n", ok + b"caller\n" + failed + b"caller\n")

    def test_bool_and_real_errors_can_propagate(self):
        self.check("""
fn failed()->Result[Unit,Bool] = Err(true)
fn first()->Result[Unit,Bool] = {
  scratch { failed()? }
  Ok()
}
fn amount()->Result[usize,f64] = Err(parse_real(join_bytes("1",".25")))
fn second()->Result[Unit,f64] = {
  scratch { print_num(amount()?) }
  Ok()
}
fn main()->Unit = {
  match first() { Ok => (), Err(b) => print_line(if b then "yes" else "no") }
  match second() { Ok => (), Err(x) => print_line(real_text(x)) }
}
""", b"yes\n1.25\n", (ENTER + LEAVE)*2)

    def test_loop_jumps_leave_only_the_scratch_blocks_inside_the_target(self):
        iteration = ALLOC + ENTER + ALLOC + FREE + LEAVE + FREE
        row = ENTER + ALLOC + iteration*2 + b"row\n" + FREE + LEAVE
        self.check(OWNER + """
type Jump = Next | Stop
fn main()->Unit = {
  scratch {
    let text = join_bytes("outer","!")
    for row in 0..4 {
      scratch {
        let letter = owned(number_text(row))
        let mut i = 0
        while i<4 decreases 4-i {
          let outer = owned("x")
          scratch {
            let digit = owned(number_text(i))
            print_view(vec_view(digit))
            i = i+1
            match if i==1 then Next else Stop {
              Next => { continue }, Stop => { break }
            }
          }
        }
        print_view(vec_view(letter))
        err_line("row")
        if row==0 then { continue } else { break }
      }
    }
    print_line(text)
  }
}
""", b"010011outer!\n", ENTER + row*2 + LEAVE)

    def test_continue_rechecks_measure_between_inner_and_outer_cleanup(self):
        self.check("""
fn measure(i:usize)->Result[usize,u8] = {
  err_line("measure")
  if i==0 then Ok(2) else Err(8)
}
fn run()->Result[Unit,u8] = {
  scratch {
    let mut i = 0
    while i<2 decreases measure(i)? {
      scratch {
        i = i+1
        continue
      }
    }
  }
  Ok()
}
fn main()->Unit = match run() { Ok => (), Err(e) => print_num(widen(e)) }
""", b"8\n", ENTER + b"measure\n" + ENTER + LEAVE + b"measure\n" + LEAVE)
        self.check("fn main()->Unit = { while true decreases 1 { scratch { continue } } }",
                   b"", ENTER + LEAVE, error=b"loop measure did not decrease")

    def test_fatal_trap_in_an_active_scope_terminates_the_program(self):
        self.check("""
fn main()->Unit = {
  scratch {
    let b = buffer()
    buf_append(b,"data")
    scratch {
      let s = buf_bytes(b)
      write_byte(s[s.len])
    }
  }
  print_line("unreachable")
}
""", b"", ENTER*2, error=b"index out of range")

    def test_mutable_place_type_controls_what_can_cross(self):
        self.check("""
type Stats = {n:usize,score:f64,found:Bool,byte:u8}
type Info = {name:Bytes,stats:Stats}
fn replace(mut dst:Bytes,s:Bytes)->Unit = { dst = s }
fn update(mut n:usize,mut score:f64,mut found:Bool,mut byte:u8,s:Bytes)->Unit = {
  n = s.len
  score = parse_real(s)
  found = true
  byte = s[0]
}
fn run(mut info:Info)->Unit = {
  scratch {
    let mut s = ""
    replace(mut s,join_bytes("2",".5"))
    update(mut info.stats.n,mut info.stats.score,mut info.stats.found,mut info.stats.byte,s)
  }
}
fn main()->Unit = {
  let mut info = Info("original",Stats(0,real(0),false,0))
  run(mut info)
  print_line(info.name)
  if info.stats.found then print_num(info.stats.n) else ()
  print_line(real_text(info.stats.score))
  write_byte(info.stats.byte)
}
""", b"original\n3\n2.5\n2", ENTER + LEAVE)

    def test_outer_handles_keep_copied_keys_values_and_old_snapshots(self):
        self.check("""
fn add_key(target:WordMap,key:Bytes,i:usize)->Unit = {
  map_put(target,key,i)
  map_add(target,key,1)
}
fn main()->Unit = {
  let m = word_map()
  let b = buffer()
  let v = words(0)
  buf_append(b,"initial")
  let snapshot = buf_bytes(b)
  let taken = buf_take_bytes(b)
  scratch {
    let local = word_map()
    for i in 0..80 {
      scratch {
        let key = join_bytes("k",number_text(i))
        add_key(m,key,i)
        add_key(local,key,i)
        word_push(v,i)
        buf_append(b,key)
      }
    }
    print_num(map_get(local,"k23"))
  }
  print_line(snapshot)
  print_line(taken)
  print_line(buf_bytes(b))
  print_num(word_get(v,79))
  for i in 0..map_len(m) {
    let key = map_key(m,i)
    print_bytes(key)
    print_num(map_get(m,join_bytes("k",number_text(i))))
  }
}
""", b"24\ninitial\ninitial\n" + b"".join(b"k%d" % i for i in range(80))
                   + b"\n79\n" + b"".join(b"k%d%d\n" % (i, i+1) for i in range(80)))

    def test_regex_cache_and_reused_buffer_survive_an_inner_take(self):
        self.check("""
fn main()->Unit = {
  let target = buffer()
  buf_append(target,"first")
  scratch {
    scratch {
      let before = buf_take_bytes(target)
      buf_append(target,join_bytes("sec","ond"))
      print_line(before)
      let p = regex_compile(join_bytes("^x","+$"),false)
      if regex_test(p,"xxx") then print_line("match") else ()
    }
  }
  print_line(buf_bytes(target))
  let again = regex_compile("^x+$",false)
  if regex_test(again,"xx") then print_line("again") else ()
}
""", b"first\nmatch\nsecond\nagain\n", ENTER*2 + LEAVE*2)

    def test_strings_snapshots_respect_nested_scope_boundaries(self):
        self.check("""
fn main()->Unit = {
  let root = strings()
  let b = buffer()
  text_set(root,3,"before")
  let saved = text_get(root,3)
  scratch {
    let local = strings()
    scratch {
      let value = join_bytes("from ","inner")
      text_set(root,3,value)
      text_set(local,40,value)
    }
    let current = text_get(root,3)
    scratch {
      text_set(root,3,join_bytes("new","!"))
      text_append(b,local,40)
    }
    print_line(current)
    print_num(text_length(local,40))
  }
  print_line(saved)
  print_line(text_get(root,3))
  print_line(buf_bytes(b))
  print_num(text_length(root,2))
}
""", b"from inner\n10\nbefore\nnew!\nfrom inner\n0\n", ENTER + (ENTER + LEAVE)*2 + LEAVE)

    def test_nested_file_mappings_and_outer_copies(self):
        payload = b"a\x00b\xff" * 4097
        (self.work / "file").write_bytes(payload)
        self.check("""
fn main()->Unit = {
  let original = read_file("file")
  let saved = word_map()
  let b = buffer()
  for i in 0..4 {
    scratch {
      let mapped = map_file("file")
      scratch {
        let data = read_file("file")
        map_add(saved,data,1)
        if i==0 then buf_append(b,data) else ()
      }
      print_num(map_get(saved,mapped))
    }
  }
  print_bytes(original)
  print_bytes(buf_bytes(b))
}
""", b"1\n2\n3\n4\n" + payload*2, (ENTER*2 + LEAVE*2)*4)

    def test_outer_writes_do_not_smuggle_aliases(self):
        prefix = """
type Count = {n:usize}
type Wrap = {data:Bytes}
type Item = Held(Wrap) | None
fn save(mut dst:Bytes)->Unit = { dst = join_bytes("a","b") }
fn keep(mut dst:Count)->Unit = ()
fn bad(mut param:Bytes)->Unit = {
  let mut text = "before"
  let mut box = Wrap(text)
  let mut n = Count(0)
  let mut item = None
"""
        for statement in (
            'text = "literal"', 'param = join_bytes("a","b")', 'box = Wrap(text)',
            'item = Held(Wrap(join_bytes("a","b")))',
            'if false then { save(mut param) } else ()',
            'for i in 0..2 { save(mut box.data) }',
            'match item { None => { text = "new" }, Held(t) => () }',
            'scratch { save(mut box.data) }',
            'let mut local = "ok"\nscratch { save(mut local) }',
        ):
            with self.subTest(statement=statement):
                self.reject_escape(prefix + "scratch {\n" + statement + "\n}\n}\n" + MAIN)

    def test_crossing_return_is_restricted_by_the_whole_function_result(self):
        for typ, value in (
            ("Bytes", 'join_bytes("temp","!")'),
            ("Result[usize,usize]", "Err(2)"), ("Result[ByteVec,usize]", "Ok(byte_vec())"),
            ("Buffer", "buffer()"), ("WordMap", "word_map()"), ("Words", "words(0)"),
            ("Strings", "strings()"), ("Pattern", 'regex_compile("p",false)'),
            ("PathTree", 'scan_tree(".",0,1)'), ("FileMapping", 'try_mapping("file")'),
        ):
            with self.subTest(typ=typ):
                self.reject_escape("type Count = {n:usize}\n" + MAIN
                                   + f"fn bad()->{typ} = {{ scratch {{ return {value} }}\n{value} }}")

    def test_propagation_cannot_send_managed_or_result_errors(self):
        for typ, value in (("Bytes", 'join_bytes("x","y")'),
                           ("Result[usize,Bytes]", 'Err("hidden")'), ("Buffer", "buffer()")):
            with self.subTest(typ=typ):
                self.reject_escape("type Issue = {n:usize}\n" + MAIN + f"""
fn gate()->Result[Unit,{typ}] = Err({value})
fn bad()->Result[usize,{typ}] = {{
  scratch {{
    if false then gate()? else ()
  }}
  Ok(1)
}}
""")

    def test_allocation_effect_is_visible_and_workers_cannot_enter_scratch(self):
        source = """
fn relay()->Unit = if false then { scratch {} } else ()
fn main()->Unit !{alloc} = relay()
"""
        self.check(source, b"", b"")
        self.reject(source.replace("!{alloc}", "!{}"), reason=b"missing effect")
        self.reject("fn main()->Unit !{} = { scratch {} }", reason=b"missing effect")
        self.reject("fn main()->Unit !{alloc} = { scratch { print_num(1) } }",
                    reason=b"missing effect")
        self.reject("""
type Action = fn()->Unit !{}
fn ignore(f:Action)->Unit = ()
fn work()->Unit = { scratch {} }
fn main()->Unit = ignore(work)
""", reason=b"callback")
        self.reject("""
fn helper()->Unit = if false then { scratch {} } else ()
fn visit(c:usize,p data:Bytes)->usize = { helper()
  c }
fn main()->usize = sum_files(".",0,1,0,visit)
""", reason=b"visitor")


class NativeScratchTests(ScratchChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_an_owner_can_leave_after_the_last_read_of_its_view(self):
        self.check(OWNER + """
fn good()->ByteVec = {
  scratch {
    let v = owned("held")
    let view = vec_view(v)
    print_view(view)
    return move(v)
  }
  byte_vec()
}
fn main()->Unit = {
  let v = good()
  print_line(vec_bytes(v))
}
""", b"heldheld\n", ENTER + ALLOC + LEAVE + FREE)

    def test_flat_records_cross_by_assignment_loan_return_and_propagation(self):
        self.check("""
type Count = {n:usize}
type Stats[T] = {n:T,ok:Bool,score:f64}
fn count()->Count = {
 scratch { return Count(join_bytes("a","bc").len) }
 Count(0)
}
fn update(mut value:Stats[usize],part:Bytes)->Unit = {
 value=Stats(value.n+part.len,true,2.5)
}
fn reject()->Result[Unit,Count] = Err(Count(5))
fn check()->Result[usize,Count] = {
 scratch { reject()? }
 Ok(1)
}
fn main()->Unit = {
 let mut c=Count(0)
 let mut s:Stats[usize]=Stats(1,false,0.5)
 scratch {
  c=count()
  update(mut s,join_bytes("ab","cd"))
 }
 print_num(c.n)
 if s.ok && s.score>2.0 { print_num(s.n) }
 match check() { Ok(x)=>print_num(x), Err(error)=>print_num(error.n) }
}
""", b"3\n5\n5\n")

    def test_reject_handles_bytes_and_nested_records_including_specializations(self):
        for typ, value in [("Bytes", 'join_bytes("a","b")'), ("Words", "words(1)"),
                           ("Count", "Count(1)"), ("Input", 'open_input("x")')]:
            prefix = "type Count = {n:usize}\ntype Box[T] = {ok:Bool,value:T}\n"
            box = f"Box[{typ}]"
            make = f"Box[{typ}](true,{value})"
            with self.subTest(field=typ):
                self.reject_escape(prefix + MAIN + f"""
fn bad()->{box} = {{
 scratch {{ return {make} }}
 {make}
}}
""")
                update = prefix + MAIN + f"""
fn replace(mut dst:{box})->Unit = {{ dst={make} }}
fn bad(mut dst:{box})->Unit = {{ scratch {{ replace(mut dst) }} }}
"""
                if typ in ("Words", "Input"):
                    self.reject(update.replace("scratch {", "{"), reason=b"shared resource")
                    self.reject(update, reason=b"scratch value cannot escape")
                else:
                    self.reject_escape(update)

    def test_tree_and_effect_diagnostic_cover_the_scratch_statement(self):
        body = "scratch { let n = 0\n let m = n }"
        source = "// 🦕\r\nfn main()->Unit !{} = { " + body + " }\n"
        start = source.encode().index(body.encode())
        end = start + len(body)
        tree = self.generated(source, "--tree")
        self.assertIn(f"N {start} {end} 2 scratch".encode(), tree.splitlines())
        failed = self.compile(source, "--json")
        self.assertEqual((failed.returncode, failed.stdout), (1, b""))
        info = json.loads(failed.stderr)
        self.assertEqual((info["code"], info["expected"], info["start"], info["end"]),
                         ("missing_effect", "alloc", start, end))
        self.assertEqual(info["via"], ["main", "scratch"])


class PythonScratchTests(ScratchChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]

    def test_frozen_baseline_rejects_flat_records_across_scratch(self):
        prefix = "type Count = {n:usize}\n" + MAIN
        self.reject_escape(prefix + "fn keep(mut dst:Count)->Unit = ()\n"
                           "fn bad(mut n:Count)->Unit = { scratch { keep(mut n) } }")
        self.reject_escape(prefix + "fn bad(mut n:Count)->Unit = { scratch { n=Count(1) } }")
        self.reject_escape(prefix + "fn bad()->Count = { scratch { return Count(1) }\n Count(1) }")
        self.reject_escape(prefix + """
fn gate()->Result[Unit,Count] = Err(Count(1))
fn bad()->Result[usize,Count] = {
 scratch { if false then gate()? else () }
 Ok(1)
}
""")


if __name__ == "__main__":
    unittest.main()
