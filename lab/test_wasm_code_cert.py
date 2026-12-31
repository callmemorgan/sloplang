"""The proofs about linked code that a library carries, and the forgeries that their checker has to refuse.

The checker follows the code by itself and takes one proof for each question.
So an attacker can change the code, its hash and every proof, but never a question.
"""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.test_packages import digest
from lab import bundle, certificates, codeproof, proof_cache, replay_terms as terms, test_byte_contracts as binary
from lab import test_caller_promises as promises, test_linked_memory as linked, test_loop_nests as nests
from lab import test_verified as builds, test_wasm_loops as loops, test_wasm_writes as writes
from lab import verified, wasm_binary, wasm_code_cert, wasm_proof
from lab.replay_terms import And, If, Implies, Int, Not
from lab.test_bundle import edit
from lab.test_wasm_memory import CHECK, PAST, READ, REFUSE, guarded, reader
from tools import verify, wasm


Invalid = wasm_code_cert.Invalid
WRITTEN = {
    "words": """pub fn mask(x:u32)->u32 !{} ensures out==(x&4080) = x&4080
pub fn merge(x:u32)->u32 !{} ensures out==(x|128) = x|128
pub fn flip(x:u32)->u32 !{} ensures out==(x^255) = x^255
pub fn low(x:u32)->u8 !{} ensures out==x%256 = u8(x%256)
""",
    "shifts": """pub fn half(x:u64)->u64 !{} ensures out==x/2 = x/2
pub fn left(x:u32)->u32 !{} ensures out==(x%65536)*65536 = (x%65536)*65536
pub fn rest(x d:u32)->u32 !{} ensures out==(if d==0 then 0 else x%d) = if d==0 then 0 else x%d
pub fn quotient(x d:u32)->u32 !{} ensures out==(if d==0 then 0 else x/d) = if d==0 then 0 else x/d
""",
    "signed": """pub fn sat(x y:i32)->i32 !{}
  ensures out==(if x*y<i32.min then i32.min else if x*y>i32.max then i32.max else x*y)
= x *| y
pub fn less(x y:i16)->Bool !{} ensures out==(x<y) = x<y
""",
    "share": "pub fn share(n d:u32)->u32 !{} requires d>0 ensures out==n/d = n/d\n",
    "at": promises.AT,
    "window": promises.WINDOW,
    "max_index": """pub fn max_index(in xs:[u8])->usize !{}
  requires xs.len>0
  ensures (out<xs.len && all(0,xs.len,|i| xs[i]<=xs[out]) && all(0,out,|i| xs[i]<xs[out]))
= {
  let mut best=0
  for i in 1..xs.len
    invariant (best<i && i<=xs.len && all(0,i,|j| xs[j]<=xs[best]) && all(0,best,|j| xs[j]<xs[best])) {
    if xs[i]>xs[best] { best=i }
  }
  best
}
""",
    "clear": writes.CLEAR,
    "take": writes.TAKE,
    "put": writes.PUT,
    "nested": nests.SEARCHES,
}
# Each group needs something else from the checker.
LIBRARIES = {
    # Words, signs, bits, quotients and shifts.
    "validated": "selected", "midpoint": "midpoint average", "retries": "retries", "pages": "pages", "byte_window": "offset_or",
    "weeks": "weeks extra_days", "scale": "fits capped scale_or low", "divide_or": "divide_or", "decimal_year": "parse_year",
    "words": "mask merge flip low", "shifts": "half left rest quotient", "signed": "sat less",
    # An outside caller can break a promise.
    "share": "share", "row_byte": "first_byte first_byte_or", "at": "at", "after_transfer": "after_transfer",
    # Reads and loops.
    "newline": "locate", "byte_search": "peek locate lower_bound row_start", "lower_bound": "lower_bound", "pairs": "complete_pairs",
    "window": "within", "max_index": "max_index", "nested": "find",
    # Writes, with a loop of their own or all at once.
    "buffers": "copy fill to_upper reverse replace_byte exchange", "clear": "clear", "take": "take", "put": "put",
    # Eight neighbours of each cell on a grid that wraps around. This one needs long proofs.
    "life_step": "life_step",
}
LEAN = builds.ROOT / "build/kernel-proof/bin/check"
BLOCKED = ("lab.wasm_proof", "lab.wasm_loops", "lab.loop_samples", "lab.loop_nests", "lab.search_loops", "lab.integer_search",
           "lab.local_ranges", "lab.merging", "lab.remainders", "lab.range_split", "lab.linked_integer", "lab.linked_ranges")
