"""Run ordinary Slop programs against both compilers' system interfaces."""

import errno
import gzip
from io import BytesIO
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent


class SystemChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.exe = self.work / "program"

    def compile(self, source):
        return subprocess.run(self.compiler, cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def build(self, source, *flags):
        result = self.compile(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap", *flags,
                        "-x", "c", "-", "-o", self.exe], cwd=self.work, input=result.stdout,
                       check=True, timeout=60)

    def invoke(self, *args, data=b"", stdin=None, status=0, stderr=b""):
        result = subprocess.run([self.exe, *args], cwd=self.work, stdin=stdin,
                                input=data if stdin is None else None, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, status, result.stderr)
        if stderr is None:
            self.assertTrue(result.stderr)
        else:
            self.assertEqual(result.stderr, stderr)
        return result.stdout

    def test_environment_is_explicit_and_preserves_bytes(self):
        self.build("""
fn main(in data:[u8])->Unit !{env,alloc,io} = {
  print_line(env_value("SLOP_TEST"))
  print_line(env_value("SLOP_TEST_MISSING"))
  print_line(env_value("SLOP_EMPTY"))
  print_line(env_value("SLOP_TEST=bad"))
  print_line(env_value(data))
  print_line(env_value(""))
  print_line(if stdout_is_tty() then "tty" else "pipe")
  flush_stdout()
}
""")
        # Use a synthetic environment, including a value that is not UTF-8.
        result = subprocess.run([self.exe], cwd=self.work, input=b"SLOP_TEST\0bad",
                                capture_output=True, timeout=10,
                                env={b"SLOP_TEST": b"a=\xff", b"SLOP_EMPTY": b""})
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, b"a=\xff\n\n\n\n\n\npipe\n", b""))

    def test_arguments_raw_streams_and_exit_status(self):
        self.build("""
fn main()->usize = {
  let start = monotonic_ms()
  print_line(working_dir())
  write_num(argc())
  for i in 0..argc() {
    write_byte(0)
    print_bytes(arg(i))
  }
  err_bytes("stderr")
  err_line(" only")
  let data = read_file("-")
  write_byte(0)
  print_bytes(data)
  if monotonic_ms() >= start && stdin_is_pipe() then 513 else 0
}
""")
        args = ["", "two words", "--literal", "🦕"]
        raw = b"\0\xff\r\n" + bytes(range(256)) * 19
        cwd = os.fsencode(self.work) + b"\n"
        expected = cwd + b"4\0" + b"\0".join(map(os.fsencode, args)) + b"\0" + raw
        self.assertEqual(self.invoke(*args, data=raw, status=1, stderr=b"stderr only\n"), expected)
        with tempfile.TemporaryFile() as regular:
            regular.write(raw)
            regular.seek(0)
            self.assertEqual(self.invoke(stdin=regular, status=1, stderr=b"stderr only\n"),
                             cwd + b"0\0" + raw)
        self.assertEqual(self.invoke(stdin=subprocess.DEVNULL, stderr=b"stderr only\n"), cwd + b"0\0")

    def test_file_and_stdin_are_independent(self):
        self.build("""
fn main(in src:[u8])->Unit = {
  let a = read_file(arg(0))
  let b = read_file(arg(1))
  let c = read_file(arg(2))
  print_num(c.len)
  print_bytes(read_prefix(arg(0),2))
  print_bytes(read_prefix(arg(0),100))
  print_bytes(read_prefix(arg(0),0))
  print_bytes(read_prefix("missing",5))
  print_bytes(read_prefix("fifo",5))
  print_bytes(b)
  print_bytes(src)
  print_bytes(a)
}
""")
        (self.work / "a b").write_bytes(b"a\0\xff")
        (self.work / "empty").touch()
        os.mkfifo(self.work / "fifo")
        # The entry-point stdin limit must not truncate a file read.
        size = 16 * 1024 * 1024 + 1
        with (self.work / "large").open("wb") as stream:
            stream.truncate(size)
        output = self.invoke("a b", "empty", "large", data=b"pipe")
        self.assertEqual(output, f"{size}\n".encode() + b"a\0a\0\xffpipea\0\xff")

    def test_chunk_size_limits_and_mixed_reads(self):
        self.build("""
fn main()->Unit !{io,fs,state,alloc} = {
  let a = stdin_chunk(7)
  let b = stdin_chunk(usize_max())
  let rest = buffer()
  print_num(read_into(rest,"-"))
  print_num(a.len)
  print_num(b.len)
  print_num(stdin_chunk(4).len)
  print_bytes(a)
  print_bytes(b)
  buf_write(rest)
}
""")
        data = bytes(range(256)) * 600
        for n in (0, 6, 7, 8, 65542, 65543, 65544, len(data)):
            a = min(7, n)
            b = min(65536, n - a)
            self.assertEqual(self.invoke(data=data[:n]), f"0\n{a}\n{b}\n0\n".encode() + data[:n])
        self.build("fn main()->Unit = print_bytes(stdin_chunk(0))")
        self.invoke(status=2, stderr=None)

    def test_transfer_of_shared_storage_and_binary_counts(self):
        self.build("""
fn main(in s:[u8])->Unit !{io,alloc,state} = {
  let b = buffer()
  let alias = b
  buf_append(b,s)
  let prior = buf_take_bytes(alias)
  print_num(buf_size(b))
  print_num(buf_take_bytes(b).len)
  buf_append(alias,"x")
  print_line(buf_take_bytes(b))
  for i in 0..prior.len+1 { print_num(count_byte(prior[i..prior.len],255)) }
  print_bytes(prior)
}
""")
        for data in (b"", b"\xff", bytes(range(256)) * 3, b"\x00" + b"\xff" * 257):
            counts = b"".join(b"%d\n" % data[i:].count(255) for i in range(len(data)+1))
            self.assertEqual(self.invoke(data=data), b"0\n0\nx\n" + counts + data)

    def test_bounded_search_matches_byte_offsets(self):
        self.build("""
fn main(in src:[u8])->Unit = {
  let key = arg(0)
  for i in 0..src.len+1 {
    print_num(find_byte(src,i,255))
    print_num(rfind_byte(src,i,255))
    print_num(find_bytes(src,i,key))
    print_num(find_any(src,i,key))
    print_num(skip_any(src,i,key))
    print_num(find_control(src,i,34,92))
    print_num(find_non_ascii(src,i))
  }
}
""")
        # Include the end offset and tails just to either side of a 32-byte chunk.
        for data in (b"", b"ab" * 15 + b'\xff"\\\0', b"\xff" * 65, bytes(range(256)),
                     b"ab" * 49 + b"c0123456789abcdefg",
                     b"a" * 129 + bytes([0x80]) + b"x" * 255 + bytes([0xfe, 0xff])):
            for key in (b"", b"a", b"ab", b"abc", b"abca", b"xyzbc", b"0123456789abcdefg"):
                with self.subTest(length=len(data), key=key):
                    actual = list(map(int, self.invoke(key, data=data).splitlines()))
                    expected = []
                    n = len(data)
                    for i in range(n + 1):
                        for j in (data.find(b"\xff", i), data.rfind(b"\xff", 0, i), data.find(key, i)):
                            expected.append(n if j == -1 else j)
                        expected.append(next((j for j in range(i, n) if data[j] in key), n))
                        expected.append(next((j for j in range(i, n) if data[j] not in key), n))
                        expected.append(next((j for j in range(i, n)
                                              if data[j] < 32 or data[j] in b'"\\'), n))
                        expected.append(next((j for j in range(i, n) if data[j] & 128), n))
                    self.assertEqual(actual, expected)

    def test_skip_range_handles_unaligned_slices_and_unsigned_endpoints(self):
        self.build("""
fn past(data:Bytes,i:usize,lo hi:u8)->usize !{} = skip_range(data,i,lo,hi)
fn main(in data:[u8])->Unit = {
  let lo = narrow(parse_num(arg(0)))
  let hi = narrow(parse_num(arg(1)))
  for i in 0..data.len+1 { print_num(past(data,i,lo,hi)) }
}
""")
        data = (bytes(range(256)) + b"7" * 131 + b"\x00" + b"X" * 63 +
                b"\xff" * 129 + b"\x00" * 65 + bytes(reversed(range(256))))
        for lo, hi in [(0, 0), (1, 127), (48, 57), (0, 127), (127, 128),
                       (128, 255), (0, 255), (255, 255), (201, 50)]:
            with self.subTest(lo=lo, hi=hi):
                got = list(map(int, self.invoke(str(lo), str(hi), data=data).splitlines()))
                expected = [len(data)] * (len(data) + 1)
                for i in reversed(range(len(data))):
                    expected[i] = expected[i+1] if lo <= data[i] <= hi else i
                self.assertEqual(got, expected)

    def test_every_unsigned_range_and_first_byte_in_slop(self):
        # In a sorted 0..255 slice a successful run ends just after hi.
        # Exercise all 16,777,216 triples, including reversed bounds.
        self.build("""
fn main(in data:[u8])->usize = {
  for lower in 0..256 {
    let lo = narrow(lower)
    for upper in 0..256 {
      let hi = narrow(upper)
      for i in 0..data.len {
        let expected = if lower<=i && i<=upper then upper+1 else i
        if skip_range(data,i,lo,hi)!=expected then { return 1 } else ()
      }
    }
  }
  0
}
""")
        self.assertEqual(self.invoke(data=bytes(range(256))), b"")

    def test_conversion_and_ordering(self):
        self.build("""
fn main(in src:[u8])->Unit = {
  let s = join_bytes(src,number_text(parse_num("00042")))
  print_bytes(s)
  write_byte(narrow(255))
  print_num(compare_bytes("a","aa"))
  print_num(compare_bytes(src,src))
  print_num(compare_bytes(src,"z"))
  print_line(if ascii_eq("SlOp","sLoP") && !ascii_eq("Ä","ä") then "yes" else "no")
  print_line(join_bytes(number_text(0),number_text(4294967295)))
}
""")
        self.assertEqual(self.invoke(data=b"\xff\0"), b"\xff\0" + b"42\xff0\n1\n2\nyes\n04294967295\n")

    def test_regex_offsets_anchors_and_globs(self):
        self.build("""
type Rule = {pattern:Pattern}
fn yes(v:Bool)->Unit = write_byte(if v then 49 else 48)
fn main()->Unit = {
  let r = Rule(regex_compile("[a-z]+[0-9]+",true))
  let s = "ABC42 -- next7!"
  print_num(regex_start(r.pattern,s,1))
  print_num(regex_end(r.pattern,s,1))
  print_num(regex_start(r.pattern,s,5))
  print_num(regex_end(r.pattern,s,5))
  print_num(regex_start(r.pattern,s,14))
  print_num(regex_end(r.pattern,s,14))
  yes(regex_test(r.pattern,"A1"))
  yes(regex_test(regex_compile("a",false),"A"))
  yes(regex_found(regex_compile("^n",false),s,9))
  yes(regex_found(regex_compile("$",false),s,s.len))
  yes(regex_found(r.pattern,s,s.len))
  yes(glob_test("*.SLOP","input.slop",true))
  yes(glob_test("*.SLOP","input.slop",false))
  yes(glob_test("a?c","abc",false))
}
""")
        self.assertEqual(self.invoke(), b"1\n5\n9\n14\n15\n15\n10010101")

    def test_collection_aliases_snapshots_and_growth(self):
        self.build("""
type Handle = Wrap(Buffer)
type State = {buffered:Buffer,index:Words,lookup:WordMap}
fn fill(state:State)->Unit = {
  for i in 0..2048 {
    buf_push(state.buffered,narrow(i%256))
    word_push(state.index,i)
    map_put(state.lookup,number_text(i),i)
  }
}
fn main(in src:[u8])->Unit = {
  let b = buffer()
  let v = words(2)
  let m = word_map()
  match Wrap(b) { Wrap(alias) => buf_append(alias,src) }
  let original = buf_bytes(b)
  buf_clear(b)
  word_set(v,1,17)
  map_put(m,original,0)
  let first = map_key(m,0)
  fill(State(b,v,m))
  map_put(m,"123",9)
  print_num(buf_size(b))
  buf_write(b)
  let saved = buf_bytes(b)
  buf_clear(b)
  buf_append(b,"changed")
  print_bytes(original)
  print_bytes(saved)
  print_num(word_len(v))
  print_num(word_pop(v))
  // Each pop changes the next operand. Reordering would underflow.
  print_num(word_pop(v)-word_pop(v))
  word_truncate(v,2)
  print_num(word_get(v,0))
  print_num(word_get(v,1))
  print_num(map_len(m))
  print_line(first)
  print_line(map_key(m,124))
  print_num(map_get(m,"123"))
  print_line(if map_has(m,src) && !map_has(m,"absent") then "ok" else "bad")
  print_num(map_get(m,"absent"))
  let mut errors = 0
  for i in 0..2048 {
    let key = map_key(m,i+1)
    let expected = if i==123 then 9 else i
    if key!=number_text(i) || map_get(m,key)!=expected then { errors = errors+1 } else ()
  }
  print_num(errors)
}
""")
        src = b"a\0b"
        data = bytes(range(256)) * 8
        self.assertEqual(self.invoke(data=src), b"2048\n" + data + src + data +
                         b"2050\n2047\n1\n0\n17\n2049\n" + src + b"\n123\n9\nok\n0\n0\n")

    def test_tree_metadata_and_prefetch(self):
        root = self.work / "tree"
        root.mkdir()
        for d in ("empty", ".secret", "sub", "onlyhidden"):
            (root / d).mkdir()
        (root / ".secret/file").touch()
        (root / "onlyhidden/.child").touch()
        (root / "sub/raw").write_bytes(b"\0\xff\n")
        (root / "hard").hardlink_to(root / "sub/raw")
        (root / "sub/cycle").symlink_to("..")
        (root / "dangling").symlink_to("missing")
        for i in range(32):
            directory = root / f"group {i}"
            directory.mkdir()
            (directory / "🐉").write_bytes(bytes([i]) * i)
        paths = [root, *root.rglob("*")]
        self.build("""
fn main()->Unit = {
  let tree = scan_tree("tree",parse_num(arg(0)),parse_num(arg(1)))
  for i in 0..tree_len(tree) {
    print_line(tree_path(tree,i))
    print_line(tree_name(tree,i))
    print_num(tree_parent(tree,i))
    print_num(tree_depth(tree,i))
    print_num(tree_kind(tree,i))
    print_num(tree_error(tree,i))
    print_num(tree_size(tree,i))
    print_num(tree_blocks(tree,i))
    print_num(tree_links(tree,i))
    print_num(tree_mode(tree,i))
    print_num(if tree_empty(tree,i) then 1 else 0)
    print_num(tree_dev(tree,i))
    print_num(tree_inode(tree,i))
    let data = tree_bytes(tree,i)
    print_num(data.len)
    print_bytes(data)
  }
}
""")
        for flags, workers in ((4 + 8, 1), (4 + 8, 4), (4 + 8 + 32, 0)):
            with self.subTest(flags=flags, workers=workers):
                rows = BytesIO(self.invoke(str(flags), str(workers)))
                seen, identity = [], {}
                for _ in paths:
                    path = self.work / os.fsdecode(rows.readline().removesuffix(b"\n"))
                    self.assertIn(path, paths)
                    self.assertEqual(rows.readline(), os.fsencode(path.name) + b"\n")
                    parent = int(rows.readline())
                    if path == root:
                        self.assertEqual((len(seen), parent), (0, 0))
                    else:
                        self.assertLess(parent, len(seen))
                        self.assertEqual(seen[parent], path.parent)
                    seen.append(path)
                    info = path.lstat()
                    kind = 3 if stat.S_ISLNK(info.st_mode) else 2 if stat.S_ISDIR(info.st_mode) else 1
                    empty = (kind == 1 and not info.st_size) or (kind == 2 and not any(path.iterdir()))
                    self.assertEqual([int(rows.readline()) for _ in range(8)], [
                        len(path.relative_to(root).parts), kind, 0, info.st_size,
                        info.st_blocks, info.st_nlink, info.st_mode, int(empty),
                    ], path)
                    # On 32-bit targets wide filesystem IDs may be interned.
                    pair = int(rows.readline()), int(rows.readline())
                    key = info.st_dev, info.st_ino
                    self.assertEqual(identity.setdefault(key, pair), pair)
                    data = path.read_bytes() if kind == 1 else b""
                    self.assertEqual(int(rows.readline()), len(data))
                    self.assertEqual(rows.read(len(data)), data)
                self.assertFalse(rows.read())
                self.assertCountEqual(seen, paths)
                self.assertEqual(len(set(identity.values())), len(identity))
                if flags & 32:
                    self.assertEqual(seen, sorted(paths, key=os.fsencode))

    def test_tree_filters_and_missing_root(self):
        root = self.work / "tree"
        (root / ".git").mkdir(parents=True)
        names = {"shown", "git", "ignore", "fd", "rg"}
        for name in names:
            (root / name).touch()
        for filename, pattern in ((".gitignore", "git"), (".ignore", "ignore"),
                                  (".fdignore", "fd"), (".rgignore", "rg")):
            (root / filename).write_text(pattern + "\n")
        self.build("""
fn main()->Unit = {
  let t = scan_tree(arg(0),parse_num(arg(1)),3)
  for i in 0..tree_len(t) {
    if tree_error(t,i)==0 then print_line(tree_name(t,i))
    else {
      print_num(tree_kind(t,i))
      print_num(tree_error(t,i))
      print_line(error_text(tree_error(t,i)))
    }
  }
}
""")
        for flags, excluded in ((1, set()), (3, {"git", "ignore"}),
                                (19, {"git", "ignore", "fd"}), (67, {"git", "ignore", "rg"})):
            with self.subTest(flags=flags):
                self.assertCountEqual(self.invoke("tree", str(flags)).decode().splitlines(),
                                      {"tree"} | (names - excluded))
        kind, err, reason = self.invoke("missing", "0").splitlines()
        self.assertEqual((int(kind), int(err)), (0, errno.ENOENT))
        self.assertTrue(reason)

    def test_unpack(self):
        data = b"raw bytes\0\xff\n"
        self.build("fn main(in src:[u8])->Unit = print_bytes(unpack(src))",
                   f"-DSLOP_UNPACK_LIMIT={2 * len(data)}")
        for raw in (b"", data):
            self.assertEqual(self.invoke(data=raw), raw)

        def zstd(raw):
            # Single-segment frame with one final literal block, up to 255 bytes.
            return (bytes.fromhex("28 b5 2f fd 20") + bytes([len(raw)]) +
                    (len(raw) * 8 + 1).to_bytes(3, "little") + raw)

        for codec, encode in (("gzip", gzip.compress), ("zstd", zstd)):
            with self.subTest(codec=codec):
                encoded = encode(data)
                probe = subprocess.run([self.exe], input=encoded, capture_output=True, timeout=10)
                unavailable = f"Slop runtime error: {codec} decoder unavailable\n".encode()
                if probe.returncode == 2 and probe.stderr == unavailable:
                    self.assertFalse(probe.stdout)
                    self.skipTest(f"no {codec} decoder for this C target")
                self.assertEqual((probe.returncode, probe.stdout, probe.stderr), (0, data, b""))
                # The limit applies across members, including empty ones.
                self.assertEqual(self.invoke(data=encoded + encode(b"") + encoded), data * 2)
                for bad in (encoded[:-1], encoded * 2 + encode(b"x"), encode(data * 2 + b"x")):
                    self.assertEqual(self.invoke(data=bad, status=2, stderr=None), b"")

    def test_checked_failures(self):
        # Compile once and select one failing path per fresh process.
        cases = [
            "print_line(arg(argc()))",
            'print_line(read_file("missing"))',
            "print_line(read_file(src))",
            "write_byte(narrow(256))",
            'print_num(parse_num(""))',
            'print_num(parse_num("12a3"))',
            'print_num(parse_num("18446744073709551616"))',
            'print_num(find_byte("",1,0))',
            'print_num(find_bytes("hi",3,""))',
            'print_num(rfind_byte("hi",3,105))',
            'print_num(skip_any("",1,""))',
            'print_num(skip_range("",1,200,50))',
            'print_num(find_any("",1,"x"))',
            'print_num(find_control("",1,0,1))',
            'print_num(find_non_ascii("",1))',
            'print_num(regex_start(regex_compile("[",false),"",0))',
            'print_num(regex_end(regex_compile(src,false),"",0))',
            'print_num(regex_end(regex_compile("$",false),"",1))',
            'print_num(if glob_test("a",src,true) then 1 else 0)',
            "print_num(word_get(words(1),1))",
            "word_set(words(0),0,0)",
            "print_num(word_pop(words(0)))",
            "word_truncate(words(1),2)",
            "print_line(map_key(word_map(),0))",
            'print_line(tree_path(scan_tree("existing",0,1),1))',
        ]
        dispatch = "\n".join(f"if i=={i} then {call} else ()" for i, call in enumerate(cases))
        self.build("fn main(in src:[u8])->Unit = {\nlet i=parse_num(arg(0))\n" + dispatch + "\n}")
        (self.work / "existing").write_bytes(b"do not accept a truncated filename")
        for i, call in enumerate(cases):
            with self.subTest(call=call):
                self.assertEqual(self.invoke(str(i), data=b"existing\0junk", status=2, stderr=None), b"")

    def test_opaque_handles_and_exact_primitive_types(self):
        for bad in [
            "fn f()->Buffer = 0", "fn f()->Buffer = Buffer()", "fn f()->Words = buffer()",
            "fn f()->Unit = word_push(buffer(),0)", "fn f()->Unit = buf_push(words(0),1)",
            "fn f()->usize = tree_len(words(0))", "fn f()->Bytes = map_key(buffer(),0)",
            "fn f()->Bool = regex_test(0,\"\")", "fn f()->Bool = words(0)==words(0)",
            "fn f()->usize = buffer().len", "fn f()->Bytes = arg(true)",
            "fn f()->Unit = write_byte(256)", "fn argc()->usize = 7",
            "type Buffer = {raw:usize}",
        ]:
            with self.subTest(bad=bad):
                result = self.compile(bad + "\nfn main()->Unit = ()")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(result.stdout)
                self.assertIn(b"compile", result.stderr)


class NativeSystemTests(SystemChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]


class PythonSystemTests(SystemChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


if __name__ == "__main__":
    unittest.main()
