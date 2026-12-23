"""Maps that keep the number of each entry beside its key find the same entries."""

import os
from pathlib import Path
import random
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.sources import compiler_path

ROOT = Path(__file__).resolve().parents[1]
# Each input line is a key. The program looks up the line itself, the stored
# key and every part of the stored key, in two maps with the entries in
# opposite order.
PARTS = r"""
fn same(m:WordMap,k:Bytes)->usize = map_get(m,join_bytes(k,""))
fn main()->Unit = {
  let data=read_file("-")
  let here=word_map()
  let there=word_map()
  let mut start=0
  while start<data.len decreases data.len-start {
    let stop=find_byte(data,start,10)
    map_put(here,data[start..stop],map_len(here)+1)
    start=stop+1
  }
  for i in 0..map_len(here) { map_put(there,map_key(here,map_len(here)-1-i),i+1000000) }
  let mut sum=0
  for i in 0..map_len(here) {
    let k=map_key(here,i)
    assert(map_get(here,k)==i+1,"own key")
    assert(map_get(there,k)==map_len(here)-1-i+1000000,"key of the other map")
    assert(map_get(here,map_key(there,map_len(here)-1-i))==i+1,"key of the newer map")
    for a in 0..k.len+1 {
      for b in a..k.len+1 {
        let part=k[a..b]
        assert(map_get(here,part)==same(here,part),"part of a key")
        sum=sum+map_get(here,part)
      }
    }
  }
  map_add(here,map_key(here,0),41)
  print_num(map_get(here,map_key(here,0)))
  print_num(sum)
  scratch {
    let brief=word_map()
    for i in 0..100 { map_put(brief,number_text(i),i) }
    for i in 0..100 { assert(map_get(brief,map_key(brief,i))==i && map_get(brief,number_text(i))==i,"short-lived map") }
    map_put(here,map_key(brief,99),7)
  }
  print_num(map_get(here,"99"))
}
"""


class NumberedKeyTests(unittest.TestCase):
    def test_every_key_and_part_is_found_as_before(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        made = subprocess.run([compiler_path()], input=PARTS.encode(), capture_output=True, timeout=30)
        self.assertEqual((made.returncode, made.stderr), (0, b""))
        rng = random.Random(7)
        lines = {b"", b"a", b"12345678", b"1234567812345678"}
        # Bytes that look like the number of an entry come before an aligned part.
        lines |= {bytes([n, 0, 0, 0, 0, 0, 0, 0]) + tail for n in range(1, 9) for tail in (b"a", b"12345678")}
        while len(lines) < 1500:
            lines.add(bytes(rng.choice(b"ab\0\1\2") for _ in range(rng.randrange(28))))
        lines = sorted(lines)
        rng.shuffle(lines)
        numbers = {line: i for i, line in enumerate(lines, 1)}
        total = sum(numbers.get(line[a:b], 0) for line in lines for a in range(len(line)+1) for b in range(a, len(line)+1))
        want = b"%d\n%d\n7\n" % (42, total)
        for flags in ([], ["-DSLOP_NUMBERED_KEYS"]):
            with self.subTest(flags=flags):
                exe = work / "program"
                subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                                "-pthread", *flags, "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", exe],
                               input=made.stdout, check=True, timeout=60)
                done = subprocess.run([exe], input=b"".join(line + b"\n" for line in lines), capture_output=True, timeout=60)
                self.assertEqual((done.returncode, done.stderr, done.stdout), (0, b"", want))


if __name__ == "__main__":
    unittest.main()