ALONE = """
import json, sys, tempfile
from pathlib import Path
root, compiler, library = sys.argv[1:4]
sys.path.insert(0, root)
from lab import bundle, codeproof, native_kernel, verified, wasm_code_cert
code, carried = bundle.library(Path(library).read_bytes())
with tempfile.TemporaryDirectory() as folder:
    work = Path(folder).resolve()
    bundle.unpack(carried.modules, work, carried.packages, carried.package_files)
    command = verified.command_for(compiler, Path(root), work/carried.modules[0].file, work/"project", work/"std",
                                   bundle.TARGET, subject=carried.exports[0])
    program = verified.prove_unit(command, library=True, evidence=native_kernel.Evidence(carried.certificate))[2]
spec = codeproof.library_profile(program, carried.exports, wasm=True)
# The proof of the source is done, so nothing may search from here on.
import lab
blocked = %r
def refuse(*args, **options):
    raise AssertionError("a checker searched")
class Blocked:
    def find_spec(self, name, path=None, target=None):
        if name in blocked: raise AssertionError("a checker asked for " + name)
for name in blocked:
    if (module := sys.modules.pop(name, None)) is not None:
        delattr(lab, name.split(".")[1])
        for key, value in vars(module).copy().items():
            if callable(value) and getattr(value, "__module__", None) == name: setattr(module, key, refuse)
sys.meta_path.insert(0, Blocked())
print(json.dumps(wasm_code_cert.verify_code_cert(code, spec, carried.code_certificate)))
assert "z3" not in sys.modules
""" % (BLOCKED,)


class Taken(Exception):
    pass


def libraries(raw):
    """The code, the checked contracts and the code certificate of each library in a file, leaves first."""
    nodes, taken, validate = bundle.graph(raw), [], wasm_proof.validate

    def keep(code, spec):
        taken.append((code, spec))
        if len(nodes) == 1:
            raise Taken  # The search has nothing to add here.
        return validate(code, spec)
    with patch.object(wasm_proof, "validate", keep):
        try:
            verify.check(raw, builds.COMPILER)
        except verified.Failure:
            if not taken or len(nodes) > 1:
                raise
    return [(code, spec, node.carried.code_certificate) for (code, spec), node in zip(taken, nodes.values(), strict=True)]


@cache
def local(source, *names):
    """The contracts of a source text, proved without Z3."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder).resolve() / "source.slop"
        path.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, path, target=wasm.TARGET, subject=names[0])
        program = verified.build_unit(command, library=True, no_z3=True)[2]
    return codeproof.library_profile(program, names, wasm=True)


def saved(cert):
    """The same certificate after a trip through a file."""
    return json.loads(certificates.packed(cert))


MADE = {}


def certified(code, spec):
    """What the search recorded about this code, and a certificate made from that."""
    if (code, id(spec)) not in MADE:  # local() keeps each contract alive.
        seen = {}
        wasm_proof.validate(code, spec, seen)
        MADE[code, id(spec)] = seen, saved(wasm_code_cert.produce(code, spec, seen))
    return MADE[code, id(spec)]


def rehashed(code, spec, cert):
    """A forger can always claim the hash of other code."""
    bodies = wasm_binary.read(code, {name: spec.signature(name) for name in spec.exports}).bodies
    cert = deepcopy(cert)
    for row in cert["functions"]:
        row["body_sha256"] = sha256(bodies[row["name"]]).hexdigest()
    return cert


class Kernels(unittest.TestCase):
    def both_accept(self, asked):
        """The verifier written in Slop and the one that Lean proved, if it is here, see the same questions and proofs."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "questions.json"
            path.write_bytes(certificates.packed({"questions": asked}))
            for kernel in (proof_cache.KERNEL, *([LEAN] if LEAN.is_file() else [])):
                run = subprocess.run([kernel, path], capture_output=True, text=True, timeout=120)
                self.assertEqual((run.returncode, run.stdout.strip().splitlines()[-1:]),
                                 (0, [f"{len(asked)} accepted, 0 rejected"]), (kernel, run.stderr[:500]))

    def checks(self, code, spec, cert):
        asked = []
        self.assertEqual(wasm_code_cert.verify_code_cert(code, spec, cert, asked=asked),
                         {"format": "slop-wasm-code-1", "functions": len(spec.exports)})
        steps = sum(len(proof) for row in cert["functions"] for proof in row["proofs"] if proof)
        self.assertEqual(len(asked), steps + sum("caller" in row for row in cert["functions"]))
        self.assertGreater(steps, 0)
        self.both_accept(asked)
        return asked


