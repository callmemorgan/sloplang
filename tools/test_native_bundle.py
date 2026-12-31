"""Differential tests for native Wasm inspection and source proof replay."""

from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_packages import digest
from lab import bundle, certificates, verified, wasm_binary
from tools import verify, wasm


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/contracts"
COMPILER = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).absolute()
KERNEL = Path(os.environ.get("SLOP_VERIFY", ROOT / "build/slop-verify")).absolute()
ZIG = shutil.which(os.environ.get("ZIG", "zig"))


def build(source, output, name, *components, exports=()):
    wasm.build(source, output, compiler=COMPILER, root=source.parent, zig=ZIG, library=name, exports=exports,
               component=components, certified=True, no_z3=True)
    return output.read_bytes()


def change(data, update):
    code, evidence = bundle.split(data)
    doc = json.loads(evidence)
    update(doc)
    return bundle.attach(code, certificates.packed(doc))


def uleb(n):
    return bytes([n]) if n < 128 else bytes([128 | n & 127]) + uleb(n >> 7)


def section(tag, data):
    return bytes([tag]) + uleb(len(data)) + data


def simple(*, types=b"\x01\x60\x01\x7f\x01\x7f", functions=b"\x01\x00", memory=b"\x01\x00\x01",
           exports=b"\x02\x06memory\x02\x00\x08selected\x00\x00", bodies=b"\x01\x04\x00\x20\x00\x0b",
           imports=b"", table=b"", glob=b""):
    return (wasm_binary.MAGIC + section(1, types) + imports + section(3, functions) + table +
            section(5, memory) + glob + section(7, exports) + section(10, bodies))


class NativeBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="native bundles "))).resolve()
        cls.files = {}
        for name, export, *deps in (
                ("validated", "selected"), ("digit", "digit_value"), ("decimal_pair", "parse_pair", "digit"),
                ("decimal_hundreds", "hundreds", "digit"), ("decimal_year", "parse_year", "decimal_pair"),
                ("decimal_triple", "parse_triple", "decimal_pair", "decimal_hundreds")):
            cls.files[name] = build(EXAMPLES / (name + ".slop"), cls.base / (name + ".wasm"), export,
                                    *(cls.base / (d + ".wasm") for d in deps))
        cls.scalar = cls.files["validated"]
        cls.pair = cls.files["decimal_pair"]
        cls.chain = cls.files["decimal_year"]
        cls.diamond = cls.files["decimal_triple"]

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.base))).resolve()
        self.file = self.work / "lib $(false).wasm"

    def run_native(self, *args, ok=True):
        result = subprocess.run([KERNEL, *args], capture_output=True, timeout=120,
                                env=dict(os.environ, PATH=""))
        self.assertEqual(result.returncode, 0 if ok else 1, (args, result.stdout[:300], result.stderr[:500]))
        if ok:
            self.assertEqual(result.stderr, b"")
            return result.stdout
        self.assertEqual(result.stdout, b"")
        self.assertTrue(result.stderr)
        self.assertNotIn(b"runtime error", result.stderr)
        return result.stderr

    def inspect(self, data, ok=True):
        self.file.write_bytes(data)
        return self.run_native("--inspect-bundle", self.file, ok=ok)

    def replay(self, data, *pins, ok=True, compiler=COMPILER, work=None):
        self.file.write_bytes(data)
        if work is None:
            work = Path(tempfile.mkdtemp(dir=self.work, prefix="private ' $() "))
        return self.run_native("--verify-bundle-sources", self.file, "--work-dir", work,
                               "--project", ROOT, "--slopc", compiler,
                               *(arg for pin in pins for arg in ("--component", pin)), ok=ok)

    def compare(self, data, *pins):
        nodes = bundle.graph(data)
        checked = verify.check_nodes(nodes, COMPILER)
        raw = self.inspect(data)
        self.assertEqual(self.inspect(data), raw)
        summary = json.loads(raw)
        self.assertEqual(summary["root_sha256"], sha256(data).hexdigest())
        self.assertEqual(summary["format"], nodes[summary["root_sha256"]].carried.format)
        self.assertEqual([node["sha256"] for node in summary["nodes"]], list(nodes))
        questions = 0
        for row, (key, lib) in zip(summary["nodes"], nodes.items(), strict=True):
            spec = checked[key].spec
            names = lib.carried.exports
            signatures = {name: spec.signature(name) for name in names}
            actual = wasm_binary.read(lib.code, signatures)
            self.assertEqual(row["format"], lib.carried.format)
            self.assertEqual(row["exports"], list(names))
            self.assertEqual(row["packages"], lib.carried.packages or {})
            self.assertEqual(row["has_code_certificate"], getattr(lib.carried, "code_certificate", None) is not None)
            self.assertEqual((row["memory_pages"], row["memory_limit_pages"]), actual.pages)
            self.assertEqual(row["functions"], [
                dict(name=name, parameters=list(params), results=list(results),
                     body_sha256=sha256(actual.bodies[name]).hexdigest())
                for name, (params, results) in signatures.items()])
            questions += len(json.loads(lib.carried.certificate)["questions"])
        expected = f"verified bundle sources: {len(nodes)} nodes, {questions} source questions\n"
        self.assertEqual(self.replay(data, *pins), expected.encode())

    def test_libraries_and_component_graphs(self):
        for data in (self.scalar, self.pair, self.chain, self.diamond):
            with self.subTest(key=sha256(data).hexdigest()):
                self.compare(data)
        leaf, pair = (self.base / name for name in ("digit.wasm", "decimal_pair.wasm"))
        self.compare(self.diamond, leaf, pair)
        # The direct dependency is itself a graph, so restoring it must
        # include the complete, sorted transitive table and linked digest.
        for name in ("digit", "decimal_hundreds", "decimal_pair", "decimal_triple"):
            shutil.copy(EXAMPLES / (name + ".slop"), self.work)
        status = self.work / "status.slop"
        status.write_text("use decimal_triple.{parse_triple}\n"
                          "pub fn status(d:u8)->u16 requires 48<=d<=57 ensures out==200+d-48 = parse_triple(50,48,d)\n")
        outer = build(status, self.work / "status.wasm", "status", self.base / "decimal_triple.wasm")
        self.compare(outer, leaf, pair)
        wide = self.work / "wide.slop"
        wide.write_text("pub fn same(x:u64)->u64 !{} ensures out==x = x\n")
        self.compare(build(wide, self.work / "wide.wasm", "same"))
        for pins in ((leaf, leaf), (self.file,), (self.base / "validated.wasm",), (self.base / "decimal_year.wasm",)):
            self.replay(self.diamond, *pins, ok=False)
        copy = self.work / "same.wasm"
        copy.write_bytes(leaf.read_bytes())
        self.replay(self.diamond, leaf, copy, ok=False)

    def test_read_only_and_writable_slices(self):
        for name, export, *others in (
                ("newline", "locate"), ("row_byte", "first_byte_or"), ("byte_search", "first_line"),
                ("buffers", "copy", "fill", "to_upper", "reverse", "replace_byte", "exchange"),
                ("life_step", "life_step")):
            with self.subTest(name=name):
                data = build(EXAMPLES / (name + ".slop"), self.work / (name + ".wasm"), export, exports=others)
                self.compare(data)

    def test_locks_and_transitive_manifests(self):
        app, pkg, base = (self.work / name for name in ("app", "pkg", "base"))
        app.mkdir()
        pkg.mkdir()
        (base / "deep").mkdir(parents=True)
        (base / "deep/one.slop").write_text("pub fn one()->u8 !{} ensures out==1 = 1\n")
        (base / "deep.slop").write_text("// beside a directory of the same name\n")
        (pkg / "spare.slop").write_text("// unused λ\n")
        entry = app / "answer.slop"
        entry.write_text("use math.calc.{add_one}\npub fn answer()->u8 !{} ensures out==42 = add_one(41)\n")
        for nested in (False, True):
            if nested:
                (pkg / "slop.packages").write_text(f"# original path\nbase  ../base {digest(base)}\n")
            prefix = "use base.deep.one.{one}\n" if nested else ""
            (pkg / "calc.slop").write_text(prefix + "pub fn add_one(n:u8)->u8 !{} requires n<255 "
                                         "ensures out==n+1 = n+" + ("one()" if nested else "1") + "\n")
            (app / "slop.packages").write_text(f"math ../pkg {digest(pkg)}\n")
            data = build(entry, self.work / "answer.wasm", "answer")
            self.compare(data)
            for update in (
                    lambda d: d["package_files"][-1].update(source="modified"),
                    lambda d: d["packages"].update(math="0"*64),
                    lambda d: d["modules"][1].update(source="other"),
                    lambda d: d["modules"][0].pop("id"),
                    lambda d: d["modules"][0].update(id="lib.slop"),
                    lambda d: d["package_files"].append(d["package_files"][0]),
                    lambda d: d.pop("packages"), lambda d: d.pop("package_files")):
                self.inspect(change(data, update), False)
            for path in ("../outside.slop", "a/./file.slop", "a//b.slop", "/a.slop", "a\\b.slop", "a\0.slop"):
                self.inspect(change(data, lambda d: d["package_files"][0].update(path=path)), False)
        src = app / "result.slop"
        src.write_text("use answer.{answer}\npub fn result()->u8 !{} ensures out==42 = answer()\n")
        dep = self.work / "answer.wasm"
        self.compare(build(src, self.work / "result.wasm", "result", dep), dep)
        for replacement in ("", "base  ../base ", "base ../other ", "base ../base " + "0"*64 + "\n"):
            def altered(d):
                row = next(f for f in d["package_files"] if f["path"] == "slop.packages")
                row["source"] = replacement
            self.inspect(change(data, altered), False)

    def test_wasm_framing_and_leb(self):
        code, evidence = bundle.split(self.scalar)
        custom = self.scalar[len(code):]
        body = b"\x0dslop.evidence" + evidence
        size = uleb(len(body))
        wrong_length = size[:-1] + bytes([size[-1] | 128, 0])
        for raw in (b"", code, self.scalar + b"\0", self.scalar + custom, code + section(0, b"\x04name") + custom,
                    code + section(0, b"\x0dSlop.evidence" + evidence), code[:8] + custom + code[8:],
                    code + b"\0" + wrong_length + body, code + section(0, b"\x8d\0" + body[1:]),
                    self.scalar[1:], self.scalar.replace(b"asm\1", b"asm\2", 1)):
            with self.assertRaises(verified.Failure):
                bundle.graph(raw)
            self.inspect(raw, False)
        for n in (*range(8), *range(len(code)-5, len(code)+8), *range(len(code)+8, len(self.scalar), 173)):
            self.inspect(self.scalar[:n], False)

        def global_section(encoded):
            return section(6, b"\x01\x7f\x01\x41" + encoded + b"\x0b")

        signature = {"selected": ((32,), (32,))}
        for s32 in (b"\0", b"\x80\x00", b"\xff\xff\xff\xff\x07", b"\x80\x80\x80\x80\x78",
                    b"\xff\xff\xff\xff\x7f"):
            valid = simple(glob=global_section(s32), functions=b"\x81\x80\x80\x80\x00\x80\x00",
                           table=section(4, b"\1\x70\1\0\1"), memory=b"\1\1\x80\x02\x80\x80\x04")
            decoded = wasm_binary.read(valid, signature)
            node, = json.loads(self.inspect(bundle.attach(valid, evidence)))["nodes"]
            self.assertEqual((node["memory_pages"], node["memory_limit_pages"]), decoded.pages)
            self.assertEqual(node["functions"][0]["body_sha256"], sha256(decoded.bodies["selected"]).hexdigest())
        for bad in (simple(imports=section(2, b"\0")), simple() + section(11, b"\0"), simple() + section(12, b"\0"),
                    simple(table=section(4, b"\1\x70\0\2")), simple(table=section(4, b"\1\x6f\0\0")),
                    simple(glob=global_section(b"\x80\x80\x80\x80\x08")),
                    simple(glob=global_section(b"\x80\x80\x80\x80\x77")),
                    simple(glob=global_section(b"\x80"*5 + b"\0")), simple(glob=section(6, b"\1\x7f\0\x41\0\x0b")),
                    simple(memory=b"\1\0\x81\2"), simple(memory=b"\1\1\2\1"), simple(memory=b"\1\1\1\x81\x80\4"),
                    simple(memory=b"\1\2\1"), simple(memory=b"\1\0\1\0"), simple(memory=b"\0"),
                    simple(functions=b"\1\1"), simple(functions=b"\x81\x80\x80\x80\x10\0"),
                    simple(functions=b"\x81\x80\x80\x80\x80\0\0"), simple(functions=b"\x42"),
                    simple(types=b"\1\x60\1\x7d\1\x7f"), simple(types=b"\x43"), simple(types=b"\1\x60\x21"),
                    simple(types=b"\1\x60\0\2\x7f\x7f"), simple(exports=b"\2\6memory\2\0\6memory\2\0"),
                    simple(exports=b"\1\6memory\2\0"), simple(bodies=b"\0"), simple(bodies=b"\1\4\0"),
                    simple(bodies=b"\1\1\0\0"), simple() + section(10, b"\0")):
            with self.subTest(code=bad[-40:]):
                with self.assertRaises(wasm_binary.Invalid):
                    wasm_binary.read(bad, signature)
                self.inspect(bundle.attach(bad, evidence), False)
        other = simple(types=b"\1\x60\1\x7e\1\x7f")
        self.assertIn(b"signature", self.replay(bundle.attach(other, evidence), ok=False))

    def test_canonical_json_and_schema(self):
        code, evidence = bundle.split(self.scalar)
        for bad in (b" " + evidence, evidence + b"\n", evidence[:-1], b"[]", b"["*500,
                    evidence.replace(b'"entry":', b'"entry": "other","entry":', 1),
                    evidence.replace(b'"library":', b'"library":false,"library":', 1),
                    evidence.replace(b"validated", b"\\u0076alidated", 1),
                    evidence.replace(b"\\n", b"\\u000a", 1), evidence.replace(b"\\n", b"\\/", 1),
                    evidence.replace(b"validated", "validäted".encode(), 1),
                    evidence.replace(b'"usize_bits":32', b'"usize_bits":-0'),
                    *[evidence.replace(b'"usize_bits":32', b'"usize_bits":' + x) for x in
                      (b"3.2", b"32e0", b"NaN", b"01", b"1"*4301)],
                    json.dumps(dict(reversed(json.loads(evidence).items())), separators=(",", ":")).encode()):
            with self.assertRaises(verified.Failure):
                bundle.decode(bad)
            self.inspect(bundle.attach(code, bad), False)
        for key in set(json.loads(evidence)) - {"code_certificate"}:
            self.inspect(change(self.scalar, lambda d: d.pop(key)), False)
        for update in ({"format": "unknown"}, {"target": "native"}, {"entry": "status"}, {"extra": 0},
                       {"certificate": []}, {"modules": []}, {"code_certificate": None},
                       {"exports": []}, {"exports": ["selected", "selected"]}, {"exports": ["main"]},
                       {"exports": ["memory"]}, {"exports": ["_start"]}, {"exports": ["x"*201]},
                       {"exports": [f"x{i}" for i in range(65)]}):
            self.inspect(change(self.scalar, lambda d: d.update(update)), False)
        proof = {"big": 10**300, "text": "\u0001\b\f\n\r\t\"\\\x7fá🧩"}
        extended = change(self.scalar, lambda d: d.update(code_certificate=proof))
        self.assertTrue(json.loads(self.inspect(extended))["nodes"][0]["has_code_certificate"])
        self.replay(extended)
        for old, new in ((b"\\u007f", b"\\u007F"), (b"\\u00e1", b"\\u00E1"), (b"\\t", b"\\u0009")):
            self.inspect(extended.replace(old, new, 1), False)

    def test_paths_sources_and_limits(self):
        for path in ("", ".", "..", "../escape", "lib/a", "lib\\a", "a.", ".a", "a..b", "a\0", "a\n",
                     "a b", "stätus", "-a", "1a", "con", "NUL", "lib.aux", "com1.a", "lib.LpT0", "prn",
                     "std", "std.status", "Std.status", "STD", "x"*201):
            with self.subTest(path=path):
                self.inspect(change(self.scalar, lambda d: d["modules"][1].update(path=path)), False)
        for paths in (("status",), ("Status",), ("lib.a", "LIB.b"), ("lib.a", "lib.A")):
            self.inspect(change(self.scalar, lambda d: d["modules"].extend(
                dict(path=p, role="project", source="") for p in paths)), False)
        for fields in ({"package": "lib"}, {"role": "std"}, {"mode": "0777"}, {"role": "other"},
                       {"source": None}, {"id": "wrong.slop"}):
            self.inspect(change(self.scalar, lambda d: d["modules"][1].update(fields)), False)

        def altered(doc):
            doc["modules"][0]["source"] += "// changed\n"

        for update in (altered, lambda d: d["modules"].append(dict(path="extra", role="project", source="")),
                       lambda d: d["modules"].pop(), lambda d: d["certificate"]["questions"].pop(),
                       lambda d: d["certificate"]["questions"][0].update(question="0"*64),
                       lambda d: d["certificate"]["questions"][0].update(witness=["invalid"]),
                       lambda d: d["certificate"].update(extra=1)):
            data = change(self.scalar, update)
            self.replay(data, ok=False)
            with self.assertRaises(verified.Failure):
                verify.check(data, COMPILER)
        self.inspect(change(self.scalar, lambda d: d.update(modules=d["modules"]*129)), False)
        self.inspect(bundle.attach(simple(), b" "*(bundle.MAX_SIZE+1)), False)
        self.inspect(bundle.attach(simple(bodies=bytes(wasm_binary.MAX_SIZE)), b"{}"), False)
        with self.file.open("wb") as f:
            f.truncate(bundle.MAX_FILE+1)
        self.run_native("--inspect-bundle", self.file, ok=False)

    def test_graph_rejects_missing_cycles_unrelated_and_forged_rows(self):
        def cycle(doc):
            key, row = next(iter(doc["components"].items()))
            row["certificate"]["unit"]["component_sha256"] = key

        def disconnected(doc):
            doc["components"]["0"*64] = next(iter(doc["components"].values()))

        def missing(doc):
            doc["components"].pop(next(iter(doc["components"])))

        def row(doc):
            return next(iter(doc["components"].values()))

        for update in (cycle, disconnected, missing, lambda d: d.update(code_sha256="0"*64),
                       lambda d: row(d).update(code="AB=="), lambda d: row(d).update(extra=True),
                       lambda d: row(d).update(modules=["digit", "digit"]), lambda d: row(d).update(modules=[]),
                       lambda d: row(d).update(code=b64encode(simple()).decode()),
                       lambda d: row(d)["certificate"]["questions"].pop(),
                       lambda d: row(d).update(packages={}), lambda d: row(d).update(code_certificate=1),
                       lambda d: row(d).update(code_certificate={"changed": True})):
            self.inspect(change(self.diamond, update), False)
        for invalid in ([], ["a"*64], ["a"*64]*2, ["f"*64, "a"*64], "F"*64, "a"*63, 1, None):
            self.inspect(change(self.chain, lambda d: d["certificate"]["unit"].update(component_sha256=invalid)),
                         False)
        for invalid in ("", "AB==", "AAB=", "A=B=", "AA==AAAA", "AAA", "a_aa", "////\n",
                        b64encode(self.pair).decode()):
            self.inspect(change(self.pair, lambda d: d.update(component=invalid)), False)
        self.replay(change(self.pair, lambda d: d["certificate"]["unit"].update(component_sha256="f"*64)),
                    ok=False)

    def test_restoration_includes_code_certificate_at_each_level(self):
        proof = {"format": "opaque", "question": [1, False, "\u00e9"]}
        leaf_key = sha256(self.files["digit"]).hexdigest()
        pair_key = sha256(self.pair).hexdigest()
        leaf = change(self.files["digit"], lambda d: d.update(code_certificate=proof))
        new_leaf = sha256(leaf).hexdigest()

        def patch_pair(d):
            d.update(component=b64encode(leaf).decode(), code_certificate=proof)
            d["certificate"]["unit"]["component_sha256"] = new_leaf

        pair = change(self.pair, patch_pair)
        new_pair = sha256(pair).hexdigest()

        def patch_root(d):
            table = d["components"]
            table[new_leaf] = dict(table.pop(leaf_key), code_certificate=proof)
            table[new_pair] = dict(table.pop(pair_key), code_certificate=proof)
            table[new_pair]["certificate"]["unit"]["component_sha256"] = new_leaf
            d["certificate"]["unit"]["component_sha256"] = new_pair
            d["code_certificate"] = proof

        chain = change(self.chain, patch_root)
        nodes = json.loads(self.inspect(chain))["nodes"]
        self.assertEqual([r["sha256"] for r in nodes], [new_leaf, new_pair, sha256(chain).hexdigest()])
        self.assertTrue(all(r["has_code_certificate"] for r in nodes))
        self.replay(chain)
        for key in (new_leaf, new_pair):
            self.inspect(change(chain, lambda d: d["components"][key].pop("code_certificate")), False)

    def test_component_boundary_covers_proof_and_runtime_references(self):
        digit = self.work / "digit.slop"
        digit.write_text((EXAMPLES / "digit.slop").read_text() + "\npub fn echo(x:u8)->u8 ensures out==x = x\n")
        leaf = build(digit, self.work / "leaf.wasm", "digit_value")

        def replace_leaf(d):
            d.update(component=b64encode(leaf).decode())
            d["modules"][1]["source"] = digit.read_text()
            d["certificate"]["unit"]["component_sha256"] = sha256(leaf).hexdigest()

        for contract, body in (("out==a", "echo(a)"), ("out==echo(a)", "a")):
            def use_helper(doc):
                replace_leaf(doc)
                doc["modules"][0]["source"] = ("use digit.{echo}\n"
                                              f"pub fn parse_pair(a b:u8)->u8 ensures {contract} = {body}\n")

            raw = change(self.pair, use_helper)
            self.assertIn(b"uncertified component function", self.replay(raw, ok=False))
        mismatch = change(self.pair, lambda d: d["modules"][1].update(source=digit.read_text()))
        self.assertIn(b"component import", self.replay(mismatch, ok=False))

    def test_writable_component(self):
        write = self.work / "write.slop"
        write.write_text("""pub fn put(mut dst:[u8],v:u8)->Unit !{state}
  ensures all(0,dst.len,|i| dst[i]==(if i==0 then v else old(dst[i])))
= { if dst.len>0 { dst.set(0,v) } }
""")
        erase = self.work / "erase.slop"
        erase.write_text("""use write.{put}
pub fn erase(mut data:[u8])->Unit !{state}
  ensures all(0,data.len,|i| data[i]==(if i==0 then 0 else old(data[i])))
= put(mut data,0)
""")
        dep = self.work / "write.wasm"
        build(write, dep, "put")
        self.compare(build(erase, self.work / "erase.wasm", "erase", dep), dep)

    def test_exclusive_unpack_and_regular_files(self):
        self.file.write_bytes(self.scalar)
        link = self.work / "link"
        link.symlink_to(self.file)
        self.run_native("--inspect-bundle", link, ok=False)
        self.run_native("--inspect-bundle", self.work, ok=False)
        self.run_native("--inspect-bundle", "-", ok=False)
        self.run_native("--verify-bundle-sources", self.file, ok=False)
        cert = self.work / "proof"
        cert.write_bytes(bundle.library(self.scalar)[1].certificate)
        certlink = self.work / "proof link"
        certlink.symlink_to(cert)
        self.run_native("--parse-cert", certlink, ok=False)
        parent = self.work / "parent link"
        parent.symlink_to(self.work, target_is_directory=True)
        self.run_native("--inspect-bundle", parent / self.file.name)
        dest = self.work / "private"
        dest.mkdir()
        (dest / "n0").symlink_to(self.work, target_is_directory=True)
        self.replay(self.scalar, work=dest, ok=False)
        self.assertFalse((self.work / "project").exists())
        (dest / "n0").unlink()
        self.replay(self.scalar, work=dest)
        self.replay(self.scalar, work=dest, ok=False)
        self.replay(self.pair, link, ok=False)
        for m in bundle.library(self.scalar)[1].modules:
            self.assertEqual((dest / "n0" / m.file).read_bytes(), m.source)

    def test_stale_bundle_and_pin(self):
        pin = self.work / "pinned digit.wasm"
        wrapper = self.work / "local slopc"
        for changed in (self.file, pin):
            pin.write_bytes(self.files["digit"])
            wrapper.write_text(f"""#!{sys.executable}
from pathlib import Path
import os, sys
p = Path({str(changed)!r})
tmp = p.with_suffix('.replacement')
tmp.write_bytes(b'changed')
tmp.replace(p)
os.execv({str(COMPILER)!r}, [{str(COMPILER)!r}, *sys.argv[1:]])
""")
            wrapper.chmod(0o700)
            self.assertIn(b"changed during verification", self.replay(self.pair, pin, compiler=wrapper, ok=False))

    def test_compiler_must_report_the_exact_modules_and_sources(self):
        wrapper = self.work / "local slopc"
        for mutation in ("rows.reverse()", "rows.pop()", "rows[0]['path'] += 'x'", "rows[0]['source'] += ' '"):
            wrapper.write_text(f"""#!{sys.executable}
import json, subprocess, sys
unit = json.loads(subprocess.check_output([{str(COMPILER)!r}, *sys.argv[1:]]))
rows = unit['modules']
{mutation}
print(json.dumps(unit))
""")
            wrapper.chmod(0o700)
            self.assertIn(b"loaded module", self.replay(self.scalar, compiler=wrapper, ok=False))


if __name__ == "__main__":
    unittest.main()
