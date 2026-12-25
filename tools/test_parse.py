"""Compare std.parse and std.lines with Python on every short text and on random ones."""

import itertools
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).absolute()
WIDTHS = {"i8": 8, "i16": 16, "i32": 32, "i64": 64, "isize": 64, "u8": 8, "u16": 16, "u32": 32, "u64": 64, "usize": 64}

# Byte 255 ends each text, and a line break ends each answer.
NUMBERS = """use std.parse.{parse_nums,try_parse_num,try_parse_nums}

fn list[T](text:Bytes)->Unit = match try_parse_nums[T](text) {
  Ok(found) => {
    for i in 0..found.len {
      write_num(found[i])
      write_byte(32)
    }
    print_line("")
  },
  Err(bad) => {
    print_bytes(bad.reason)
    print_bytes("@")
    print_num(bad.at)
  }
}

fn pure[T](text:Bytes)->Result[T,Bytes] !{} = try_parse_num[T](text)

fn one[T](text:Bytes)->Unit = match pure[T](text) {
  Ok(n) => print_num(n),
  Err(reason) => print_line(reason)
}

fn show[T](job text:Bytes)->Unit =
  if job=="list" then list[T](text)
  else if job=="one" then one[T](text)
  else {
    let found=parse_nums[T](text)
    for i in 0..found.len { print_num(found[i]) }
    print_line("end")
  }

fn main(in src:[u8])->Unit = {
  let mut at=0
  while at<src.len decreases src.len-at {
    let end=find_byte(src,at,255)
    let text=src[at..end]
    let kind=arg(1)
    TYPES
    at=end+1
  }
}
""".replace("TYPES", " else ".join(f'if kind=="{name}" {{ show[{name}](arg(0),text) }}' for name in WIDTHS))

LINES = """use std.lines.{next_line}

fn main(in src:[u8])->Unit = {
  let mut at=0
  while at<src.len decreases src.len-at {
    let end=find_byte(src,at,255)
    let mut rest=src[at..end]
    while rest.len>0 decreases rest.len {
      let line=next_line(mut rest)
      for i in 0..line.len { write_byte(if line[i]==13 then 67 else line[i]) }
      write_byte(124)
      write_num(rest.len)
      write_byte(32)
    }
    let after=next_line(mut rest)
    write_num(after.len+rest.len)
    print_line("")
    at=end+1
  }
}
"""

# A verified program can loop over lines because the contract says that rest gets shorter.
# The long proof repeats the whole contract, so a weaker one fails here.
COMMENTS = """use std.lines.{next_line}

fn comments(src:Bytes)->usize !{state}
  ensures out<=src.len
= {
  let mut rest=src
  let mut n=0
  while rest.len>0
    invariant n+rest.len<=src.len
    decreases rest.len
  {
    let before=rest
    let line=next_line(mut rest)
    prove !contains(line,10)
    prove (before==line && rest.len==0) || before==concat(line,concat("\\r\\n",rest)) ||
      (before==concat(line,concat("\\n",rest)) && (line.len==0 || line[line.len-1]!=13))
    if line.len>0 && line[0]==35 { n=n+1 }
  }
  n
}

fn main(in src:[u8])->usize
  ensures out<=1
= if comments(src)>0 then 0 else 1
"""

BODY = """use std.lines.{next_line}

fn main(in src:[u8])->Unit
  ensures stdout.len<=src.len && stdout==src[src.len-stdout.len..src.len]
= {
  let mut rest=src
  while rest.len>0
    invariant rest.len<=src.len && rest==src[src.len-rest.len..src.len]
    decreases rest.len
  {
    let line=next_line(mut rest)
    if line.len==0 { break }
  }
  print_bytes(rest)
}
"""


def limits(kind):
    bits = WIDTHS[kind]
    return (0, 2**bits - 1) if kind[0] == "u" else (-2**(bits - 1), 2**(bits - 1) - 1)


def read(kind, word):
    """An unsigned type has no negative numbers, so it takes no minus sign, even in -0."""
    if not re.fullmatch(rb"-?[0-9]+", word):
        return "not an integer"
    low, high = limits(kind)
    fits = low <= int(word) <= high and not (low == 0 and word[:1] == b"-")
    return int(word) if fits else "integer out of range"


def read_all(kind, text):
    found = ""
    for word in re.finditer(rb"[^\t-\r ]+", text):
        value = read(kind, word[0])
        if isinstance(value, str):
            return f"{value}@{word.start()}"
        found += f"{value} "
    return found


def texts(alphabet, longest):
    return [bytes(text) for size in range(longest + 1) for text in itertools.product(alphabet, repeat=size)]


class ParseTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="slop parse ")))
        cls.numbers = cls.build("numbers", NUMBERS)

    @classmethod
    def slop(cls, *arguments, **options):
        return subprocess.run([ROOT / "slop", *arguments], capture_output=True, env=dict(os.environ, SLOPC=str(SLOPC)), **options)

    @classmethod
    def build(cls, name, text):
        source = cls.work / f"{name}.slop"
        source.write_text(text)
        run = cls.slop("build", "--no-verify", source, "-o", cls.work / name)
        if run.returncode:
            raise AssertionError(run.stderr.decode())
        return cls.work / name

    def answers(self, program, cases, *arguments):
        run = subprocess.run([program, *arguments], input=b"".join(case + b"\xff" for case in cases), capture_output=True)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        found = run.stdout.decode().split("\n")
        self.assertEqual((len(found), found.pop()), (len(cases) + 1, ""))
        return found

    def compare(self, kind, cases):
        for job, expect in (("list", read_all), ("one", lambda *case: str(read(*case)))):
            wrong = [(job, case, answer, expect(kind, case)) for case, answer in zip(cases, self.answers(self.numbers, cases, job, kind))
                     if answer != expect(kind, case)]
            self.assertEqual(wrong[:5], [])

    def test_every_short_text(self):
        for kind in ("i8", "u8", "i64", "u64"):
            with self.subTest(kind):
                self.compare(kind, texts(b"0129- \nx", 5))

    def test_every_byte(self):
        # A NUL, a byte order mark and a no-break space are part of a word. UTF-16 is not a list of digits.
        cases = [text for byte in range(255) for text in (bytes([byte]), bytes([53, byte]), bytes([byte, 53]), bytes([53, byte, 54]))]
        for kind in WIDTHS:
            with self.subTest(kind):
                self.compare(kind, [*cases, b"\xef\xbb\xbf5", b"5\xc2\xa06", b"5\0 \0006\0"])

    def test_long_texts(self):
        for kind in WIDTHS:
            with self.subTest(kind):
                self.compare(kind, [b"0" * 2000 + b"7", b"9" * 2000, b"9" * 2000 + b"x", b"7 " * 2000, b"7 " * 2000 + b"x",
                                    b"\n" * 2000 + b"-", b" " * 2000])

    def test_the_limits_of_every_type(self):
        for kind in WIDTHS:
            cases = [b"%s%s%d%s" % (sign, zeros, number, end)
                     for limit in map(abs, limits(kind))
                     for number in {max(0, limit * scale // 10 + step) for scale in (1, 10, 11, 100) for step in range(-11, 12)}
                     for sign in (b"", b"-", b"+", b"--") for zeros in (b"", b"000", b"0" * 40) for end in (b"", b"x")]
            with self.subTest(kind):
                self.compare(kind, cases)
                low, high = limits(kind)
                self.assertEqual(self.answers(self.numbers, [b"%d\r\n%d" % (low, high)], "list", kind), [f"{low} {high} "])

    def test_random_lists(self):
        choose = random.Random(7)
        for kind in WIDTHS:
            low, high = limits(kind)
            cases = []
            for _ in range(1500):
                words = [b"%d" % choose.choice((choose.randint(low, high), choose.randint(-9, 9), choose.randint(2 * low - 1, 2 * high)))
                         for _ in range(choose.randrange(9))]
                if words and choose.random() < 0.3:
                    words.insert(choose.randrange(len(words)), choose.choice((b"1.5", b"1,2", b"0x10", b"1_0", b"5-", b"1e3", b"-")))
                cases.append(b"".join(word + bytes(choose.choices(b" \t\n\v\f\r", k=choose.randint(1, 3))) for word in words))
            with self.subTest(kind):
                self.compare(kind, cases)

    def test_the_stopping_version_names_the_place(self):
        for text, reason in ((b"1 2 x3", "not an integer at byte 4"), (b"\n\n70000 x", "integer out of range at byte 2")):
            run = subprocess.run([self.numbers, "stop", "u16"], input=text, capture_output=True, text=False)
            self.assertEqual((run.returncode, run.stdout, run.stderr.decode()), (2, b"", f"Slop runtime error: {reason}\n"))
        run = subprocess.run([self.numbers, "stop", "u16"], input=b"5 6\n\xff", capture_output=True)
        self.assertEqual((run.returncode, run.stdout), (0, b"5\n6\nend\n"))

    def test_lines(self):
        program = self.build("lines", LINES)
        choose = random.Random(9)
        cases = [*texts(b"a\r\n", 7), *(bytes(choose.choices(b"ab \0\r\n", k=choose.randrange(200))) for _ in range(500))]
        for case, answer in zip(cases, self.answers(program, cases)):
            expected, left = "", len(case)
            for line in re.findall(rb"[^\n]*\n|[^\n]+", case):
                left -= len(line)
                expected += re.sub(rb"\r?\n\Z", b"", line).decode().replace("\r", "C") + f"|{left} "
            self.assertEqual(answer, expected + "0", case)

    def test_the_line_proof(self):
        run = self.slop("check", "--no-z3", "--library", "next_line", ROOT / "std/lines.slop", text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("verified source", run.stdout)
        for name, text in (("comments", COMMENTS), ("body", BODY)):
            source = self.work / f"{name}.slop"
            source.write_text(text)
            run = self.slop("check", "--no-z3", source, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_the_example_counts_from_the_start_of_the_input(self):
        program = self.work / "line_totals"
        self.slop("build", "--no-verify", ROOT / "examples/line_totals.slop", "-o", program, check=True)
        for text, code, out, error in ((b"1 2 3\r\n-5 5\n\n10 -20", 0, "6\n0\n0\n-10\n", ""), (b"", 0, "", ""),
                                       (b"5\xff6", 1, "", "not an integer at byte 0\n"), (b"1 2\r\n3 x4\n", 1, "3\n", "not an integer at byte 7\n"),
                                       (b"\n9223372036854775808", 1, "0\n", "integer out of range at byte 1\n")):
            run = subprocess.run([program], input=text, capture_output=True)
            self.assertEqual((run.returncode, run.stdout.decode(), run.stderr.decode()), (code, out, error))


if __name__ == "__main__":
    unittest.main()
