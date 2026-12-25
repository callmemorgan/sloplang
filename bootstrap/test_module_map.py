"""A native module map must identify the C from the same compilation."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path


ROOT = Path(__file__).resolve().parents[1]
FLAGS = ("--no-verify", "--json", "--module-map")


class ModuleMap(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="module map "))).resolve()
        self.compiler = compiler_path()
        self.env = dict(os.environ, SLOP_FOCUS_EXE=os.fspath(self.compiler))
        self.entry = self.root/"main.slop"
        self.helper = self.root/"numbers.slop"
        self.entry.write_text('use numbers.{Pair,pair}\nfn main()->usize = pair(0).first\n')
        self.helper.write_text("""// 𝄞 and é make the byte offsets differ from character offsets.
pub type Pair = {first:usize,last:usize}
pub fn pair(x:usize)->Pair !{}
  ensures out.first==x && out.last==10
= Pair(x,10)
""")

    def invoke(self, *args, status=0):
        run = subprocess.run([self.compiler, *args], stdin=subprocess.DEVNULL, capture_output=True,
                             cwd=self.root, env=self.env, timeout=20)
        self.assertEqual(run.returncode, status, (args, run.stderr[:512]))
        if status:
            self.assertFalse(run.stdout)
            return run.stderr
        self.assertFalse(run.stderr)
        return run.stdout

    def parts(self, record, *, library=False):
        code = record["candidate_c"].encode()
        for file in record["modules"]:
            self.assertEqual(Path(file["path"]).read_bytes(), file["source"].encode())
        ranges = record["module_map"]
        self.assertEqual(ranges["version"], 1)
        pos = ranges["prefix"]
        self.assertTrue(code[:pos].endswith(b"sizeof(s)-1})\n"))
        pieces = [[] for _ in record["modules"]]
        for owner, start, end in ranges["parts"]:
            self.assertEqual(start, pos)
            self.assertTrue(0 <= owner < len(pieces) and start < end <= len(code))
            pieces[owner].append(code[start:end])
            pos = end
        self.assertEqual(pos, ranges["end"])
        if library:
            self.assertEqual(pos, len(code))
        else:
            self.assertTrue(code[pos:].startswith((b"int main(", b'#include "program_input.h"')))
        return pieces

    def test_types_prototypes_guards_and_bodies_match_the_standalone_library(self):
        for target in ("native", "wasm32-wasi"):
            args = ("--file", self.entry, "--target", target)
            raw = self.invoke("--no-verify", *args)
            mapped = json.loads(self.invoke(*FLAGS, *args))
            self.assertEqual(mapped["verification"], "disabled")
            self.assertEqual(mapped["target"], target)
            self.assertEqual(mapped["candidate_c"].encode(), raw)
            self.assertEqual([Path(x["path"]) for x in mapped["modules"]], [self.entry, self.helper])
            main, helper = self.parts(mapped)
            self.assertEqual(len(main), 3)
            self.assertEqual(len(helper), 4)
            self.assertIn(b"ty_1_Pair", helper[0])
            self.assertIn(b"sl_1_pair(", helper[1])
            self.assertIn(b"#define slop_body_1_pair", helper[2])
            self.assertIn(b"slop_body_1_pair(", helper[3])
            proof = json.loads(self.invoke("--focus", "pair", "--file", self.helper, "--json",
                                           "--proof-library", "--target", target))
            self.assertEqual(proof["usize_bits"], mapped["usize_bits"])
            standalone, = self.parts(proof, library=True)
            self.assertEqual([p.replace(b"_0_", b"_1_") for p in standalone], helper)

    def test_real_imports_arrays_callbacks_recursion_and_input_drivers(self):
        for file in ("service", "routes", "parity", "steps", "trees", "parallel_count",
                     "parallel_echo", "supervised_count", "readings", "first_line"):
            with self.subTest(file=file):
                args = ("--file", ROOT/f"examples/contracts/{file}.slop", "--root", ROOT/"examples/contracts")
                ordinary = self.invoke("--no-verify", *args)
                mapped = json.loads(self.invoke(*FLAGS, *args))
                self.assertEqual(mapped["candidate_c"].encode(), ordinary)
                self.parts(mapped)
                ranges = {(start, end): mapped["modules"][owner]["path"]
                          for owner, start, end in mapped["module_map"]["parts"]}
                index = json.loads(self.invoke("--index", "--no-verify", "--json", *args))
                self.assertTrue(index)
                for item in index:
                    self.assertEqual(ranges[item["c_start"], item["c_end"]], item["file"])

    def test_instantiations_belong_to_their_templates(self):
        args = ("--file", ROOT/"examples/generics.slop", "--root", ROOT)
        mapped = json.loads(self.invoke(*FLAGS, *args))
        grouped = {Path(m["path"]).name: b"".join(parts)
                   for m, parts in zip(mapped["modules"], self.parts(mapped))}
        self.assertIn(b"Bytes f_first;", grouped["pair.slop"])
        self.assertIn(b"v_fallback", grouped["option.slop"])
        self.assertIn(b"slop_body_main(", grouped["generics.slop"])
        self.assertNotIn(b"v_fallback", grouped["generics.slop"])

    def test_a_proof_tree_comes_with_the_same_translation(self):
        for file in ("compare_files", "contracts/steps", "generics", "history", "workers"):
            with self.subTest(file=file):
                args = ("--file", ROOT/f"examples/{file}.slop", "--root", ROOT)
                mapped = json.loads(self.invoke(*FLAGS, *args))
                tree = json.loads(self.invoke(*FLAGS, "--proof-tree", *args))
                functions = {(item["file"], item["node"][5][4]) for item in tree["definitions"]
                             if item["node"][0] == "function"}
                pieces = [b"".join(parts) for parts in self.parts(tree)]
                bodies = [(owner, name.decode()) for owner, code in enumerate(pieces)
                          for name in re.findall(rb"^SL_LOCAL .*\bslop_body_(\w+)\(.*\{$", code, re.M)]
                self.assertCountEqual(bodies, functions)
                for name in ("definitions", "result_types", "option_types"):
                    tree.pop(name, None)
                tree["modules"] = [{"path": m["path"], "source": m["source"]} for m in tree["modules"]]
                self.assertEqual(tree, mapped)

    def test_a_proof_tree_has_effects_that_nobody_declared(self):
        # Without this option, the compiler only looks for effects if a declaration needs them.
        self.entry.write_text("use hidden.{Box}\nfn show(n:usize)->Unit = print_num(n)\n"
                              "fn half(n:usize)->usize = n/2\nfn main()->Unit = show(half(4))\n")
        (self.root/"hidden.slop").write_text("pub type Box = opaque {data:Buffer}\n")
        tree = json.loads(self.invoke(*FLAGS, "--proof-tree", "--file", self.entry))
        items = {item["node"][5][4]: item for item in tree["definitions"]}
        self.assertEqual({name: item["effects"] for name, item in items.items() if item["node"][0] == "function"},
                         {"0_show": ["io"], "0_half": [], "main": ["io"]})
        self.assertEqual({name for name, item in items.items() if item.get("opaque")}, {"1_Box"})

    def test_an_erased_change_still_invalidates_the_revision(self):
        def snapshot():
            return json.loads(self.invoke(*FLAGS, "--file", self.entry))

        before = snapshot()
        self.assertEqual(snapshot(), before)
        self.helper.write_text(self.helper.read_text().replace("out.last==10", "out.last==11"))
        after = snapshot()
        self.assertEqual(after["candidate_c"], before["candidate_c"])
        self.assertEqual(after["module_map"], before["module_map"])
        self.assertNotEqual(after["revision"], before["revision"])
        self.assertNotEqual(after["modules"], before["modules"])

    def test_no_cache_overlays_or_implicit_opt_out(self):
        for bad in (("--module-map",), ("--no-verify", "--module-map"), ("--json", "--module-map"),
                    (*FLAGS, "--index"), (*FLAGS, "--module-map"), (*FLAGS, "--overlay-stdin"),
                    ("--no-verify", "--json", "--proof-tree"), (*FLAGS, "--proof-tree", "--proof-tree"),
                    (*FLAGS, "--cache-dir", "cache"), (*FLAGS, "--focus", "main", "--checked"),
                    (*FLAGS, "--focus", "main", "--proof-unit"), (*FLAGS, "--symbols"),
                    (*FLAGS, "--symbols", "--checked")):
            with self.subTest(options=bad):
                self.assertIn(b"usage:", self.invoke("--file", self.entry, *bad, status=2))
        self.assertFalse((self.root/"cache").exists())
        self.helper.write_text(self.helper.read_text().replace("Pair(x,10)", "Pair(true,10)"))
        detail = self.invoke("--file", self.entry, *FLAGS, status=1)
        self.assertEqual(detail, self.invoke("--file", self.entry, "--no-verify", "--json", status=1))
        self.assertNotIn("candidate_c", json.loads(detail))
