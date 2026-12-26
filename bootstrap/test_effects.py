"""Service declarations and parallel file visitors in both Slop compilers."""

import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER


class EffectChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.exe = self.work / "program"

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"(syntax|compile) \d+ \d+ .+")
        if reason:
            self.assertIn(reason, result.stderr)
        return result.stderr

    def build(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap",
                        "-x", "c", "-", "-o", self.exe], cwd=self.work,
                       input=result.stdout, check=True, timeout=60)

    def run_program(self, *args, data=b"", error=None):
        result = subprocess.run([self.exe, *args], cwd=self.work,
                                input=data, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        if error:
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.stderr, b"")
        return result.stdout

    def test_recursive_and_forward_calls_propagate_inferred_effects(self):
        source = """
fn main()->Unit !{io} = first(4)
fn first(n:usize)->Unit = if n==0 then () else second(n-1)
fn second(n:usize)->Unit = {
  first(n)
  last(n)
}
fn last(n:usize)->Unit = print_num(n)
"""
        self.build(source)
        self.assertEqual(self.run_program(), b"0\n1\n2\n3\n")
        self.reject(source.replace("!{io}", "!{}"), reason=b"missing effect")
        self.reject(source.replace("fn last(n:usize)->Unit", "fn last(n:usize)->Unit !{}"),
                    reason=b"missing effect")

    def test_explicit_bounds_remain_visible_when_unused(self):
        source = "fn main()->Unit !{} = helper()\nfn helper()->Unit = ()"
        self.build(source)
        self.assertEqual(self.run_program(), b"")
        self.reject(source.replace("= ()", "!{clock} = ()"), reason=b"missing effect")
        for row in ("!{io,io}", "!{network}", "!{io,}", "!{io alloc}"):
            with self.subTest(row=row):
                self.reject(source.replace("!{}", row))
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit !{} = ()", "--compiler")

    def test_service_labels_are_checked_individually(self):
        # Remove only one required service from each otherwise valid declaration.
        for signature, labels, body in (
            ("()->Unit", "io", 'err_line("failed")'),
            ("()->Bytes", "io,fs,alloc", 'read_file("data")'),
            ("()->usize", "args", "argc()"),
            ("()->Bytes", "env,alloc", 'env_value("SLOP_TEST")'),
            ("()->Bool", "io", "stdout_is_tty()"),
            ("()->Unit", "io", "flush_stdout()"),
            ("()->usize", "clock", "monotonic_ms()"),
            ("(w:Words)->Unit", "state,alloc", "word_push(w,1)"),
            ("()->PathTree", "fs,alloc,parallel", 'scan_tree(".",0,1)'),
        ):
            row = labels.split(",")
            for missing in [None, *row]:
                with self.subTest(body=body, missing=missing):
                    kept = ",".join(label for label in row if label != missing)
                    source = f"fn probe{signature} !{{{kept}}} = {body}\nfn main()->Unit = ()"
                    if missing:
                        self.reject(source, reason=b"missing effect")
                    else:
                        result = self.compile(source)
                        self.assertEqual(result.returncode, 0, result.stderr)

    def test_stdin_requires_both_reading_and_storage(self):
        source = "fn main(in src:[u8])->usize !{io,alloc} = if src.len==3 then 0 else 1"
        self.build(source)
        self.assertEqual(self.run_program(data=b"a\x00b"), b"")
        for row in ("!{io}", "!{alloc}", "!{}"):
            with self.subTest(row=row):
                self.reject(source.replace("!{io,alloc}", row), reason=b"missing effect")

    def test_join_files_by_nonempty_output_across_workers_and_sorted_groups(self):
        source = """
fn visit(p:Bytes,path data:Bytes)->usize !{io} = {
  if data.len>0 then {
    print_bytes(p)
    print_bytes(data)
    write_byte(93)
  } else ()
  1
}
fn main(in sep:[u8])->Unit !{fs,parallel,alloc,args,io} = {
  let total=sum_files_joined(arg(0),parse_num(arg(1)),parse_num(arg(2)),sep,"[",visit)
  write_byte(10)
  print_num(total)
}
"""
        self.build(source)
        paths = {}
        for i in range(80):
            path = f"tree/group{i % 8}/file{i:03}"
            p = self.work / path
            p.parent.mkdir(parents=True, exist_ok=True)
            data = (b"z" * 10000 + str(i).encode()) if i % 3 else b""
            p.write_bytes(data)
            if data:
                paths[path] = b"[" + data + b"]"
        sep = b"\0|\0"
        expected = [paths[path] for path in sorted(paths)]
        for workers in ("1", "4"):
            for flags in ("0", "32"):
                with self.subTest(workers=workers, flags=flags):
                    output = self.run_program("tree", flags, workers, data=sep)
                    self.assertTrue(output.endswith(b"\n80\n"))
                    groups = output[:-4].split(sep)
                    if flags == "32":
                        self.assertEqual(groups, expected)
                    else:
                        self.assertCountEqual(groups, expected)
                    self.assertEqual(self.run_program("tree/group0/file000", flags, workers, data=sep), b"\n1\n")
        self.assertEqual(self.run_program("tree", "32", "2"), b"".join(expected) + b"\n80\n")
        self.reject(source.replace('sep,"[",visit', '1,"[",visit'))
        self.reject(source.replace('sep,"[",visit', 'sep,visit'))
        self.reject(source.replace("fs,parallel,", "fs,"), reason=b"missing effect")

    def test_filtered_parallel_walk_keeps_only_accepted_files_and_joins_each_group(self):
        source = """
type Policy = {excluded:Bytes,prefix:Bytes}
fn accept(rule:Policy,name:Bytes,kind:usize)->Bool !{} =
  if kind==2 then name!=rule.excluded else starts_with(name,0,"pick")
fn visit(rule:Policy,path data:Bytes)->usize !{io} = {
  print_bytes(rule.prefix)
  print_bytes(data)
  data.len
}
fn main()->Unit !{alloc,io,fs,parallel} = {
  let n=walk_files("tree",32,4,8,",",Policy("skip","!"),accept,visit)
  write_byte(10)
  print_num(n)
}
"""
        for group in ("a", "b", "skip", "z"):
            directory = self.work / "tree" / group
            directory.mkdir(parents=True)
            (directory / "pick").write_text(group)
            (directory / "pick-too-big").write_bytes(b"A" * 9)
            (directory / "other").write_text("hidden")
        self.build(source)
        self.assertEqual(self.run_program(), b"!a,!b,!z\n3\n")
        self.reject(source.replace(",accept,visit", ",visit,accept"))
        self.reject(source.replace(",accept,visit", ",accept"))
        self.reject(source.replace("->Bool !{}", "->Bool !{io}"))
        self.reject(source.replace("rule:Policy,name", "rule:usize,name")
                    .replace("rule.excluded", '"skip"'))
        self.reject(source.replace("print_bytes(rule.prefix)", "err_bytes(rule.prefix)"))

    def test_indexed_strings_copy_across_updates(self):
        source = """
fn main(in input:[u8])->Unit !{io,alloc,state} = {
  let items=strings()
  text_set(items,usize_max(),"")
  text_set(items,80,input)
  let before=text_get(items,80)
  text_set(items,80,"replacement")
  let b=buffer()
  text_append(b,items,80)
  text_append(b,items,99999)
  text_set(items,80,"")
  print_num(text_length(items,80))
  print_num(text_length(items,usize_max()))
  print_num(text_get(items,34).len)
  buf_write(b)
  print_bytes(before)
}
"""
        self.build(source)
        data = b"\0\xffab" * 11000
        self.assertEqual(self.run_program(data=data), b"0\n0\n0\nreplacement" + data)
        self.reject(source.replace("alloc,state", "alloc"), reason=b"missing effect")
        self.reject("fn read(s:Strings)->Bytes !{state} = text_get(s,1)\nfn main()->Unit = ()",
                    reason=b"missing effect")
        self.build('fn main()->Unit = text_set(strings(),usize_max(),"overflow")')
        self.assertEqual(self.run_program(error=b"overflow"), b"")

    def test_constructors_do_not_inherit_primitive_effects_by_prefix(self):
        self.build("""
type map_item = {x:usize}
type Item = word_value(usize) | None
fn extract(item:Item)->usize !{} = match item { word_value(n) => n, None => 1 }
fn main()->usize !{} = extract(word_value(map_item(0).x))
""")
        self.assertEqual(self.run_program(), b"")

    def test_transitive_imports_distinguish_private_helpers(self):
        (self.work / "quiet.slop").write_text("pub fn quiet()->Unit = helper()\nfn helper()->Unit = ()")
        (self.work / "noisy.slop").write_text("pub fn noisy()->Unit = helper()\nfn helper()->Unit = print_num(7)")
        (self.work / "lib.slop").write_text("use noisy.{noisy}\npub fn run()->Unit = noisy()")
        source = """use quiet.{quiet}
use lib.{run}
fn pure()->Unit !{} = quiet()
fn main()->Unit !{io} = {
  pure()
  run()
}
"""
        path = self.work / "main.slop"
        path.write_text(source)
        self.build("", "--file", path)
        self.assertEqual(self.run_program(), b"7\n")
        path.write_text(source.replace("!{io}", "!{}"))
        error = self.reject("", "--file", path, reason=b"missing effect")
        self.assertIn(os.fsencode(path), error)

    def test_callers_must_cover_the_callback_and_the_walk(self):
        source = """fn visit(c:usize,p data:Bytes)->usize = {
  print_line(p)
  c
}
fn main()->usize !{fs,alloc,parallel,io} = sum_files("empty",0,1,1,visit)
"""
        (self.work / "empty").mkdir()
        self.build(source)
        self.assertEqual(self.run_program(), b"")
        labels = "fs,alloc,parallel,io"
        for missing in labels.split(","):
            with self.subTest(missing=missing):
                kept = ",".join(x for x in labels.split(",") if x != missing)
                self.reject(source.replace(labels, kept), reason=b"missing effect")
        pure = source.replace(",io}", "}").replace("print_line(p)", "()")
        self.build(pure)
        self.assertEqual(self.run_program(), b"")
        self.reject(pure.replace("->usize = {", "->usize !{io} = {"), reason=b"missing effect")

    def test_named_visitor_signature_and_context(self):
        visitor = "fn visit(c:usize,p data:Bytes)->usize = c\n"
        main = 'fn main()->usize = sum_files("files",0,1,0,visit)'
        for change in (
            main.replace("visit)", "unknown)"),
            main.replace("visit)", "true)"),
            main.replace("visit)", "if true then visit else visit)"),
            main.replace("0,visit)", "visit)"),
            main.replace("0,visit)", "true,visit)"),
            main.replace(" = sum_files", " = { let visit = 1\nsum_files") + " }",
        ):
            with self.subTest(main=change):
                self.reject(visitor + change)
        for replacement in ("c:usize", "c p:usize,data:Bytes", "c:usize,p:Bytes,data:Bool"):
            with self.subTest(params=replacement):
                self.reject(visitor.replace("c:usize,p data:Bytes", replacement) + main)
        self.reject(visitor.replace("->usize = c", "->Bool = true") + main)
        self.reject("fn sum_files()->usize = 1\nfn main()->usize = sum_files()")
        self.reject(SCANNER + visitor + 'fn compile(mut self:Compiler)->Unit = {\n'
                    '  let n = sum_files(".",0,1,1,visit)\n}', "--compiler")

    def test_mutable_handles_cannot_be_smuggled_into_a_context(self):
        for typ, ctor in (("Buffer", "buffer()"), ("Words", "words(4)"),
                          ("WordMap", "word_map()"), ("PathTree", 'scan_tree(".",0,1)')):
            for nested in (False, True):
                with self.subTest(typ=typ, nested=nested):
                    prefix = f"type Outer = {{x:Inner}}\ntype Inner = {{data:{typ}}}\n" if nested else ""
                    param, value = ("Outer", f"Outer(Inner({ctor}))") if nested else (typ, ctor)
                    self.reject(prefix + f"fn visit(c:{param},p data:Bytes)->usize = 1\n"
                                f'fn main()->usize = sum_files(".",0,1,{value},visit)',
                                reason=b"mutable")

    def test_dead_branches_and_helpers_cannot_hide_worker_operations(self):
        for action in (
            'err_line("bad")', 'report_error("bad",0)', "let x = stdin_is_pipe()",
            'let x = glob_test("*","abc",false)', 'let x = read_file("-")',
            "let x = argc()", "let x = monotonic_ms()", "let x = buffer()",
            'let x = sum_files(".",0,1,1,visit)',
        ):
            with self.subTest(action=action):
                self.reject(f"""
fn visit(c:usize,p data:Bytes)->usize = {{
  relay()
  c
}}
fn relay()->Unit = if false then {{ {action} }} else ()
fn main()->usize = sum_files(".",0,1,0,visit)
""", reason=b"visitor")

        # An io annotation cannot make a non-buffered service safe on a worker.
        self.reject("""
fn relay()->Unit !{io} = err_bytes("bad")
fn visit(c:usize,p data:Bytes)->usize !{io} = {
  relay()
  c
}
fn main()->usize = sum_files(".",0,1,0,visit)
""", reason=b"visitor")

    def test_grouped_output_and_single_evaluation_with_imported_visitor(self):
        (self.work / "worker.slop").write_text("""
pub type Query = {filter:Filter,prefix:Bytes}
pub type Filter = {pat:Pattern}
pub fn visit(self:Query,path data:Bytes)->usize !{io} = {
  print_bytes(self.prefix)
  print_bytes(path)
  write_byte(58)
  print_line(data)
  print_bytes(path)
  write_byte(58)
  print_num(data.len)
  if regex_test(self.filter.pat,data) then 1 else 0
}
""")
        entry = self.work / "main.slop"
        entry.write_text("""
use worker.{visit,Query,Filter}
fn root_path()->Bytes = { print_num(1)
  "files" }
fn flags()->usize = { print_num(2)
  0 }
fn jobs(s:Bytes)->usize = { print_num(3)
  parse_num(s) }
fn query()->Query = { print_num(4)
  Query(Filter(regex_compile("^keep",false)),">") }
fn main(in s:[u8])->Unit !{io,alloc,fs,parallel} =
  print_num(sum_files(root_path(),flags(),jobs(s),query(),visit))
""")
        self.build("", "--file", entry)
        pairs = []
        for i in range(96):
            path = f"files/group{i%8}/file{i}"
            file = self.work / path
            file.parent.mkdir(parents=True, exist_ok=True)
            data = b"" if i % 2 else b"keep" + b"!" * (75000 if i == 0 else 300)
            file.write_bytes(data)
            pairs.append((b">" + path.encode() + b":" + data, f"{path}:{len(data)}".encode()))
        for workers in (b"1", b"4"):
            with self.subTest(workers=workers):
                lines = self.run_program(data=workers).splitlines()
                self.assertEqual(lines[:4], [b"1", b"2", b"3", b"4"])
                self.assertEqual(lines[-1], b"48")
                # Any file order is valid. Both lines of a callback must stay together.
                body = lines[4:-1]
                self.assertEqual(len(body), 2 * len(pairs))
                self.assertCountEqual(zip(body[::2], body[1::2]), pairs)

    def test_worker_failure_preserves_output_from_before_the_fold(self):
        self.build("""
fn chunk(divisor:usize,part:Bytes,offset:usize)->usize = {
  print_line("unfinished")
  part.len/divisor
}
fn file(divisor:usize,name data:Bytes)->usize = chunk(divisor,data,0)
fn main(in src:[u8])->Unit = {
  let jobs = parse_num(arg(0))
  print_line("before")
  if arg(1)=="chunks" then print_num(sum_chunks(src,10,jobs,0,chunk))
  else print_num(sum_files("files",0,jobs,0,file))
}
""")
        for directory in ("one", "two"):
            path = self.work / "files" / directory
            path.mkdir(parents=True)
            (path / "part").write_bytes(b"x")
        # One small chunk uses the caller even when more workers were requested.
        for mode, data in (("chunks", b"x"), ("chunks", b"x" * 262144 + b"\ny"), ("files", b"")):
            for jobs in ("1", "4"):
                with self.subTest(mode=mode, length=len(data), jobs=jobs):
                    output = self.run_program(jobs, mode, data=data, error=b"division by zero")
                    # Chunks have an order, so a loop would print the first one's line too. Files have none.
                    self.assertEqual(output, b"before\nunfinished\n" if mode == "chunks" else b"before\n")

    @unittest.skipUnless(sys.platform.startswith("linux"), "sets the size of a pipe")
    def test_worker_failure_ends_the_program_even_if_nobody_reads(self):
        """After a failure, a full pipe cannot keep the process alive, even if the parent masked SIGALRM."""
        import fcntl
        self.build("""
fn chunk(limit:usize,part:Bytes,offset:usize)->usize = {
  assert(offset<limit,"second chunk")
  print_bytes(part[0..8000])
  1
}
fn main(in src:[u8])->Unit = {
  print_line("before")
  print_num(sum_chunks(src,10,parse_num(arg(0)),1,chunk))
}
""")
        for jobs in ("1", "4"):
            with self.subTest(jobs=jobs):
                reader, writer = os.pipe()
                fcntl.fcntl(writer, fcntl.F_SETPIPE_SZ, 4096)
                with open(reader, "rb") as output:
                    with open(writer, "wb") as full:
                        old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGALRM})
                        try:
                            program = subprocess.Popen([self.exe, jobs], stdin=subprocess.PIPE, stdout=full,
                                                       stderr=subprocess.PIPE)
                        finally:
                            signal.pthread_sigmask(signal.SIG_SETMASK, old)
                    try:
                        _, problem = program.communicate(b"x" * 262144 + b"\ny", timeout=3)
                    finally:
                        program.kill()
                        program.wait()
                    self.assertEqual((program.returncode, problem), (2, b"Slop runtime error: second chunk\n"))
                    text = output.read()
                    self.assertTrue(text.startswith(b"before\nx") and (b"before\n" + b"x" * 8000).startswith(text), text)

    def test_failed_traversal_sentinel_and_overflow(self):
        self.build("""
fn visit(c:usize,p data:Bytes)->usize = c
fn main()->Unit = {
  let value = if argc()==3 then usize_max() else usize_max()-1
  let total = sum_files(arg(0),512,parse_num(arg(1)),value,visit)
  print_num(if total==usize_max() then 1 else 0)
}
""")
        (self.work / "empty").mkdir()
        for part in ("a", "b"):
            folder = self.work / "files" / part
            folder.mkdir(parents=True)
            (folder / "input").touch()
        # Flag 512 follows descendant links. A failed read in one subtree
        # must not let the successful sibling's subtotal appear complete.
        for part in ("a", "b"):
            (self.work / "broken" / part).mkdir(parents=True)
        (self.work / "broken/a/input").touch()
        (self.work / "broken/b/bad").symlink_to("missing")
        for workers in ("1", "4"):
            with self.subTest(workers=workers):
                self.assertEqual(self.run_program("missing", workers), b"1\n")
                self.assertEqual(self.run_program("broken", workers), b"1\n")
                self.assertEqual(self.run_program("empty", workers), b"0\n")
                self.assertEqual(self.run_program("files/a/input", workers, "max", error=b"overflow"), b"")
                self.assertEqual(self.run_program("files", workers, error=b"overflow"), b"")