class Files(Kernels):
    """Complete libraries, as ./slop wasm --certified writes them."""

    def setUp(self):
        self.assertTrue(binary.ZIG, "set ZIG")
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop code "))).resolve()
        self.env = dict(os.environ, ZIG=binary.ZIG, PYTHON=sys.executable, SLOPC=str(builds.COMPILER))

    def source(self, name):
        """Write an example next to the project modules that it uses."""
        path = self.work / (name + ".slop")
        text = WRITTEN[name] if name in WRITTEN else (builds.EXAMPLES / path.name).read_text()
        path.write_text(text)
        for helper in re.findall(r"^use (?!std\.)(\w+)\.", text, re.M):
            self.source(helper)
        return path

    def build(self, source, *names, flags=("--no-z3",), output=None):
        output = output or source.with_suffix(".wasm")
        more = [flag for name in names[1:] for flag in ("--export", name)]
        run = subprocess.run([builds.SLOP, "wasm", source, "--library", names[0], *more, *flags, "--certified", "--json", "-o", output],
                             env=self.env, capture_output=True, timeout=1800)
        self.assertEqual(run.returncode, 0, run.stderr[:900])
        report = json.loads(run.stdout)["bundle"]
        self.assertEqual((report["code_certificate"], report["warnings"]), (True, []))
        return output.read_bytes()

    def test_every_library_carries_proofs_that_each_kernel_accepts(self):
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            # The longest one goes first.
            jobs = {name: pool.submit(self.build, self.source(name), *LIBRARIES[name].split()) for name in reversed(LIBRARIES)}
            built = {name: job.result() for name, job in jobs.items()}
        for name, raw in built.items():
            with self.subTest(name=name):
                (code, spec, cert), = libraries(raw)
                self.assertEqual([row["name"] for row in cert["functions"]], LIBRARIES[name].split())
                self.checks(code, spec, cert)
                document = bundle.split(raw)[1]
                self.assertLess(len(document), bundle.MAX_SIZE // 4)
                self.assertNotIn(str(self.work).encode(), document)
                callers = {row["name"] for row in cert["functions"] if "caller" in row}
                self.assertEqual(callers, {"buffers": {"copy"}, "life_step": {"life_step"}}.get(name, set()))
                # An older library goes without, and is worth just as much.
                if name in ("validated", "newline"):
                    older = edit(raw, lambda doc: doc.pop("code_certificate"))
                    self.assertEqual(verify.check(older, builds.COMPILER)[2]["exports"], verify.check(raw, builds.COMPILER)[2]["exports"])

    def test_the_same_sources_give_the_same_proofs_everywhere(self):
        for name in ("row_byte", "take", "newline"):
            source, names = self.source(name), LIBRARIES[name].split()
            away = self.work / "somewhere else" / name
            away.mkdir(parents=True)
            shutil.copy(source, away)
            jobs = (source, ("--no-z3",), "first"), (away / source.name, ("--no-z3",), "second"), (source, (), "solver")
            with self.subTest(name=name), ThreadPoolExecutor(3) as pool:
                first, second, solver = pool.map(lambda job: self.build(job[0], *names, flags=job[1], output=self.work/(job[2]+".wasm")), jobs)
                self.assertEqual(first, second)
                # Z3 leaves its mark on the proof of the source and not on this one.
                self.assertEqual(bundle.library(solver)[1].code_certificate, bundle.library(first)[1].code_certificate)

    def test_a_library_without_such_a_proof_says_so(self):
        source, output = self.source("share"), self.work / "share.wasm"

        def build():
            return wasm.build(source, output, root=None, compiler=builds.COMPILER, zig=binary.ZIG, library="share",
                              no_z3=True, certified=True)["bundle"]
        report = build()
        self.assertEqual((report["code_certificate"], report["warnings"]), (True, []))
        older = bundle.split(edit(output.read_bytes(), lambda doc: doc.pop("code_certificate")))[1]
        for change, words in ((patch.object(wasm_code_cert, "produce", side_effect=Invalid("found no proof")), "found no proof"),
                              (patch.object(bundle, "MAX_SIZE", len(older)), "size limit")):
            with self.subTest(words=words):
                with change:
                    report = build()
                text, = report["warnings"]
                self.assertRegex(text, f"every check has to search for them.*{words}")
                self.assertIs(report["code_certificate"], False)
                self.assertEqual(bundle.split(output.read_bytes())[1], older)
        # A certificate that does not check never leaves the building.
        make = wasm.code_certificate

        def spoiled(*args):
            cert = make(*args)
            cert["functions"][0]["proofs"].pop()
            return cert
        output.write_bytes(b"last good library")
        with patch.object(wasm, "code_certificate", spoiled), self.assertRaises(verified.Failure) as caught:
            build()
        self.assertEqual(caught.exception.fields["code"], "code_certificate")
        self.assertEqual(output.read_bytes(), b"last good library")

    def test_a_process_that_cannot_search_can_still_check(self):
        for name in ("row_byte", "newline", "take", "signed"):
            with self.subTest(name=name):
                raw = self.build(self.source(name), *LIBRARIES[name].split())
                path = self.work / (name + ".wasm")

                def alone(raw):
                    path.write_bytes(raw)
                    return subprocess.run([sys.executable, "-I", "-S", "-c", ALONE, builds.ROOT, builds.COMPILER, path],
                                          capture_output=True, text=True, timeout=120)
                run = alone(raw)
                self.assertEqual(run.returncode, 0, run.stderr[-900:])
                self.assertEqual(json.loads(run.stdout)["functions"], len(LIBRARIES[name].split()))
                broken = alone(edit(raw, lambda doc: doc["code_certificate"]["functions"][0]["proofs"].pop()))
                self.assertEqual(broken.returncode, 1)
                self.assertIn("wasm_code_cert.Invalid", broken.stderr)

    def test_each_library_of_a_composition_keeps_its_own(self):
        for name in ("digit", "decimal_pair", "decimal_year", "decimal_hundreds", "decimal_triple"):
            shutil.copy(builds.EXAMPLES / (name + ".slop"), self.work)

        def compose(name, export, *needs):
            flags = ("--no-z3", *(flag for need in needs for flag in ("--component", self.work / (need+".wasm"))))
            return self.build(self.work / (name+".slop"), export, flags=flags)
        digit = compose("digit", "digit_value")
        pair = compose("decimal_pair", "parse_pair", "digit")
        compose("decimal_hundreds", "hundreds", "digit")
        chain = compose("decimal_year", "parse_year", "decimal_pair")
        diamond = compose("decimal_triple", "parse_triple", "decimal_pair", "decimal_hundreds")
        for raw, kind, count in ((pair, bundle.COMPOSITION, 2), (chain, bundle.GRAPH, 3), (diamond, bundle.GRAPH, 4)):
            self.assertEqual(bundle.library(raw)[1].format, kind)
            found = libraries(raw)
            self.assertEqual(len(found), count)
            self.assertEqual(found[0][2], bundle.library(digit)[1].code_certificate)
            for code, spec, cert in found:
                self.checks(code, spec, cert)
        table = json.loads(bundle.split(diamond)[1])["components"]
        self.assertTrue(all("code_certificate" in row for row in table.values()))

        def refused(raw, code):
            with self.assertRaises(verified.Failure) as caught:
                verify.check(raw, builds.COMPILER)
            self.assertEqual(caught.exception.fields["code"], code)
        for key in table:
            refused(edit(diamond, lambda doc: doc["components"][key].pop("code_certificate")), "component_digest")
            refused(edit(diamond, lambda doc: doc["components"][key]["code_certificate"]["functions"][0]["proofs"].pop()), "component_digest")
        # A hash that fits does not excuse a component with the wrong shape.
        bad = edit(digit, lambda doc: doc["code_certificate"].update(note="trust me"))
        refused(edit(pair, lambda doc: (doc.update(component=wasm_component(bad)),
                                        doc["certificate"]["unit"].update(component_sha256=sha256(bad).hexdigest()))), "bundle_format")
        # Without theirs, the components still make a valid library of the older kind.
        older = edit(digit, lambda doc: doc.pop("code_certificate"))
        (self.work / "digit.wasm").write_bytes(older)
        mixed = compose("decimal_pair", "parse_pair", "digit")
        self.assertEqual([cert is None for _, _, cert in libraries(mixed)], [True, False])

    def test_locked_packages_direct_and_through_another_package(self):
        for folder in ("proj", "math", "base"):
            (self.work / folder).mkdir()
        (self.work / "base/num.slop").write_text("pub fn twice(n:u8)->u16 !{} ensures out==2*n = 2*u16(n)\n")
        base = digest(self.work / "base")
        (self.work / "math/calc.slop").write_text("use base.num.{twice}\npub fn more(n:u8)->u16 !{} ensures out==2*n+1 = twice(n)+1\n")
        (self.work / "math/slop.packages").write_text(f"base ../base {base}\n")
        math = bundle.package_digest([("calc.slop", (self.work / "math/calc.slop").read_bytes())], [("base", "../base", base)])
        lock = self.work / "proj/slop.packages"
        for uses, body, rows, packages in (
                ("use base.num.{twice}", "twice(n)", f"base ../base {base}\n", {"base"}),
                ("use math.calc.{more}", "more(n)-1", f"math ../math {math}\n", {"math", "base"})):
            with self.subTest(uses=uses):
                lock.write_text(rows)
                source = self.work / "proj/answer.slop"
                source.write_text(f"{uses}\npub fn answer(n:u8)->u16 !{{}} ensures out==2*n = {body}\n")
                raw = self.build(source, "answer")
                self.assertEqual(set(bundle.library(raw)[1].packages), packages)
                (code, spec, cert), = libraries(raw)
                self.checks(code, spec, cert)


def wasm_component(raw):
    return json.loads(certificates.packed({"component": bundle.b64encode(raw).decode()}))["component"]


LOCATE = loops.SEARCHES.split("pub fn last")[0]
SHORT = "pub fn locate(in src:[u8],needle:u8)->usize !{} ensures out<=1 = 0\n"
COUNTED = loops.NEXT
FILL = writes.module(writes.guarded("get 0; i32.const 0; get 1; bulk 11 0; return;", linked.FITS.format(0, 1)), "clear", (32,)*2)
COPY = "pub " + writes.COPY.lstrip()
ENOUGH = "get 1; get 3; i32.gt_u; br_if 0;"
MOVED = "get 2; get 0; get 1; bulk 10 0 0; return;"


def finder(code):
    return reader(guarded(code), name="locate", locals_=b"\x01\x05\x7f")


def copier(code, checks=writes.CHECKS):
    return writes.module(writes.guarded(code, checks), "copy")


class Forgeries(Kernels):
    """Every one of these libraries claims something false, or something true without a proof."""

    def refused(self, code, spec, cert, words=""):
        with self.assertRaisesRegex(Invalid, words) as caught:
            wasm_code_cert.verify_code_cert(code, spec, cert)
        return str(caught.exception)

    def bad_code(self, spec, right, wrong):
        """Try the honest proofs, the honest proofs with another hash and the best that a search can do."""
        seen, cert = certified(right, spec)
        self.checks(right, spec, cert)
        for name, code in wrong.items():
            with self.subTest(name=name):
                self.assertNotEqual(code, right)
                self.refused(code, spec, cert, "differs from the code that this certificate is about")
                self.refused(code, spec, rehashed(code, spec, cert))
                with self.assertRaises(Invalid):
                    wasm_code_cert.produce(code, spec, seen)
                with self.assertRaises(verified.Failure):
                    wasm_proof.validate(code, spec)

    def test_a_write_in_the_wrong_place_or_after_the_wrong_checks(self):
        wrong = {name: writes.module(code) for name, code, _ in writes.WRONG}
        self.assertGreater(len(wrong), 15)
        self.bad_code(local(writes.TAKE, "take"), writes.module(writes.RIGHT["as_compiled"]), wrong)

    def test_other_ways_to_write_the_same_function_have_proofs_too(self):
        spec = local(writes.TAKE, "take")
        for name, code in writes.RIGHT.items():
            with self.subTest(name=name):
                self.checks(writes.module(code), spec, certified(writes.module(code), spec)[1])

    def test_a_search_that_reads_too_far_skips_a_byte_or_never_ends(self):
        first, more = loops.FIRST, loops.MORE
        self.bad_code(local(LOCATE, "locate"), finder(first), {
            "never moves": finder(first.replace(COUNTED, COUNTED.replace("const 1", "const 0"))),
            "skips": finder(first.replace(COUNTED, COUNTED.replace("const 1", "const 2"))),
            "goes back": finder(first.replace(COUNTED, COUNTED.replace("i32.add", "i32.sub"))),
            "reads one past the end": finder(first.replace(more, more.replace("ge_u", "gt_u"))),
            "counts with a sign": finder(first.replace(more, more.replace("ge_u", "ge_s"))),
            "stops at another byte": finder(first.replace("i32.eq;", "i32.ne;")),
            "forgets a result": finder(first.replace("get 3; return", "get 1; return")),
            "ignores its limit": reader(guarded(first, ""), name="locate", locals_=b"\x01\x05\x7f"),
            "refuses an empty slice": finder("get 1; i32.eqz; br_if 0;"+first)})

    def test_a_result_a_trap_or_a_read_that_breaks_the_contract(self):
        peek = lambda code, check=CHECK: reader(guarded(code, check), name="at")
        self.bad_code(local(promises.AT, "at"), peek(REFUSE+READ), {
            "reads outside": peek(READ),
            "reads the next byte": peek(REFUSE+READ.replace("load8_u 0 0", "load8_u 0 1")),
            "sign extends": peek(REFUSE+READ.replace("load8_u", "load8_s")),
            "reads two": peek(REFUSE+READ.replace("load8_u", "load16_u")),
            "always stops": peek("br 0;"+REFUSE+READ),
            "stops on the first byte": peek("get 2; i32.eqz; br_if 0;"+REFUSE+READ),
            "result too wide for a caller who broke a promise": peek("get 2; get 1; i32.ge_u; if; i32.const 256; return; end;"+READ),
            "no check of the slice": peek(REFUSE+READ, ""),
            "hangs for a caller who broke a promise": peek("get 2; get 1; i32.ge_u; if; loop; br 0; end; end;"+READ)})

    def test_a_block_copy_or_fill_that_does_not_fit(self):
        clear = lambda code: writes.module(writes.guarded(code, linked.FITS.format(0, 1)), "clear", (32,)*2)
        self.bad_code(local(writes.CLEAR, "clear"), FILL, {
            "one byte more": clear("get 0; i32.const 0; get 1; i32.const 1; i32.add; bulk 11 0; return;"),
            "half of it": clear("get 0; i32.const 0; get 1; i32.const 1; i32.shr_u; bulk 11 0; return;"),
            "another value": clear("get 0; i32.const 1; get 1; bulk 11 0; return;"),
            "another place": clear("get 0; i32.const 1; i32.add; i32.const 0; get 1; bulk 11 0; return;")})
        self.bad_code(local(COPY, "copy"), copier(ENOUGH+MOVED), {
            "no room": copier(MOVED),
            "the length of the target": copier(ENOUGH+MOVED.replace("get 1; bulk", "get 3; bulk")),
            "the other way": copier(ENOUGH+MOVED.replace("get 2; get 0;", "get 0; get 2;")),
            "slices that overlap": copier(ENOUGH+MOVED, linked.FITS.format(0, 1)+linked.FITS.format(2, 3)),
            "a target outside memory": copier(ENOUGH+MOVED, linked.FITS.format(0, 1)+writes.APART)})

    def test_a_certificate_for_another_contract_or_another_export(self):
        code = finder(loops.FIRST)
        spec = local(LOCATE, "locate")
        cert = certified(code, spec)[1]
        # The same code and proofs, with a clause that the code does not keep.
        stronger = replace(spec.exports["locate"], post=(*spec.exports["locate"].post, *local(SHORT, "locate").exports["locate"].post))
        with patch.dict(spec.exports, locate=stronger):
            self.refused(code, spec, cert)
        self.refused(code, spec, dict(cert, functions=[dict(cert["functions"][0], name="peek")]), "one proof for each export")
        other = certified(reader(guarded(REFUSE+READ), name="at"), local(promises.AT, "at"))[1]["functions"][0]
        self.refused(code, spec, dict(cert, functions=[dict(cert["functions"][0], proofs=other["proofs"], loops=other["loops"])]))

    def edits(self, code, spec, changes):
        cert = certified(code, spec)[1]
        for name, (words, change) in changes.items():
            with self.subTest(name=name):
                forged = deepcopy(cert)
                row = forged["functions"][0]
                change(row)
                self.assertNotEqual(forged, cert)
                self.refused(code, spec, forged, words)

    def test_missing_extra_and_misplaced_proofs(self):
        def first(row):
            """The first proof that is not an unused rewrite."""
            return next(i for i, proof in enumerate(row["proofs"]) if proof)

        def step(change):
            return lambda row: change(row["proofs"][first(row)][-1])

        def loop(change):
            return lambda row: change(row["loops"][0])

        def swap(row):
            row["proofs"][-1], row["proofs"][first(row)] = row["proofs"][first(row)], row["proofs"][-1]
        never = [["bool", False]]
        self.edits(finder(loops.FIRST), local(LOCATE, "locate"), {
            "no last proof": ("expected a proof", lambda row: row["proofs"].pop()),
            "no first proof": ("", lambda row: row["proofs"].pop(0)),
            "one more proof": ("a proof that nothing asks for", lambda row: row["proofs"].append(row["proofs"][-1])),
            "one more unused rewrite": ("a proof that nothing asks for", lambda row: row["proofs"].append(0)),
            "two proofs in each other's place": ("", swap),
            "nothing for a claim": ("a claim without a proof", lambda row: row["proofs"].__setitem__(-1, 0)),
            "false for a claim": ("expected a proof", lambda row: row["proofs"].__setitem__(-1, False)),
            "no steps": ("expected a proof", lambda row: row["proofs"].__setitem__(-1, [])),
            "a proof that is not a list": ("expected a proof", lambda row: row["proofs"].__setitem__(-1, {})),
            "other rules": ("expected the rules", step(lambda s: s.update(checker="z3"))),
            "one more field": ("expected the rules", step(lambda s: s.update(note="trust me"))),
            "a lemma where nothing follows": ("expected the rules", step(lambda s: s.update(claim=never))),
            "no facts": ("", step(lambda s: s.update(use=[]))),
            "a fact that does not exist": ("expected known facts", step(lambda s: s.update(use=[*s["use"], 10**6]))),
            "a fact from the end": ("expected known facts", step(lambda s: s.update(use=[-1, *s["use"]]))),
            "a fact twice": ("expected known facts", step(lambda s: s.update(use=[s["use"][0], *s["use"]]))),
            "a fact by a name": ("expected lists of numbers", step(lambda s: s.update(use=["0"]))),
            "a fact by a truth value": ("expected lists of numbers", step(lambda s: s.update(use=[False]))),
            "an empty list of free parts": ("expected lists of numbers", step(lambda s: s.update(free=[]))),
            "free parts that do not exist": ("expected parts", step(lambda s: s.update(free=[10**6]))),
            "no refutation": ("does not check", step(lambda s: s.update(refutation=None))),
            "an empty refutation": ("does not check", step(lambda s: s.update(refutation={}))),
            "no facts about the loop": ("expected the facts", lambda row: row["loops"].clear()),
            "one more loop": ("a proof that nothing asks for", lambda row: row["loops"].append(None)),
            "a loop that is said to run once": ("", lambda row: row["loops"].__setitem__(0, None)),
            "a loop without what it knows": ("", loop(lambda l: l.update(facts=[]))),
            "a false fact": ("", loop(lambda l: l["facts"].append(never))),
            "a fact that is a number": ("needs claims", loop(lambda l: l["facts"].append([["int", 1]]))),
            "a fact about a later iteration": ("not in scope", loop(lambda l: l["facts"].append([["int", 0], ["Int", "machine_word_0"], ["<=", 0, 1]]))),
            "a local that does not exist": ("not in scope", loop(lambda l: l["facts"].append([["int", 0], ["Int", "local:99"], ["<=", 0, 1]]))),
            "a measure that stays the same": ("", loop(lambda l: l.update(measure=[["int", 7]]))),
            "a measure that grows": ("", loop(lambda l: l.update(measure=[["Int", "local:3"]]))),
            "a measure below zero": ("", loop(lambda l: l.update(measure=[["int", 0], ["Int", "local:3"], ["-", 0, 1]]))),
            "a measure that is a claim": ("needs claims", loop(lambda l: l.update(measure=never))),
            "no measure": ("expected the facts", loop(lambda l: l.pop("measure"))),
            "a result from a definition": ("is not an equation", lambda row: row.update(result_check="definition")),
            "a result by trust": ("expected one of the three", lambda row: row.update(result_check="trust me")),
            "an example that nobody needs": ("only where", lambda row: row.update(caller={}))})

    def test_a_long_function_or_proof_reaches_a_limit(self):
        spec, code = local(LOCATE, "locate"), finder(loops.FIRST)
        cert = certified(code, spec)[1]
        for name, most in (("MAX_STEPS", 0), ("MAX_FACTS", -wasm_code_cert.MAX_STEPS), ("MAX_LOCALS", 1), ("MAX_INSTRUCTIONS", 5),
                           ("MAX_DEPTH", 1), ("MAX_BRANCHES", 1), ("MAX_LOOPS", 0)):
            with self.subTest(name=name), patch.object(wasm_code_cert, name, most):
                self.refused(code, spec, cert)

    def test_a_rewrite_without_a_proof(self):
        # An unused rewrite can only make later claims harder, and a wrong one has no proof.
        spec, code = local(writes.TAKE, "take"), writes.module(writes.RIGHT["keeps_a_neighbour"])
        cert = certified(code, spec)[1]
        proofs = cert["functions"][0]["proofs"]
        self.assertIn(0, proofs)
        spare = next(proof for proof in proofs if proof)
        for at, proof in enumerate(proofs):
            forged = deepcopy(cert)
            forged["functions"][0]["proofs"][at] = 0 if proof else spare
            with self.subTest(at=at):
                if proof == 0:
                    self.refused(code, spec, forged)
                    continue
                try:
                    wasm_code_cert.verify_code_cert(code, spec, forged)
                except Invalid:
                    continue
                self.fail("a claim passed without its proof")

    def test_an_example_of_a_call_has_to_keep_its_promises(self):
        spec, code = local(COPY, "copy"), copier(ENOUGH+MOVED)
        cert = certified(code, spec)[1]
        example = cert["functions"][0]["caller"]
        self.checks(code, spec, cert)

        def values(change):
            def apply(row):
                row["caller"]["values"] = change(row["caller"]["values"])
            return apply
        self.assertIn("values", example)
        self.edits(code, spec, {
            "none": ("only where", lambda row: row.pop("caller")),
            "nothing": ("does not check", lambda row: row.update(caller=None)),
            "an empty one": ("does not check", lambda row: row.update(caller={})),
            "too few arguments": ("does not check", values(lambda found: found[:-1])),
            "arguments that are too large": ("does not check", values(lambda found: [2**40 if type(n) is int else n for n in found])),
            "negative arguments": ("does not check", values(lambda found: [-1 if type(n) is int else n for n in found])),
            "the proof of something else": ("does not check", lambda row: row.update(caller=row["proofs"][-1][-1]["refutation"]))})

    def test_a_malformed_certificate(self):
        spec, code = local(promises.AT, "at"), reader(guarded(REFUSE+READ), name="at")
        cert = certified(code, spec)[1]
        row, = cert["functions"]
        for value in (None, [], {}, dict(cert, format="slop-wasm-code-2"), dict(cert, functions=[]), dict(cert, functions=[row]*2),
                      dict(cert, functions=[None]), dict(cert, more=1), dict(cert, functions=[dict(row, more=1)]),
                      dict(cert, functions=[dict(row, body_sha256=row["body_sha256"].upper())]), dict(cert, functions=[dict(row, proofs=None)]),
                      dict(cert, functions=[dict(row, body_sha256="0"*64)])):
            with self.subTest(value=str(value)[:60]):
                self.refused(code, spec, value)

    def test_the_kernels_agree_about_a_changed_refutation(self):
        spec, code = local(promises.AT, "at"), reader(guarded(REFUSE+READ), name="at")
        cert = certified(code, spec)[1]
        asked = self.checks(code, spec, cert)
        # Leave out the last thing that each refutation does.
        for row in asked:
            forged = deepcopy(row)
            steps = forged["refutation"] if isinstance(forged["refutation"], list) else forged["refutation"]["steps"]
            if not steps:
                continue
            steps.pop()
            with self.assertRaises(ValueError):
                wasm_code_cert.refute(forged["checker"], [tuple(node) for node in forged["nodes"]], forged["refutation"],
                                      wasm_code_cert.kernel.Budget())
            with self.assertRaises(AssertionError):
                self.both_accept([forged])


class Rules(Kernels):
    """The three rules about proofs that no kernel checks: lemmas, one new index for a range, and free parts."""

    x, y, w = Int("x"), Int("y"), Int("w")

    def check(self, steps, facts, goal):
        asked = []
        wasm_code_cert.check_proof(saved(steps), facts, goal, wasm_code_cert.named(And(*facts, goal)), asked)
        self.both_accept(asked)

    def finder(self, facts, goal):
        return wasm_code_cert.Finder(facts, goal, wasm_code_cert.named(And(*facts, goal)))

    def refused(self, steps, facts, goal, words=""):
        with self.assertRaisesRegex(Invalid, words):
            wasm_code_cert.check_proof(saved(steps), facts, goal, wasm_code_cert.named(And(*facts, goal)))

    def chain(self):
        """Equal numbers have equal remainders. The kernel needs lemmas for that, and free parts."""
        x, y, w = self.x, self.y, self.w
        facts, goal = [w > 0, x == y+1], x % w == (y+1) % w
        found = self.finder(facts, goal)
        steps = found.finish([found.equal(x % w, (y+1) % w, [1])])
        self.assertGreater(len(steps), 3)
        self.assertTrue(any("free" in step for step in steps))
        return steps, facts, goal

    def test_a_chain_of_lemmas(self):
        steps, facts, goal = self.chain()
        self.check(steps, facts, goal)
        for i in range(len(steps)):
            self.refused(steps[:i]+steps[i+1:], facts, goal)
            if i < len(steps)-1:
                self.refused([*steps[:i], {**steps[i], "claim": [["bool", False]]}, *steps[i+1:]], facts, goal)
                self.refused([*steps[:i], {**steps[i], "claim": [["int", 1]]}, *steps[i+1:]], facts, goal, "true or false")
                self.refused([*steps[:i], {k: v for k, v in steps[i].items() if k != "claim"}, *steps[i+1:]], facts, goal, "expected the rules")
        self.refused(steps[::-1], facts, goal)
        self.refused([*steps, steps[-1]], facts, goal, "expected the rules")
        self.refused(steps, facts, self.x % self.w == self.y % self.w)

    def test_a_lemma_only_names_what_is_in_scope(self):
        steps, facts, goal = self.chain()
        for nodes, words in (([["int", 0], ["Int", "z"], ["<=", 0, 1]], "not in scope"),
                             ([["int", 0], ["Int", "$i0"], ["<=", 0, 1]], "not in scope"),
                             ([["Bool", "x"]], "not in scope"),
                             ([["int", 0], ["read", "x", 0], ["<=", 0, 1]], "not in scope"),
                             ([["bound", 0], ["int", 0], ["<=", 1, 0]], "without its range"),
                             ([["int", 0], ["<=", 0, 1]], "malformed"), ([["int", 0], ["<=", 0, -1]], "malformed"),
                             ([["int", 0], ["<=", 0, True]], "malformed"), ([["int", True], ["<=", 0, 0]], "malformed"),
                             ([["int", 0], ["int", 0], ["<=", 0, 1]], "shortest"), ([["int", 0], ["int", 1], ["<=", 0, 0]], ""),
                             ([["int", 0], ["and", 0]], "malformed"), ([["array", "x"]], "malformed"), ([["int", 1.5]], "malformed"),
                             ([], "bounded list"), ({}, "bounded list"), ([[]], "expected an operator"), ([["sin", 0]], "malformed")):
            with self.subTest(nodes=nodes):
                self.refused([{**steps[0], "claim": nodes}, *steps[1:]], facts, goal, words)

    def test_a_range_needs_a_proof_for_an_index_that_nothing_is_known_about(self):
        x, i = self.x, Int("i")
        cells = terms.Array("cells", "Int", "Int")
        every = lambda claim: terms.ForAll(i, Implies(And(0 <= i, i < x), claim))
        facts, goal = [every(cells[i] == 7)], every(cells[i] > 5)
        steps = self.finder(facts, goal).finish(ranged=True)
        self.check(steps, facts, goal)
        self.refused(steps, facts, every(cells[i] > 7))
        self.refused(steps, [], goal)
        # Something is known about the name that the index would get.
        for known in (Int("$i0") == 0, cells[Int("$i0")] == 0):
            self.refused(steps, [*facts, known], goal, "a new name is taken")
        # Knowing the first element says nothing about every element.
        first = [cells[terms.IntVal(0)] == 7]
        self.refused(steps, first, goal)
        self.assertIsNone(self.finder(first, goal).finish(ranged=True))

    def test_a_free_part_can_be_anything_of_its_sort(self):
        x, y, i = self.x, self.y, Int("i")
        facts, goal = [x*y == 3], x*y < 5
        nodes = terms.encode([*facts, Not(goal)])
        product = nodes.index(("*", nodes.index(("Int", "x")), nodes.index(("Int", "y"))))
        steps = self.finder(facts, goal).finish([0], [x*y])
        self.assertEqual(steps[0]["free"], [product])
        self.check(steps, facts, goal)
        last = steps[0]
        for free, words in (([product, product], "in order"), ([len(nodes)-1], "in order"), ([-1], "in order"), ([product, 0], "in order"),
                            ([True], "in order")):
            self.refused([{**last, "free": free}], facts, goal, words)
        # What makes a claim true cannot be left open.
        self.assertIsNone(self.finder([x == 3], x < 5).finish([0], [x == 3]))
        # A part that names the index of a range means something else for each index.
        whole = terms.ForAll(i, Implies(And(0 <= i, i < x), i*2 < x*2))
        nodes = terms.encode([whole, Not(x*2 < y)])
        inner = next(at for at, node in enumerate(nodes) if node[0] == "*" and nodes[node[1]][0] == "bound")
        with self.assertRaisesRegex(Invalid, "none of them about the index"):
            wasm_code_cert.question([whole], x*2 < y, [inner])
        with self.assertRaisesRegex(Invalid, "a new name is taken"):
            wasm_code_cert.question([Int(f"$f{product+3}") == 1, *facts], goal, [product+3])


if __name__ == "__main__":
    unittest.main()
