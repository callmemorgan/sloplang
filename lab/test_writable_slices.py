"""The verifier has no rule for writable slices, so every route must refuse them."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from lab.focus_proof import Failure
from tools.certify import certify


ROOT = Path(__file__).resolve().parents[1]
MESSAGE = "a writable slice has no proof rule yet"
PUT = "pub fn put(mut xs:[u8],i:usize,x:u8)->Unit !{state} requires i<xs.len ensures xs[i]==x = xs.set(i,x)\n"


class WritableSlices(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.entry = self.work / "main.slop"

    def refuse(self, source, *command):
        self.entry.write_text(source)
        run = subprocess.run([ROOT / "slop", *command, "--json"], capture_output=True, timeout=60,
                             env=dict(os.environ, SLOPC=str(compiler_path())))
        self.assertEqual((run.returncode, run.stdout), (1, b""), run.stderr)
        issue = json.loads(run.stderr)
        self.assertEqual((issue["code"], issue["message"]), ("unsupported_operation", MESSAGE))
        self.assertEqual(source[issue["start"]:issue["end"]], "mut xs:[u8]")

    def test_every_route_names_the_parameter(self):
        call = PUT + "fn main()->Unit = {\n let mut v=Vec[u8]()\n v.push(1)\n put(mut v,0,7)\n}\n"
        # A wrong body and a missing contract come after the refusal.
        for source in (call, call.replace("xs[i]==x", "xs[i]!=x"), call.replace("ensures xs[i]==x", "")):
            for options in ((), ("--no-z3",)):
                self.refuse(source, "check", self.entry, *options)
        self.refuse(PUT, "focus", "put", "--file", self.entry, "--prove")
        self.refuse(PUT, "wasm", "--library", "put", self.entry, "-o", self.work / "put.wasm")
        self.refuse("fn get(mut xs:[u8])->usize ensures out==xs.len = xs.len\n"
                    "fn main()->Unit = {\n let mut b=byte_vec()\n print_num(get(mut b))\n}\n", "check", self.entry)

    def test_a_proved_module_cannot_contain_one(self):
        self.entry.write_text(PUT)
        with self.assertRaisesRegex(Failure, MESSAGE):
            certify(self.entry, compiler=compiler_path(), library="put", output=self.work / "put.proof")
        self.assertFalse((self.work / "put.proof").exists())


if __name__ == "__main__":
    unittest.main()