class NativeEffectTests(EffectChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_missing_effect_json_pinpoints_the_call_in_the_dependency(self):
        lib = self.work / "lib.slop"
        data = '// 🦕\r\npub fn deep()->Unit !{} = print_num(1)'.encode()
        lib.write_bytes(data)
        (self.work / "main.slop").write_text("use lib.{deep}\nfn main()->Unit !{io} = deep()")
        result = self.compile("", "--file", "main.slop", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        err = json.loads(result.stderr)
        start = data.index(b"print_num")
        self.assertEqual((err["code"], err["expected"], err["callee"]),
                         ("missing_effect", "io", "print_num"))
        self.assertEqual((err["file"], err["start"], err["end"]), (str(lib), start, start + 9))
        self.assertEqual(err["via"], ["lib.slop.deep", "print_num"])

    def test_effect_paths_cross_recursion_but_never_cycle(self):
        source = """fn main()->Unit !{} = a()
fn a()->Unit = b()
fn b()->Unit = {
  a()
  c()
}
fn c()->Unit = print_line("hi")
"""
        result = self.compile(source, "--json")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        info = json.loads(result.stderr)
        self.assertEqual(info["via"], ["main", "a", "b", "c", "print_line"])
        self.assertNotIn("via_truncated", info)
        self.reject(source, reason=b"missing effect io. Write !{io} after the result type of main "
                    b"instead of !{} (main -> a -> b -> c -> print_line)")
        # An explicit allowance is visible even for a pure implementation.
        alternate = source.replace('->Unit = print_line("hi")', '->Unit !{clock} = ()')
        info = json.loads(self.compile(alternate, "--json").stderr)
        self.assertEqual((info["expected"], info["via"]), ("clock", ["main", "a", "b", "c"]))

    def test_provider_chain_and_wide_call_graph(self):
        source = """type Get = fn()->usize !{}
fn call(f:Get)->usize = f()
fn main()->usize = call(now)
fn now()->usize = tick()
fn tick()->usize = monotonic_ms()
"""
        info = json.loads(self.compile(source, "--json").stderr)
        self.assertEqual((info["code"], info["actual"]), ("callback_effect", "clock"))
        self.assertEqual(info["via"], ["now", "tick", "monotonic_ms"])
        hops = "\n".join(f"fn f{i}()->Unit = f{i+1}()" for i in range(50))
        source = "fn main()->Unit !{} = f0()\n" + hops + "\nfn f50()->Unit = print_num(1)"
        info = json.loads(self.compile(source, "--json").stderr)
        self.assertTrue(info["via_truncated"])
        self.assertEqual(info["via"], ["main", *(f"f{i}" for i in range(15))])

    def test_environment_effect_survives_cycles_and_provider_checks(self):
        source = """fn main()->Unit !{io,alloc} = print_line(first(3))
fn first(n:usize)->Bytes = if n==0 then env_value("SLOP_TEST") else second(n-1)
fn second(n:usize)->Bytes = first(n)
"""
        rejected = self.compile(source, "--json")
        self.assertEqual((rejected.returncode, rejected.stdout), (1, b""))
        info = json.loads(rejected.stderr)
        self.assertEqual((info["expected"], info["via"]),
                         ("env", ["main", "first", "env_value"]))
        index = self.compile(source.replace(" !{io,alloc}", ""), "--index")
        self.assertEqual(index.returncode, 0, index.stderr)
        self.assertEqual({r["name"]: r["effects"] for r in json.loads(index.stdout)},
                         {"main": ["io", "alloc", "env"], "first": ["alloc", "env"],
                          "second": ["alloc", "env"]})
        callback = """type Read = fn()->Bytes !{alloc}
fn run(get:Read)->Unit = print_line(get())
fn main()->Unit = run(read_setting)
fn read_setting()->Bytes = env_value("SLOP_TEST")
"""
        info = json.loads(self.compile(callback, "--json").stderr)
        self.assertEqual((info["code"], info["actual"], info["via"]),
                         ("callback_effect", "env", ["read_setting", "env_value"]))


class PythonEffectTests(EffectChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


if __name__ == "__main__":
    unittest.main()
