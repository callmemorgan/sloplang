import json
import os
from pathlib import Path
import random
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import fmt  # noqa: E402
import lsp_server  # noqa: E402
from lsp_server import Change, Lines, rewritten  # noqa: E402
import names  # noqa: E402
from tools.test_pkg import FILES, project, relock  # noqa: E402

COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()
MATH = """\
// Twice a number.
pub fn double(x:usize)->usize
  requires x<100
= x+x
pub type Point = { across:usize, name:Bytes }
"""
MAIN = """\
use lib.math.{double,Point}
type Reply = Yes(usize) | No
fn pick(r:Reply)->usize = match r {
  Yes(n) => double(n),
  No => 0
}
fn main()->Unit = {
  let v=pick(Yes(2))
  let p=Point(v,"é😀")
  print_num(p.across)
}
"""
FOREVER = """\
import os, sys, time
if "--json" in sys.argv and "--tree" not in sys.argv:
    with open(os.environ["STARTED"], "a") as file:
        file.write(f"{os.getpid()}\\n")
    if b"slow" in b"".join(open(path, "rb").read() for path in sys.argv if path.endswith(".slop") and os.path.exists(path)):
        # Whoever started it can go away first.
        parent = os.getppid()
        while os.getppid() == parent:
            time.sleep(.05)
        sys.exit(1)
os.execv(os.environ["REAL"], [os.environ["REAL"], *sys.argv[1:]])
"""


class Client:
    """An editor that talks to the server."""

    def __init__(self, folder, *options, start=True, units=("utf-16",), command=None, more=None, plain=False, **env):
        self.folder, self.log = Path(folder), tempfile.TemporaryFile()
        self.process = subprocess.Popen(command or [sys.executable, str(ROOT / "tools/lsp_server.py"), *options], cwd="/", stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=self.log, env={**os.environ, "SLOPC": str(COMPILER), **env})
        self.count, self.buffer, self.notes, self.shown, self.sources = 0, b"", [], {}, {}
        if start:
            self.info = self.ask("initialize", {"processId": os.getpid(), "rootUri": self.uri("."), **(more or {}), "capabilities": {} if plain else {
                "general": {"positionEncodings": list(units)}, "workspace": {"workspaceEdit": {"documentChanges": True}},
                "textDocument": {"documentSymbol": {"hierarchicalDocumentSymbolSupport": True}, "rename": {"prepareSupport": True}, "hover": {"contentFormat": ["markdown", "plaintext"]}}}})
            self.tell("initialized", {})

    def uri(self, name):
        return name if ":" in name else "file://" + quote(os.path.normpath(self.folder / name))

    def raw(self, data):
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def send(self, message):
        body = message if isinstance(message, bytes) else json.dumps(message).encode()
        self.raw(b"Content-Length: %d\r\n\r\n" % len(body) + body)

    def tell(self, method, params=None):
        self.send({"jsonrpc": "2.0", "method": method, **({} if params is None else {"params": params})})

    def request(self, method, params=None):
        self.count += 1
        self.send({"jsonrpc": "2.0", "id": self.count, "method": method, **({} if params is None else {"params": params})})
        return self.count

    def read(self, limit=60):
        """The next message, or None at the end. Nothing but messages may come out."""
        while True:
            head, found, rest = self.buffer.partition(b"\r\n\r\n")
            if found:
                assert head.startswith(b"Content-Length: "), head
                size = int(head[16:])
                if len(rest) >= size:
                    self.buffer = rest[size:]
                    message = json.loads(rest[:size])
                    assert message["jsonrpc"] == "2.0", message
                    return message
            if not select.select([self.process.stdout], [], [], limit)[0]:
                raise AssertionError("no answer")
            more = os.read(self.process.stdout.fileno(), 1 << 20)
            if not more:
                assert not self.buffer, self.buffer
                return None
            self.buffer += more

    def note(self, message):
        self.notes.append(message)
        if message["method"] == "textDocument/publishDiagnostics":
            params = message["params"]
            self.shown[params["uri"]] = params.get("version"), params["diagnostics"]

    def wait(self, id):
        while True:
            message = self.read()
            assert message is not None, "the server ended"
            if "method" not in message:
                assert message["id"] == id, message
                return message
            self.note(message)

    def ask(self, method, params=None):
        message = self.wait(self.request(method, params))
        return message["error"] if "error" in message else message["result"]

    def at(self, name, text, more=0, **rest):
        """The place of some text in a file that's open, or else on disk."""
        source = self.sources.get(name) or (self.folder / name).read_text()
        start = source.index(text) + more
        before = source[:start]
        column = before[before.rfind("\n") + 1:]
        return {"textDocument": {"uri": self.uri(name)}, "position": {"line": before.count("\n"), "character": len(column.encode("utf-16-le")) // 2}, **rest}

    def open(self, name, text=None, version=1):
        text = (self.folder / name).read_text() if text is None else text
        self.sources[name] = text
        self.tell("textDocument/didOpen", {"textDocument": {"uri": self.uri(name), "languageId": "slop", "version": version, "text": text}})

    def change(self, name, text, version):
        self.sources[name] = text
        self.tell("textDocument/didChange", {"textDocument": {"uri": self.uri(name), "version": version}, "contentChanges": [{"text": text}]})

    def save(self, name):
        self.tell("textDocument/didSave", {"textDocument": {"uri": self.uri(name)}})

    def problems(self, name, version=1, until=lambda rows: True):
        """What the server shows for one version of a file."""
        end = time.monotonic() + 60
        while time.monotonic() < end:
            found = self.shown.get(self.uri(name))
            if found and found[0] == version and until(found[1]):
                return [(row["range"]["start"]["line"], row["range"]["start"]["character"], row["severity"], row["message"]) for row in found[1]]
            message = self.read(max(.1, end - time.monotonic()))
            assert message is not None and "method" in message, message
            self.note(message)
        raise AssertionError(self.shown)

    def close(self):
        """Leave like an editor."""
        with self.process:
            assert self.ask("shutdown") is None
            self.tell("exit")
            code, more = self.process.wait(60), self.read()
            assert more is None, more
        self.log.close()
        return code

    def kill(self):
        if self.process.poll() is None:
            # Give the server a chance to stop any commands that a failed test left running.
            self.process.terminate()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()
        self.log.close()

    def said(self):
        self.log.seek(0)
        return self.log.read().decode()


def applied(source, edits, unit="utf-16"):
    """What an editor makes of some edits."""
    data = source.encode()
    lines = Lines(data)
    rows = [(lines.offset(edit["range"]["start"], unit), lines.offset(edit["range"]["end"], unit), edit["newText"].encode()) for edit in edits]
    for start, end, text in sorted(rows, reverse=True):
        data = data[:start] + text + data[end:]
    return data.decode()


class LspTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.outside = Path(folder.name).resolve()
        self.work = self.outside / "project"
        self.write({"lib/math.slop": MATH, "main.slop": MAIN})

    def write(self, files, folder=None):
        for name, text in files.items():
            path = (folder or self.work) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text if isinstance(text, bytes) else text.encode())

    def client(self, *options, folder=None, **rest):
        client = Client(folder or self.work, *options, TMPDIR=str(self.outside), **rest)
        self.addCleanup(client.kill)
        return client

    def snapshot(self):
        return {str(path.relative_to(self.work)): path.read_bytes() for path in sorted(self.work.rglob("*")) if path.is_file()}

    # Locked packages

    def packages(self, folder="proj", **files):
        """An editor with a project that has the packages of tools/test_pkg.py next to it."""
        shutil.rmtree(self.work)
        project(self.outside, {"proj/main.slop": "use math.calc.{answer,origin}\nfn main()->Unit !{io} = {\n  let place=origin()\n  print_num(answer()+%place.x)\n}\n", **files})
        return self.client(folder=self.outside / folder)

    def offers(self, client, name, text, more):
        return {row["label"]: row for row in client.ask("textDocument/completion", client.at(name, text, more))}

    def test_names_in_locked_packages(self):
        client = self.packages()
        client.open("main.slop")
        self.assertEqual(client.problems("main.slop"), [])
        shown = client.ask("textDocument/hover", client.at("main.slop", "answer()"))["contents"]["value"]
        self.assertEqual(shown, "```slop\npub fn answer()->usize !{}\n  ensures out==42\n```\n\n`../pkg/calc.slop:4`")
        self.assertIn("Point", client.ask("textDocument/hover", client.at("main.slop", "place="))["contents"]["value"])
        for text, more, name, line in (("answer()", 0, "../pkg/calc.slop", 3), ("math.calc", 1, "../pkg/calc.slop", 0)):
            place = client.ask("textDocument/definition", client.at("main.slop", text, more))
            self.assertEqual((place["uri"], place["range"]["start"]["line"]), (client.uri(name), line))
        # The editor opens the package from there, and goes on to the next one.
        client.open("../pkg/calc.slop")
        place = client.ask("textDocument/definition", client.at("../pkg/calc.slop", "number()"))
        self.assertEqual((place["uri"], place["range"]["start"]["line"]), (client.uri("../util/bits.slop"), 2))
        self.assertIn("How many bits there are.", client.ask("textDocument/hover", client.at("../pkg/calc.slop", "number()"))["contents"]["value"])
        self.assertEqual([row["name"] for row in client.ask("textDocument/documentSymbol", {"textDocument": {"uri": client.uri("../pkg/calc.slop")}})], ["Point", "answer", "origin", "wrapped"])
        self.assertEqual(client.problems("../pkg/calc.slop"), [])
        found = client.ask("textDocument/references", client.at("main.slop", "answer()"))
        self.assertEqual([row["uri"].rpartition("/")[2] for row in found], ["calc.slop", "main.slop", "main.slop"])
        # A rename would break the lock.
        error = client.ask("textDocument/rename", client.at("main.slop", "answer()", newName="reply"))
        self.assertIn("is in the package math, and a rename would break its lock in", error["message"])
        self.assertEqual(client.close(), 0)

    def test_imports_from_locked_packages(self):
        client = self.packages()
        text = (self.outside / "proj/main.slop").read_text()
        client.open("main.slop")
        client.problems("main.slop")
        for number, (line, offered) in enumerate((("use m", {"math": "locked package"}), ("use math.", {"calc": "module", "local": "module"}), ("use u", {}), ("use math.calc.{wr", {"wrapped": "pub fn wrapped(n:usize)->Bits !{}"})), 2):
            client.change("main.slop", f"{line}\n{text}", number)
            self.assertEqual({name: row["detail"] for name, row in self.offers(client, "main.slop", line, len(line)).items()}, offered, line)
        client.change("main.slop", text.replace("print_num(answer()+%place.x)", "wrap"), 6)
        offer = self.offers(client, "main.slop", "wrap", 4)["wrapped"]
        self.assertEqual([row["newText"] for row in offer["additionalTextEdits"]], [",wrapped"])
        # An unknown name gets the same import.
        client.change("main.slop", text.replace("answer()+%place.x", "twice(1)"), 7)
        rows = client.problems("main.slop", 7)
        self.assertEqual([row[3] for row in rows], ["unknown function twice"])
        actions = client.ask("textDocument/codeAction", {"textDocument": {"uri": client.uri("main.slop")}, "range": {"start": {"line": 3, "character": 12}, "end": {"line": 3, "character": 12}},
                                                         "context": {"diagnostics": client.shown[client.uri("main.slop")][1]}})
        self.assertIn("use math.local.{twice}", json.dumps(actions))
        self.assertNotIn("util.bits", json.dumps(actions))
        self.assertEqual(client.close(), 0)

    def test_a_lock_that_does_not_hold(self):
        client, wrong = self.packages(), "util: expected SHA-256"
        client.open("main.slop")
        client.problems("main.slop")
        (self.outside / "util/bits.slop").write_text(FILES["util/bits.slop"] + "// more\n")
        client.tell("workspace/didChangeWatchedFiles", {"changes": []})
        rows = client.problems("main.slop", until=bool)
        self.assertEqual([(row[0], row[2]) for row in rows], [(0, 1)])
        self.assertTrue(rows[0][3].startswith(f"This program doesn't compile. ../pkg/slop.packages:1: {wrong}"), rows)
        # The text next to the project isn't the one that the lock covers.
        self.assertIsNone(client.ask("textDocument/definition", client.at("main.slop", "answer()")))
        relock(self.outside)
        client.tell("workspace/didChangeWatchedFiles", {"changes": []})
        self.assertEqual(client.problems("main.slop", until=lambda rows: not rows), [])
        self.assertIsNotNone(client.ask("textDocument/definition", client.at("main.slop", "answer()")))
        self.assertEqual(client.close(), 0)

    def test_a_package_inside_the_open_folder(self):
        client = self.packages(".")
        client.open("proj/main.slop")
        client.open("pkg/calc.slop")
        client.open("proj/slop.packages")
        for name in ("proj/main.slop", "pkg/calc.slop", "proj/slop.packages"):
            self.assertEqual(client.problems(name), [])
        # The package differs from its lock now, but names still lead there.
        client.change("pkg/calc.slop", "// more\n" + client.sources["pkg/calc.slop"], 2)
        rows = client.problems("proj/slop.packages", until=bool)
        self.assertEqual([row[:3] for row in rows], [(0, 0, 1)])
        self.assertIn("math: expected SHA-256", rows[0][3])
        place = client.ask("textDocument/definition", client.at("proj/main.slop", "answer()"))
        self.assertEqual((place["uri"], place["range"]["start"]["line"]), (client.uri("pkg/calc.slop"), 4))
        client.change("pkg/calc.slop", FILES["pkg/calc.slop"], 3)
        self.assertEqual(client.problems("proj/slop.packages", until=lambda rows: not rows), [])
        # Without its folder, a file of a package can't be imported.
        line = "use p"
        client.change("proj/main.slop", f"{line}\n{client.sources['proj/main.slop']}", 2)
        self.assertEqual({name: row["detail"] for name, row in self.offers(client, "proj/main.slop", line, len(line)).items()}, {})
        self.assertEqual(client.close(), 0)

    def test_proofs_with_locked_packages(self):
        main = "use math.calc.{answer}\nfn more()->usize ensures out==43 = answer()+1\nfn less()->usize ensures out==44 = answer()+1\nfn main()->Unit !{io} = print_num(more()+%less())\n"
        shutil.rmtree(self.work)
        project(self.outside, {"proj/main.slop": main})
        client = self.client("--contracts", folder=self.outside / "proj")
        client.open("main.slop")
        self.assertEqual(client.problems("main.slop"), [])
        client.save("main.slop")
        rows = client.problems("main.slop", until=bool)
        self.assertEqual([row[0] for row in rows], [2], rows)
        self.assertEqual(client.close(), 0)

    # Mistakes

    def test_mistakes_of_unsaved_text(self):
        client, before = self.client(), self.snapshot()
        client.open("main.slop")
        self.assertEqual(client.problems("main.slop"), [])
        client.change("main.slop", MAIN.replace("double(n)", 'double("x")'), 2)
        self.assertEqual(client.problems("main.slop", 2), [(3, 19, 1, "type mismatch (argument 1 of double: expected usize, got Bytes)")])
        client.change("main.slop", MAIN.replace("double(n)", "double(n"), 3)
        self.assertEqual(client.problems("main.slop", 3), [(4, 5, 1, "expected ) here, found =>")])
        client.change("main.slop", MAIN, 4)
        self.assertEqual(client.problems("main.slop", 4), [])
        # What's wrong in one open file can show in another one.
        client.open("lib/math.slop", MATH.replace("(x:usize)", "(x y:usize)"))
        self.assertEqual(client.problems("lib/math.slop"), [])
        self.assertEqual(client.problems("main.slop", 4, bool), [(3, 12, 1, "wrong number of arguments")])
        # Without the open text, the file on disk counts again.
        client.tell("textDocument/didClose", {"textDocument": {"uri": client.uri("lib/math.slop")}})
        self.assertEqual(client.problems("main.slop", 4, lambda rows: not rows), [])
        self.assertEqual(client.close(), 0)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual([path.name for path in self.outside.iterdir()], ["project"])

    def test_a_mistake_in_a_file_that_uses_an_open_one(self):
        client = self.client()
        client.open("lib/math.slop", MATH.replace("double", "twice"))
        self.assertEqual(client.problems("lib/math.slop"), [])
        self.assertEqual(client.problems("main.slop", None, bool), [(0, 14, 1, "unknown import double")])
        client.change("lib/math.slop", MATH, 2)
        self.assertEqual(client.problems("main.slop", None, lambda rows: not rows), [])

    def test_what_the_compiler_leaves_out(self):
        client = self.client()
        client.open("lib/math.slop", MATH + "pub fn first[T](a b:T)->T = a+1\n")
        self.assertEqual(client.problems("lib/math.slop"), [(5, 7, 4, "Nothing uses this generic function, so the compiler hasn't checked it.")])
        big = "// " + "x" * (4 << 20) + "\n" + MAIN
        client.open("big.slop", big)
        self.assertEqual(client.problems("big.slop"), [(0, 0, 3, "Slop doesn't check files over 4 MiB.")])
        # The places in the file on the disk aren't those in the editor.
        self.write({"big.slop": "pub fn big()->usize = \"x\"\n", "use.slop": "use big.{big}\nfn main()->Unit = print_num(big())\n"})
        client.open("use.slop")
        self.assertEqual(client.problems("use.slop"), [(0, 4, 1, "This program doesn't compile. big.slop:1: type mismatch (expected usize, got Bytes)")])
        self.assertEqual(len(client.problems("big.slop")), 1)

    def test_a_file_of_the_compiler(self):
        self.write({"std/core.slop": "", "compiler/part.slop": "fn go(x:Type)->Type = x\n"})
        client = self.client()
        client.open("compiler/part.slop")
        [(line, _, severity, message)] = client.problems("compiler/part.slop")
        self.assertEqual((line, severity), (0, 3))
        self.assertIn("only checked the syntax", message)
        client.change("compiler/part.slop", "fn go(x:Type->Type = x\n", 2)
        self.assertEqual(client.problems("compiler/part.slop", 2)[0][2], 1)
        self.assertIn("built into one unit", client.ask("textDocument/prepareRename", {"textDocument": {"uri": client.uri("compiler/part.slop")}, "position": {"line": 0, "character": 3}})["message"] + "built into one unit")

    def test_unchanged_declarations_after_an_edit(self):
        generic = "pub fn first[T](a b:T)->T = a\n"
        name, client = "lib/math.slop", self.client()
        client.open(name, MATH + generic)
        self.assertEqual(client.problems(name)[0][:3], (5, 7, 4))
        # Inserting a line moves the hint. The unchanged caller must be checked against a changed signature.
        moved = "// More\n" + MATH.replace("x:usize", "x y:usize") + generic
        client.change(name, moved, 2)
        self.assertEqual(client.problems(name, 2)[0][:3], (6, 7, 4))
        self.assertEqual(client.problems("main.slop", None, bool)[0][:3], (3, 12, 1))
        # The bytes of the declaration itself can stay the same when its visibility changes.
        client.change(name, MATH.replace("pub fn", "fn") + generic, 3)
        client.problems(name, 3)
        self.assertIn("private", client.problems("main.slop", None, lambda rows: any("private" in row["message"] for row in rows))[0][3])
        client.change(name, MATH, 4)
        self.assertEqual(client.problems(name, 4), [])
        self.assertEqual(client.problems("main.slop", None, lambda rows: not rows), [])

    def test_a_mistake_in_the_library(self):
        # Slop's library is right, so what's wrong is the type that this program uses it with.
        text = "fn one()->usize = 1\nuse std.parse.{try_parse_num}\nfn main()->Unit = match try_parse_num[Bool](\"1\") { Ok(n) => (), Err(e) => () }\n"
        text = "\n".join([text.split("\n")[1], text.split("\n")[0], *text.split("\n")[2:]])
        self.write({"a.slop": text})
        client = self.client("--std-root", str(ROOT / "std"))
        client.open("a.slop")
        [(line, column, severity, message)] = client.problems("a.slop")
        self.assertEqual((line, column, severity), (0, 4, 1))
        self.assertRegex(message, r"^This program doesn't compile\. std/parse\.slop:\d+: type mismatch")
        self.assertEqual(list(client.shown), [client.uri("a.slop")])

    def test_where_imports_start(self):
        # The folder of the file comes before the one that's open in the editor, as for the compiler.
        self.write({"sub/lib/math.slop": "pub fn double(x y:usize)->usize = x+y\n", "sub/main.slop": "use lib.math.{double}\nfn main()->Unit = print_num(double(1,2))\n",
                    "lib/app.slop": "use status.{code}\nfn main()->Unit = print_num(code())\n", "lib/status.slop": "pub fn code()->usize = 7\n", "status.slop": "fn main()->Unit = ()\n"})
        client = self.client()
        for name in ("sub/main.slop", "lib/app.slop", "main.slop"):
            client.open(name)
            self.assertEqual(client.problems(name), [])
        self.assertEqual(set(client.shown), {client.uri(name) for name in ("sub/main.slop", "lib/app.slop", "main.slop")})
        # In a part of a repository, they can also start above it.
        (self.work / ".git").mkdir()
        self.write({"lib/top.slop": "use lib.math.{double}\nfn main()->Unit = print_num(double(1))\n"})
        client = self.client(folder=self.work / "lib")
        client.open("top.slop")
        client.problems("top.slop", 1, bool)
        [note] = [note for note in client.notes if note["method"] == "window/showMessage"]
        self.assertIn(f"Imports in this project start at {self.work}. ", note["params"]["message"])

    def test_the_library_as_a_project(self):
        self.write({"std/core.slop": "", "std/fs.slop": "pub fn one()->usize = 1\n"})
        client = self.client("--std-root", str(self.work / "std"), folder=self.work / "std")
        client.open("fs.slop")
        [(_, _, severity, message)] = client.problems("fs.slop")
        self.assertEqual(severity, 3)
        self.assertIn("this folder is the standard library itself", message)

    def test_files_change_on_disk(self):
        client = self.client()
        client.open("main.slop")
        self.assertEqual(client.problems("main.slop"), [])
        self.write({"lib/math.slop": MATH.replace("(x:usize)", "(x y:usize)")})
        client.tell("workspace/didChangeWatchedFiles", {"changes": [{"uri": client.uri("lib/math.slop"), "type": 2}]})
        self.assertEqual(client.problems("main.slop", 1, bool), [(3, 12, 1, "wrong number of arguments")])
        # A folder where a file was, and the other way round.
        (self.work / "lib/math.slop").unlink()
        self.write({"lib/math.slop/deep.slop": MATH})
        client.change("main.slop", MAIN.replace("lib.math", "lib.math.slop.deep"), 2)
        client.problems("main.slop", 2)
        shutil.rmtree(self.work / "lib/math.slop")
        self.write({"lib/math.slop": MATH})
        client.change("main.slop", MAIN, 3)
        self.assertEqual(client.problems("main.slop", 3), [])

    def test_contracts(self):
        wrong = MATH.replace("  requires x<100\n", "  requires x<100\n  ensures out==x\n")
        client = self.client("--contracts")
        client.open("lib/math.slop", wrong)
        self.assertEqual(client.problems("lib/math.slop"), [])
        self.write({"lib/math.slop": wrong})
        client.save("lib/math.slop")
        [(line, column, severity, message)] = client.problems("lib/math.slop", 1, bool)
        self.assertEqual((line, column, severity), (3, 2, 1))
        self.assertIn("It fails for x=", message)
        # The result says nothing about other text.
        client.change("lib/math.slop", wrong + "// more\n", 2)
        self.assertEqual(client.problems("lib/math.slop", 2), [])
        client.save("lib/math.slop")
        client.problems("lib/math.slop", 2, bool)
        client.change("lib/math.slop", "// " + "x" * names.LARGEST + "\n" + wrong, 3)
        self.assertEqual([row[:3] for row in client.problems("lib/math.slop", 3, bool)], [(0, 0, 3)])

    def contracts(self, files, *opened):
        self.write(files)
        client = self.client("--contracts")
        for name in opened:
            client.open(name)
            client.problems(name)
        return client

    def test_when_a_contract_counts(self):
        wrong = "pub fn same(x:usize)->usize\n  requires x<9\n  ensures out==x\n= x+1\n"
        client = self.contracts({"a.slop": wrong, "claim.slop": "pub fn small(x:usize)->usize = {\n  prove x<5\n  x\n}\n"}, "a.slop", "claim.slop", "main.slop")
        client.save("claim.slop")
        self.assertIn("It fails for x=5", client.problems("claim.slop", 1, bool)[0][3])
        # It waits for a mistake somewhere else to go away.
        client.change("main.slop", MAIN.replace("double(n)", '"x"'), 2)
        client.problems("main.slop", 2, bool)
        client.save("a.slop")
        client.ask("textDocument/hover", client.at("a.slop", "same"))
        client.change("main.slop", MAIN, 3)
        [mistake] = client.problems("a.slop", 1, bool)
        self.assertEqual(mistake[:3], (2, 2, 1))
        # Nothing changes when another file is only opened or closed.
        client.open("lib/math.slop")
        client.problems("lib/math.slop")
        client.tell("textDocument/didClose", {"textDocument": {"uri": client.uri("lib/math.slop")}})
        client.change("claim.slop", client.sources["claim.slop"], 2)
        client.problems("claim.slop", 2)
        self.assertEqual(client.problems("a.slop", 1), [mistake])
        client.tell("textDocument/didClose", {"textDocument": {"uri": client.uri("a.slop")}})
        self.assertEqual(client.problems("a.slop", None), [])

    def test_contracts_of_a_generic_function(self):
        client = self.contracts({"lib/pick.slop": "pub fn pick[T:Copy](a b:T,n:usize)->usize\n  ensures out==n\n= n/2\n", "use.slop": "use lib.pick.{pick}\nfn main()->Unit = print_num(pick(1,2,9))\n"}, "lib/pick.slop", "use.slop")
        client.save("lib/pick.slop")
        [(line, _, severity, message)] = client.problems("lib/pick.slop", 1, bool)
        self.assertEqual((line, severity), (0, 3))
        self.assertIn("nothing in this file uses it", message)
        client.save("use.slop")
        [(line, _, severity, message)] = client.problems("lib/pick.slop", 1, lambda rows: rows and rows[0]["severity"] == 1)
        self.assertEqual(line, 1)

    def test_when_a_contract_stays(self):
        wrong = "pub fn same(x:usize)->usize\n  requires x<9\n  ensures out==x\n= x+1\n"
        away = self.outside / "slopc"
        away.write_text(f'#!/bin/sh\nexec "{COMPILER}" "$@"\n')
        away.chmod(0o755)
        self.write({"a.slop": wrong, "sub/b.slop": wrong})
        folders = [{"uri": "file://" + str(one), "name": one.name} for one in (self.work, self.work / "sub")]
        client = self.client("--contracts", "--std-root", str(ROOT / "std"), more={"workspaceFolders": folders}, SLOPC=str(away))
        for name in ("a.slop", "sub/b.slop"):
            client.open(name)
            self.assertEqual(client.problems(name), [])
            client.save(name)
            [mistake] = client.problems(name, 1, bool)
        # Neither an event that changes nothing nor another folder matters. Each file belongs to one project.
        client.tell("workspace/didChangeWatchedFiles", {"changes": []})
        client.tell("workspace/didChangeWorkspaceFolders", {"event": {"added": [{"uri": "file://" + str(self.outside), "name": "more"}], "removed": []}})
        client.open("main.slop")
        client.problems("main.slop")
        self.assertEqual((client.problems("a.slop"), client.problems("sub/b.slop")), ([mistake], [mistake]))
        self.assertEqual(client.said().count("proved "), 2)
        # An old result says nothing about new text, also while nothing can be checked. Edits don't start the count again.
        away.rename(self.outside / "other")
        for version in range(2, 6):
            client.change("a.slop", f"fn main()->Unit = ()\n// {version}\n", version)
            time.sleep(.4)
        [found] = client.problems("a.slop", 5, bool)
        self.assertIn("couldn't check", found[3])
        self.assertIn("couldn't check", client.problems("sub/b.slop", 1, lambda rows: rows and rows[0]["severity"] == 3)[0][3])
        self.assertFalse([note for note in client.notes if note["method"] == "textDocument/publishDiagnostics" and note["params"].get("version", 0) > 1 and any("violate" in row["message"] for row in note["params"]["diagnostics"])])
        # It's proved again when that works again.
        (self.outside / "other").rename(away)
        self.assertEqual(client.problems("sub/b.slop", 1, lambda rows: rows and rows[0]["severity"] == 1), [mistake])
        self.assertEqual(client.problems("a.slop", 5), [])
        # A new compiler can prove something else.
        proved = client.said().count("proved sub/b.slop") + client.said().count("proved b.slop")
        other = self.outside / "other"
        other.write_text(away.read_text())
        other.chmod(0o755)
        other.rename(away)
        client.tell("workspace/didChangeWatchedFiles", {"changes": []})
        end = time.monotonic() + 60
        while client.said().count("proved sub/b.slop") + client.said().count("proved b.slop") == proved and time.monotonic() < end:
            client.ask("textDocument/hover", client.at("sub/b.slop", "same"))
            time.sleep(.05)
        self.assertEqual(client.problems("sub/b.slop", 1, bool), [mistake])

    def test_contracts_in_the_library(self):
        shutil.copytree(ROOT / "std", self.work / "std")
        files = {f"{folder}mine.slop": "pub fn same(x:usize)->usize\n  requires x<9\n  ensures out==x\n= x+1\n" for folder in ("", "std/")}
        self.write(files)
        client = self.client("--contracts", "--std-root", str(self.work / "std"))
        for name in files:
            client.open(name)
            client.problems(name)
            client.save(name)
            self.assertEqual(client.problems(name, 1, bool)[0][:3], (2, 2, 1))

    def test_contracts_without_the_option(self):
        client = self.client()
        client.open("lib/math.slop", MATH.replace("  requires x<100\n", "  ensures out==x\n"))
        client.save("lib/math.slop")
        client.change("lib/math.slop", MATH.replace("  requires x<100\n", "  ensures out==x+1\n"), 2)
        client.save("lib/math.slop")
        self.assertEqual(client.problems("lib/math.slop", 2), [])
        client.close()

    def test_a_compiler_that_comes_and_goes(self):
        away = self.outside / "bin/slopc"
        away.parent.mkdir()
        client = self.client("--std-root", str(ROOT / "std"), SLOPC=str(away))
        client.open("main.slop", MAIN.replace("double(n)", '"x"'))
        self.assertIn("Cannot find", client.problems("main.slop")[0][3])
        self.assertIsNone(client.ask("textDocument/hover", client.at("main.slop", "pick")))
        away.write_text(f'#!/bin/sh\nexec "{COMPILER}" "$@"\n')
        away.chmod(0o755)
        # It tries again by itself.
        self.assertEqual(client.problems("main.slop", 1, lambda rows: rows[0]["severity"] == 1), [(3, 12, 1, "type mismatch (expected usize, got Bytes)")])
        self.assertIn("fn pick", self.hover(client, "main.slop", "pick"))
        away.rename(self.outside / "bin/other")
        client.change("main.slop", MAIN, 2)
        time.sleep(.5)
        (self.outside / "bin/other").rename(away)
        self.assertEqual(client.problems("main.slop", 2, lambda rows: not rows), [])

    def test_a_compiler_that_dies(self):
        fake, dead = self.outside / "slopc", [self.outside / "dead1", self.outside / "dead2"]
        fake.write_text(f'#!/bin/sh\n[ "$1" = --tree ] && for one in "{dead[0]}" "{dead[1]}"; do [ -e "$one" ] && rm "$one" && kill -9 $$; done\nexec "{COMPILER}" "$@"\n')
        fake.chmod(0o755)
        client = self.client("--std-root", str(ROOT / "std"), SLOPC=str(fake))
        client.open("main.slop")
        self.assertEqual(client.problems("main.slop"), [])
        for version in range(2, 5):
            for one in dead:
                one.touch()
            client.change("main.slop", MAIN + f"// {version}\n", version)
            # That isn't a mistake in the file.
            self.assertEqual(client.problems("main.slop", version), [])

    def test_a_compiler_that_dies_anywhere(self):
        """Whichever call it is, a killed compiler is no mistake in a file, and it doesn't stop anything for good."""
        clients = []
        for number in range(4, 60, 6):
            folder = self.outside / str(number)
            self.write({"sub/lib/k.slop": "pub fn k()->usize = 1\n", "sub/a.slop": "use lib.k.{k}\npub fn a(x:usize)->usize\n  requires x<9\n  ensures out==x\n= x+1\npub fn b()->usize = k()\n"}, folder)
            fake, count = folder / "slopc", folder / "count"
            count.write_text("")
            fake.write_text(f'#!/bin/sh\necho x >> "{count}"\n[ "$(wc -l < "{count}")" -eq {number} ] && kill -9 $$\nexec "{COMPILER}" "$@"\n')
            fake.chmod(0o755)
            clients.append(self.client("--contracts", "--std-root", str(ROOT / "std"), folder=folder, SLOPC=str(fake)))
            clients[-1].open("sub/a.slop")
            clients[-1].save("sub/a.slop")
        for client in clients:
            [mistake] = client.problems("sub/a.slop", 1, lambda rows: rows and rows[0]["severity"] == 1)
            self.assertEqual(mistake[:2], (3, 2), mistake)

    def test_a_disk_that_is_full(self):
        full = self.outside / "full"
        code = f"""if 1:
            import os, sys; sys.path.insert(0, {str(ROOT / 'tools')!r}); import lsp_server
            def fails():
                if os.path.exists({str(full)!r}):
                    raise OSError(28, "No space left on device")
            def opened(path, mode="r"):
                fails()
                return open(path, mode)
            class View(lsp_server.View):
                def __init__(self, *all):
                    fails()
                    super().__init__(*all)
            lsp_server.open, lsp_server.View = opened, View
            sys.exit(lsp_server.main())"""
        client = self.client(command=[sys.executable, "-c", code])
        full.touch()
        client.open("main.slop", MAIN.replace("double(n)", '"x"'))
        self.assertIn("No space left", client.problems("main.slop")[0][3])
        full.unlink()
        self.assertEqual(client.problems("main.slop", 1, lambda rows: rows[0]["severity"] == 1)[0][:3], (3, 12, 1))
        client.change("main.slop", MAIN, 2)
        self.assertEqual(client.problems("main.slop", 2), [])
        # Without its new version, lib/math.slop would seem to be gone.
        full.touch()
        self.write({"lib/math.slop": MATH + "// More\n"})
        client.tell("workspace/didChangeWatchedFiles", {"changes": []})
        [found] = client.problems("main.slop", 2, bool)
        self.assertEqual(found, (0, 0, 3, "Slop couldn't check this file. Cannot copy lib/math.slop: No space left on device."))
        self.assertIn("cannot copy", client.ask("textDocument/rename", client.at("main.slop", "pick(Yes", newName="take"))["message"])
        full.unlink()
        self.assertEqual(client.problems("main.slop", 2, lambda rows: not rows), [])

    def test_another_compiler(self):
        chosen = self.outside / "bin/slopc"
        chosen.parent.mkdir()
        chosen.write_text(f'#!/bin/sh\nif [ "$1" = --tree ]; then echo "syntax 0 1 nothing" >&2; exit 1; fi\nexec "{COMPILER}" "$@"\n')
        chosen.chmod(0o755)
        client = self.client("--std-root", str(ROOT / "std"), SLOPC=str(chosen))
        client.open("main.slop")
        self.assertIsNone(client.ask("textDocument/documentSymbol", client.at("lib/math.slop", "p")))
        self.assertIsNone(client.ask("textDocument/hover", client.at("main.slop", "double(n)")))
        # A check can be running the old one.
        other = self.outside / "bin/other"
        other.write_text(f'#!/bin/sh\nexec "{COMPILER}" "$@"\n')
        other.chmod(0o755)
        other.rename(chosen)
        self.assertEqual(len(client.ask("textDocument/documentSymbol", client.at("lib/math.slop", "p"))), 2)
        self.assertIn("Twice", self.hover(client, "main.slop", "double(n)"))

    def test_a_project_that_comes_later(self):
        client = self.client("--root", str(self.outside / "later"), folder=self.outside / "later")
        client.open("main.slop", MAIN)
        self.assertIn("--root needs a folder", client.problems("main.slop")[0][3])
        self.write({"lib/math.slop": MATH}, self.outside / "later")
        client.change("main.slop", MAIN.replace("double(n)", '"x"'), 2)
        self.assertEqual(len(client.problems("main.slop", 2, bool)), 1)

    # Changes

    def test_changes_to_a_part(self):
        for units, width in ((("utf-16",), 2), (("utf-32", "utf-8"), 4)):
            with self.subTest(units):
                client = self.client(units=units)
                self.assertEqual(client.info["capabilities"]["positionEncoding"], "utf-16" if width == 2 else "utf-8")
                client.open("main.slop")
                start = 18 if width == 2 else 19
                # The first range is after another letter that isn't ASCII. The second one counts from the result of the first.
                client.tell("textDocument/didChange", {"textDocument": {"uri": client.uri("main.slop"), "version": 2}, "contentChanges": [
                    {"range": {"start": {"line": 8, "character": start}, "end": {"line": 8, "character": start + width}}, "text": ""},
                    {"range": {"start": {"line": 8, "character": start}, "end": {"line": 8, "character": start + 1}}, "text": 'x",'},
                    {"range": {"start": {"line": 99, "character": 0}, "end": {"line": 99, "character": 0}}, "text": "fn late()->usize = p\n"}]})
                self.assertEqual(client.problems("main.slop", 2), [(8, start + 3, 1, "expected an expression here, found ). Leave out the comma after the last item")])
                client.close()

    def test_an_edit_that_makes_no_sense(self):
        client = self.client()
        client.open("main.slop")
        client.tell("textDocument/didChange", {"textDocument": {"uri": client.uri("main.slop"), "version": 2}, "contentChanges": [{"range": {"start": {"line": -1}}, "text": "x"}]})
        # Nobody knows the text now, so the file on disk counts.
        self.assertEqual(client.ask("textDocument/hover", client.at("main.slop", "pick"))["range"]["start"], {"line": 2, "character": 3})
        client.tell("textDocument/didChange", {"textDocument": {"uri": client.uri("main.slop"), "version": 3}, "contentChanges": [{"text": MAIN}]})
        client.open("main.slop", MAIN.replace("pick", "take"), 4)
        self.assertEqual(client.problems("main.slop", 4), [])
        self.assertIn("take", client.ask("textDocument/hover", client.at("main.slop", "take"))["contents"]["value"])

    def test_quick_edits(self):
        client = self.client()
        client.open("main.slop")
        for version in range(2, 300):
            client.change("main.slop", MAIN + f"fn more()->usize = {'version' if version < 299 else version}\n", version)
        self.assertEqual(client.problems("main.slop", 299), [])
        shown = [note["params"]["version"] for note in client.notes if note["method"] == "textDocument/publishDiagnostics"]
        self.assertEqual(shown, sorted(shown))
        self.assertLess(len(shown), 100)
        client.close()

    # Questions

    def hover(self, client, *place):
        found = client.ask("textDocument/hover", client.at(*place))
        return found and found["contents"]["value"]

    def test_hover(self):
        client = self.client()
        client.open("main.slop", MAIN.replace("print_num", "// `````\n  print_num"))
        said = "```slop\n// Twice a number.\npub fn double(x:usize)->usize\n  requires x<100\n```\n\nHas no effects. `lib/math.slop:2`"
        self.assertEqual(self.hover(client, "main.slop", "double(n)"), said)
        # Right after a name counts too.
        self.assertEqual(self.hover(client, "main.slop", "double(n)", 6), said)
        self.assertEqual(self.hover(client, "main.slop", "main()"), "```slop\nfn main()->Unit\n```\n\nCan use io. `main.slop:7`")
        self.assertEqual(self.hover(client, "main.slop", "Yes(n)"), "```slop\ntype Reply = Yes(usize) | No\n```\n\n`main.slop:2`")
        self.assertEqual(self.hover(client, "main.slop", "n)"), "```slop\nn: usize\n```\n\nPayload of `pick`")
        self.assertEqual(self.hover(client, "main.slop", "v,"), "```slop\nv: usize\n```\n\nLocal of `main`")
        self.assertEqual(self.hover(client, "main.slop", "r {"), "```slop\nr: Reply\n```\n\nParameter of `pick`")
        # Something bigger can start where a name does.
        client.open("other.slop", "fn main()->Unit = {\n  let s=join_bytes(\"a\",\"b\")\n  let c=s[0]\n  print_num(s.len+usize(c))\n}\n")
        self.assertIn("s: Bytes", self.hover(client, "other.slop", "s[0]"))
        self.assertIn("c: u8", self.hover(client, "other.slop", "c=s"))
        for place in ("print_num", "=> 0", "  Yes"):
            self.assertIsNone(self.hover(client, "main.slop", place), place)
        # A comment can't end the block of code that it's in.
        client.change("main.slop", "// ```` ends\n" + MAIN.partition("\n")[2].partition("\n")[2], 2)
        self.assertTrue(self.hover(client, "main.slop", "pick").startswith("`````slop\n// ```` ends\nfn pick"))

    def test_hover_in_text_with_a_mistake(self):
        client = self.client()
        client.open("main.slop")
        client.change("main.slop", "// Here\n" + MAIN.replace("(r:Reply)", "(r:Reply,s:usize)"), 2)
        self.assertIn("fn pick(r:Reply,s:usize)", self.hover(client, "main.slop", "pick(Yes"))
        # The last version without the mistake still knows the names around it, and places are those of the new text.
        client.change("main.slop", "// Here and\n// there\n" + MAIN.replace("(r:Reply)", "(r:Reply,s:usize)").replace("double(n)", "double(("), 3)
        found = client.ask("textDocument/hover", client.at("main.slop", "pick(Yes"))
        self.assertIn("fn pick(r:Reply,s:usize)", found["contents"]["value"])
        self.assertEqual(found["range"], {"start": {"line": 9, "character": 8}, "end": {"line": 9, "character": 12}})
        self.assertIn("Twice", self.hover(client, "main.slop", "double(("))
        # Another name can stand where a known one was, and a new name can start like a known one.
        text = "// Small\nfn pick(a b:usize)->usize = a\n// Big\nfn pickup(a b:usize)->usize = b\nfn main()->Unit = {\n  let one=1\n  let two=2\n  print_num(pick(one,two))\n}\n"
        client.change("main.slop", text, 4)
        self.assertIn("Small", self.hover(client, "main.slop", "pick(one"))
        for version, broken, place in ((5, "pickup(one,two)", 2), (6, "pick(two,two)", 5), (7, "pick(one,two", 5)):
            client.change("main.slop", text.replace("pick(one,two))", broken), version)
            at = client.at("main.slop", broken, place)
            found = client.ask("textDocument/hover", at)
            if version == 7:
                self.assertEqual(found["contents"]["value"].split("\n")[1], "one: usize")
            else:
                self.assertEqual((found, client.ask("textDocument/definition", at), client.ask("textDocument/references", at)), (None, None, None))
        client.change("main.slop", MAIN.replace("(r:Reply)", "(r:Reply,s:usize)"), 8)
        client.ask("textDocument/hover", client.at("main.slop", "pick(Yes"))
        client.change("main.slop", "// Here and\n// there\n" + MAIN.replace("(r:Reply)", "(r:Reply,s:usize)").replace("double(n)", "double(("), 9)
        self.assertEqual([one["name"] for one in client.ask("textDocument/documentSymbol", client.at("main.slop", "u"))], ["Reply", "pick", "main"])
        self.assertEqual(client.ask("textDocument/definition", client.at("main.slop", "pick(Yes"))["range"]["start"], {"line": 4, "character": 3})
        # But an edit has to fit the text that's there.
        self.assertIn("expected", client.ask("textDocument/rename", client.at("main.slop", "pick(Yes", newName="take"))["message"])
        self.assertIsNone(client.ask("textDocument/formatting", client.at("main.slop", "u")))

    def test_the_last_version_without_a_mistake(self):
        client = self.client()
        client.open("main.slop")
        client.change("main.slop", MAIN + "// New\nfn fresh()->usize = 1\n", 2)
        self.assertEqual(client.problems("main.slop", 2), [])
        # Nobody has asked anything about version 2, but the check has seen it.
        client.change("main.slop", MAIN + "// New\nfn fresh()->usize = 1\nfn half(\n", 3)
        self.assertIn("New", self.hover(client, "main.slop", "fresh"))
        self.assertEqual([one["name"] for one in client.ask("textDocument/documentSymbol", client.at("main.slop", "u"))], ["Reply", "pick", "main", "fresh"])
        # Neither has it seen a version that was only there for a moment. A longer text or another compiler doesn't matter either.
        client.change("main.slop", MAIN + "fn later()->usize = 1\n", 4)
        client.change("main.slop", MAIN + "fn later()->usize = 1\nfn half(\n", 5)
        self.assertEqual([one["name"] for one in client.ask("textDocument/documentSymbol", client.at("main.slop", "u"))], ["Reply", "pick", "main", "later"])
        client.change("main.slop", MAIN + "fn later()->usize = 1\nfn half(\n// " + "x" * names.LARGEST, 6)
        self.assertEqual(client.problems("main.slop", 6)[0][2], 3)
        client.change("main.slop", MAIN + "fn later()->usize = 1\nfn half(\n", 7)
        self.assertEqual([one["name"] for one in client.ask("textDocument/documentSymbol", client.at("main.slop", "u"))], ["Reply", "pick", "main", "later"])
        # The one on the disk can still get better.
        client.open("lib/math.slop", MATH + "fn half(\n")
        self.assertIsNone(self.hover(client, "lib/math.slop", "half"))
        self.write({"lib/math.slop": MATH + "fn half()->usize = 2\n"})
        self.assertIn("fn half()->usize", self.hover(client, "lib/math.slop", "half"))

    def test_a_file_that_was_opened_with_a_mistake(self):
        client = self.client()
        client.open("main.slop", MAIN + "fn (")
        self.assertIn("Twice", self.hover(client, "main.slop", "double(n)"))
        self.write({"new.slop": "fn ("})
        client.open("new.slop")
        self.assertIsNone(self.hover(client, "new.slop", "fn"))
        self.assertIsNone(client.ask("textDocument/documentSymbol", client.at("new.slop", "fn")))
        self.assertEqual(len(client.problems("new.slop")), 1)

    def test_definition_and_references(self):
        client = self.client()
        client.open("main.slop")
        client.open("lib/math.slop", "\n" + MATH)
        there = {"uri": client.uri("lib/math.slop"), "range": {"start": {"line": 2, "character": 7}, "end": {"line": 2, "character": 13}}}
        uses = [{"uri": client.uri("main.slop"), "range": {"start": {"line": line, "character": column}, "end": {"line": line, "character": column + 6}}} for line, column in ((0, 14), (3, 12))]
        for name, text in (("main.slop", "double(n)"), ("main.slop", "double,"), ("lib/math.slop", "double")):
            self.assertEqual(client.ask("textDocument/definition", client.at(name, text)), there)
            self.assertEqual(client.ask("textDocument/references", client.at(name, text, context={"includeDeclaration": True})), [there, *uses])
            self.assertEqual(client.ask("textDocument/references", client.at(name, text, context={"includeDeclaration": False})), uses)
        self.assertEqual(client.ask("textDocument/definition", client.at("main.slop", "lib.math"))["uri"], there["uri"])
        self.assertIsNone(client.ask("textDocument/definition", client.at("main.slop", "print_num")))
        self.assertIsNone(client.ask("textDocument/references", client.at("main.slop", "print_num")))
        # Into the library, and from there.
        client.change("main.slop", "use std.text.{Text,byte_len}\nfn size(text:Text)->usize = byte_len(text)\nfn main()->Unit = ()\n", 2)
        found = client.ask("textDocument/definition", client.at("main.slop", "byte_len("))
        self.assertTrue(found["uri"].endswith("/std/text.slop"), found)
        client.open(found["uri"], Path(found["uri"][7:]).read_text())
        self.assertIn("pub fn byte_len", client.ask("textDocument/hover", {"textDocument": {"uri": found["uri"]}, "position": found["range"]["start"]})["contents"]["value"])

    def test_symbols(self):
        client = self.client()
        client.open("main.slop")
        found = client.ask("textDocument/documentSymbol", client.at("main.slop", "u"))
        self.assertEqual([(one["name"], one["kind"], one.get("detail"), [kid["name"] for kid in one.get("children", ())]) for one in found],
                         [("Reply", 10, None, ["Yes", "No"]), ("pick", 12, "(r:Reply)->usize", []), ("main", 12, "()->Unit", [])])
        self.assertEqual([[one["name"], one["kind"], [(kid["name"], kid["kind"]) for kid in one.get("children", ())]] for one in client.ask("textDocument/documentSymbol", client.at("lib/math.slop", "p"))],
                         [["double", 12, []], ["Point", 23, [("across", 8), ("name", 8)]]])
        client.open("short.slop", "fn f(x:usize)->usize = x\nfn n(x:usize)->usize = f(x)\npub fn u(x:usize)->usize = n(x)\n")
        self.assertEqual([one["detail"] for one in client.ask("textDocument/documentSymbol", client.at("short.slop", "f"))], ["(x:usize)->usize"] * 3)
        # A new line can start or end like the one next to it.
        text = "fn mk(n:usize)->usize = n\nfn go()->usize = mk(1)\nfn main()->Unit = print_num(mk(2)+go())\n"
        client.open("near.slop", text)
        client.ask("textDocument/documentSymbol", client.at("near.slop", "mk"))
        client.change("near.slop", "fn more()->usize = 3\n" + text + "fn half(\n", 2)
        self.assertEqual([one["name"] for one in client.ask("textDocument/documentSymbol", client.at("near.slop", "mk"))], ["mk", "go", "main"])
        self.assertEqual(len(client.ask("textDocument/references", client.at("near.slop", "mk(1)", context={"includeDeclaration": True}))), 3)
        # A declaration stays while somebody edits a side of it.
        client.change("near.slop", text.replace("mk(1)", "mk("), 3)
        self.assertEqual([(one["name"], one["range"]["end"]["line"]) for one in client.ask("textDocument/documentSymbol", client.at("near.slop", "mk"))], [("mk", 0), ("go", 1), ("main", 2)])
        client.open("point.slop", "pub type Point = { across:usize, name:Bytes }\nfn main()->Unit = ()\n")
        client.ask("textDocument/documentSymbol", client.at("point.slop", "Point"))
        client.change("point.slop", "pub type Point = { across:usize, name:Bytes\nfn main()->Unit = ()\n", 2)
        self.assertEqual([(one["name"], len(one.get("children", ()))) for one in client.ask("textDocument/documentSymbol", client.at("point.slop", "Point"))], [("Point", 2), ("main", 0)])
        # The project has neither a file that's too big nor one below another file.
        client.open("big.slop", "fn main()->Unit = ()\n// " + "x" * names.LARGEST + "\n")
        client.open("main.slop/below.slop", "fn go()->usize = 1\n")
        self.assertIsNone(client.ask("textDocument/documentSymbol", client.at("big.slop", "main")))
        self.assertEqual([one["name"] for one in client.ask("textDocument/documentSymbol", client.at("main.slop/below.slop", "go"))], ["go"])
        plain = self.client(plain=True)
        found = plain.ask("textDocument/documentSymbol", plain.at("lib/math.slop", "p"))
        self.assertEqual([(one["name"], one.get("containerName")) for one in found], [("double", None), ("Point", None), ("across", "Point"), ("name", "Point")])
        self.assertEqual(found[2]["location"]["uri"], plain.uri("lib/math.slop"))

    def test_formatting(self):
        client = self.client()
        for text in (MAIN.replace("  let v=pick", "let    v  = pick").replace("No => 0", "No   =>0"), MAIN.replace("\n", "\r\n"), MAIN.rstrip("\n"), MAIN, ""):
            client.open("main.slop", text)
            edits = client.ask("textDocument/formatting", client.at("main.slop", "", options={"tabSize": 2, "insertSpaces": True}))
            want = fmt.layout(text.encode(), "main.slop").decode()
            self.assertEqual(applied(text, edits), want)
            self.assertEqual(bool(edits), text != want)
        # Lines that stay the same aren't in it.
        client.open("main.slop", MAIN.replace("No => 0", "No=>0"))
        self.assertEqual([edit["range"]["start"]["line"] for edit in client.ask("textDocument/formatting", client.at("main.slop", "u"))], [4])
        client.open("untitled:Untitled-1", "fn   main()->Unit = ()")
        self.assertEqual(client.ask("textDocument/formatting", {"textDocument": {"uri": "untitled:Untitled-1"}})[0]["newText"], "fn main()->Unit = ()\n")

    def test_rename(self):
        client, before = self.client(), self.snapshot()
        moved = "// A new line\n" + MAIN
        client.open("main.slop", moved, 7)
        self.assertEqual(client.ask("textDocument/prepareRename", client.at("main.slop", "double(n)")),
                         {"range": {"start": {"line": 4, "character": 12}, "end": {"line": 4, "character": 18}}, "placeholder": "double"})
        found = {one["textDocument"]["uri"]: one for one in client.ask("textDocument/rename", client.at("main.slop", "double(n)", newName="twice"))["documentChanges"]}
        self.assertEqual({uri: one["textDocument"]["version"] for uri, one in found.items()}, {client.uri("main.slop"): 7, client.uri("lib/math.slop"): None})
        self.assertEqual(applied(moved, found[client.uri("main.slop")]["edits"]), moved.replace("double", "twice"))
        self.assertEqual(applied(MATH, found[client.uri("lib/math.slop")]["edits"]), MATH.replace("double", "twice"))
        self.assertEqual(self.snapshot(), before)
        plain = self.client(plain=True)
        self.assertEqual(plain.info["capabilities"]["renameProvider"], True)
        found = plain.ask("textDocument/rename", plain.at("main.slop", "v,", newName="w"))["changes"]
        self.assertEqual(applied(MAIN, found[plain.uri("main.slop")]), MAIN.replace("let v", "let w").replace("(v,", "(w,"))

    def test_a_rename_that_cannot_be(self):
        client = self.client()
        client.open("main.slop")
        for place, new, why in (("double(n)", "pick", "already means"), ("double(n)", "1x", "not a Slop name"), ("double(n)", "--help", "not a Slop name"), ("print_num", "x", "built in"),
                                ("main()", "start", "a program starts at main"), ("  Yes", "x", "no name here"), ("double(n)", "a\0b", "can't be a name"), ("double(n)", "\ud800", "can't be a name")):
            error = client.ask("textDocument/rename", client.at("main.slop", place, newName=new))
            self.assertIn(why, error["message"])
            self.assertNotIn(str(self.outside), error["message"])
        client.change("main.slop", MAIN + "fn (", 2)
        self.assertEqual(client.ask("textDocument/prepareRename", client.at("main.slop", "double(n)"))["message"], "main.slop:12:4: expected a name here, found (")
        client.change("main.slop", MAIN, 3)
        self.assertIn("cannot rename main: a program starts at main", client.ask("textDocument/prepareRename", client.at("main.slop", "main()"))["message"])
        self.assertIsNone(client.ask("textDocument/prepareRename", client.at("main.slop", "  Yes")))
        # A file that can't be read might hold the old name.
        self.write({"broken.slop": "fn (double"})
        self.assertEqual(len(client.ask("textDocument/rename", client.at("main.slop", "double(n)", newName="twice"))["documentChanges"]), 2)
        [note] = [note for note in client.notes if note["method"] == "window/showMessage"]
        self.assertIn("can't read broken.slop", note["params"]["message"])

    def test_a_rename_in_text_that_changed(self):
        client = self.client()
        client.open("main.slop")
        client.open("lib/math.slop", "// " + "x" * (4 << 20) + "\n" + MATH)
        for place in (client.at("main.slop", "double(n)", newName="twice"), client.at("lib/math.slop", "double", newName="twice")):
            self.assertIn("leaves out files over 4 MiB", client.ask("textDocument/rename", place)["message"])
        # A file can also be opened while the edits are being made.
        server = lsp_server.Server(None, None, str(self.outside), SimpleNamespace(root=None, contracts=False))
        first, second = (lsp_server.Document(f"file:///{name}.slop", f"/{name}.slop", 1, b"", 1) for name in "ab")
        server.replace(first)
        server.same({first.uri: first}, {first.path, second.path})
        server.replace(second)
        for documents, paths in (({first.uri: first}, {first.path, second.path}), ({second.uri: first}, ())):
            with self.assertRaises(lsp_server.Refused):
                server.same(documents, paths)

    def test_completion(self):
        client = self.client()
        text = "// é😀\n" + MAIN.replace("double(n)", "_")
        client.open("main.slop", text)
        for more in (0, 1):
            found = client.ask("textDocument/completion", client.at("main.slop", "_,", more))
            self.assertEqual([one["label"] for one in found], ["n", "double(_)", "pick(_)"])
            self.assertEqual(applied(text, [found[1]["textEdit"]]), text.replace("=> _", "=> double(_)"))
            self.assertEqual((found[0]["detail"], found[1]["detail"], found[1]["filterText"]), ("payload of type usize", "double(x:usize)->usize", "_"))
        for place in ("// é😀", "fn pick(", '"é😀"'):
            self.assertEqual(client.ask("textDocument/completion", client.at("main.slop", place, 3)), [], place)
        # An editor asks by itself while somebody types, so a mistake elsewhere isn't worth a message.
        client.change("main.slop", text + "fn (", 2)
        self.assertEqual(client.ask("textDocument/completion", client.at("main.slop", "_,", 1)), [])

    def test_prefix_completion(self):
        self.write({"lib/extra.slop": "pub fn triple(n:usize)->usize = n*3\nfn secret()->usize = 9\n"})
        client = self.client("--std-root", str(ROOT / "std"))
        text = "// é😀\n" + MAIN.replace("print_num(p.across)", "let local_val = 1\n  print_num(p.across + lo)")
        client.open("main.slop", text)
        # Local binding in scope (after UTF-16 surrogate pair on an earlier line, plus same-line emoji check).
        found = client.ask("textDocument/completion", client.at("main.slop", "+ lo)", 4))
        labels = [one["label"] for one in found]
        self.assertIn("local_val", labels)
        loc = next(one for one in found if one["label"] == "local_val")
        self.assertEqual(applied(text, [loc["textEdit"]]), text.replace("+ lo)", "+ local_val)"))
        # Imported and same-file symbols + built-ins.
        built = client.ask("textDocument/completion", client.at("main.slop", "print_num", 6))
        self.assertIn("print_num", [one["label"] for one in built])
        self.assertIn("print_line", [one["label"] for one in built])
        # Unimported project module symbol includes automatic `use` insertion.
        auto_text = MAIN.replace("print_num(p.across)", 'let s = "é😀"\n  print_num(tri)')
        client.change("main.slop", auto_text, 2)
        found = client.ask("textDocument/completion", client.at("main.slop", "tri)", 3))
        tri = next(one for one in found if one["label"] == "triple")
        self.assertNotIn("secret", [one["label"] for one in found])
        self.assertTrue(tri.get("additionalTextEdits"))
        after = applied(auto_text, [tri["textEdit"], *tri["additionalTextEdits"]])
        self.assertIn("use lib.extra.{triple}\n", after)
        self.assertIn("print_num(triple)", after)
        # Unimported stdlib symbol merges or inserts `use std.*`.
        std_text = MAIN.replace("print_num(p.across)", "print_num(byte_l)")
        client.change("main.slop", std_text, 3)
        found = client.ask("textDocument/completion", client.at("main.slop", "byte_l)", 6))
        bl = next(one for one in found if one["label"] == "byte_len")
        after_std = applied(std_text, [bl["textEdit"], *bl["additionalTextEdits"]])
        self.assertIn("use std.text.{byte_len}\n", after_std)
        # Unsaved buffer overlay in another module is immediately visible for auto-import merge.
        client.open("lib/math.slop", MATH + "pub fn quadruple(x:usize)->usize = x*4\n")
        quad_text = MAIN.replace("print_num(p.across)", "print_num(quad)")
        client.change("main.slop", quad_text, 4)
        found = client.ask("textDocument/completion", client.at("main.slop", "quad)", 4))
        quad = next(one for one in found if one["label"] == "quadruple")
        after_merge = applied(quad_text, [quad["textEdit"], *quad["additionalTextEdits"]])
        self.assertIn("use lib.math.{double,Point,quadruple}", after_merge)
        self.assertIn("print_num(quadruple)", after_merge)
        self.assertEqual(client.close(), 0)

    def test_dot_completion(self):
        self.write({"lib/secret.slop": "pub type Hidden = opaque { pin:usize }\npub fn make_hidden()->Hidden = Hidden(1)\npub fn peek(h:Hidden)->usize = h.pin\n",
                    "lib/box.slop": "use lib.math.{Point}\npub type Box = { pt:Point }\npub type Pair[A,B] = { first:A, second:B }\n"})
        client = self.client()
        # Record fields (including unsaved incomplete `p.` and prefix `p.na`, with UTF-16 emoji on the same line).
        text = MAIN.replace("print_num(p.across)", 'let tag = "é😀"\n  print_num(p.)')
        client.open("main.slop", text)
        found = client.ask("textDocument/completion", client.at("main.slop", "p.)", 2))
        self.assertEqual([(one["label"], one["detail"]) for one in found], [("across", "across: usize"), ("name", "name: Bytes")])
        self.assertEqual(applied(text, [found[0]["textEdit"]]), text.replace("p.)", "p.across)"))
        utf16_text = MAIN.replace("print_num(p.across)", 'print_num(join_bytes("é😀", p.na).len)')
        client.change("main.slop", utf16_text, 2)
        found = client.ask("textDocument/completion", client.at("main.slop", "p.na)", 4))
        self.assertEqual([one["label"] for one in found], ["name"])
        self.assertEqual(applied(utf16_text, [found[0]["textEdit"]]), utf16_text.replace("p.na)", "p.name)"))
        # Mutable Vec, immutable Vec, ByteVec, Bytes, ByteView, writable slice, read-only slice, chained & generic records, opaque records, and numeric bounds.
        base_vecs = """\
use lib.secret.{Hidden,make_hidden}
use lib.math.{Point}
use lib.box.{Box,Pair}
fn work(mut s:[usize], in ro:[usize])->Unit = {
  let mut mv = Vec[usize]()
  let iv = Vec[usize]()
  let mut bv = byte_vec()
  let bview = vec_view(bv)
  let bs = join_bytes("a","b")
  let h = make_hidden()
  let bx = Box(Point(1,"x"))
  let pr = Pair[usize,Bytes](1,"x")
  let _ = TARGET
  ()
}
fn main()->Unit = ()
"""
        client.open("vecs.slop", base_vecs.replace("TARGET", "mv.len"))
        cases = (
            ("mv.", ["len", "view", "push", "pop", "set", "clear", "swap_remove"]),
            ("iv.", ["len", "view"]),
            ("bv.", ["len", "view", "push", "pop", "set", "clear"]),
            ("bview.", ["len"]),
            ("bs.", ["len"]),
            ("s.", ["len", "set"]),
            ("ro.", ["len"]),
            ("h.", []),
            ("bx.pt.", ["across", "name"]),
            ("pr.", ["first", "second"]),
            ("usize.", ["min", "max"]),
        )
        for version, (expr, expected) in enumerate(cases, 2):
            client.change("vecs.slop", base_vecs.replace("TARGET", expr), version)
            got = [one["label"] for one in client.ask("textDocument/completion", client.at("vecs.slop", "let _ = " + expr, 8 + len(expr)))]
            self.assertEqual(got, expected, expr)
            if expr == "pr.":
                details = [one["detail"] for one in client.ask("textDocument/completion", client.at("vecs.slop", "let _ = " + expr, 8 + len(expr)))]
                self.assertEqual(details, ["first: usize", "second: Bytes"])
        # Dot completion also works right after `.` before an existing member name (e.g. `mv.|len`).
        client.change("vecs.slop", base_vecs.replace("TARGET", "mv.len"), len(cases) + 2)
        self.assertEqual([one["label"] for one in client.ask("textDocument/completion", client.at("vecs.slop", "mv.len", 3))], ["len", "view", "push", "pop", "set", "clear", "swap_remove"])
        # Inside its own module, an opaque record's fields ARE visible.
        client.open("lib/secret.slop", "pub type Hidden = opaque { pin:usize }\npub fn make_hidden()->Hidden = Hidden(1)\npub fn peek(h:Hidden)->usize = h.\n")
        self.assertEqual([one["label"] for one in client.ask("textDocument/completion", client.at("lib/secret.slop", "h.", 2))], ["pin"])
        self.assertEqual(client.close(), 0)

    def test_use_import_completion(self):
        self.write({"lib/util.slop": "pub fn helper()->usize = 1\nfn hidden()->usize = 2\n"})
        client = self.client("--std-root", str(ROOT / "std"))
        # Module path completion: top-level, project folder, and stdlib (excluding core).
        client.open("main.slop", "use \nfn main()->Unit = ()\n")
        top = [one["label"] for one in client.ask("textDocument/completion", client.at("main.slop", "use ", 4))]
        self.assertIn("std", top)
        self.assertIn("lib", top)
        self.assertNotIn("main", top)
        client.change("main.slop", "use lib.\nfn main()->Unit = ()\n", 2)
        sub = [one["label"] for one in client.ask("textDocument/completion", client.at("main.slop", "use lib.", 8))]
        self.assertEqual(sub, ["math", "util"])
        client.change("main.slop", "use std.\nfn main()->Unit = ()\n", 3)
        std_mods = [one["label"] for one in client.ask("textDocument/completion", client.at("main.slop", "use std.", 8))]
        self.assertIn("option", std_mods)
        self.assertIn("text", std_mods)
        self.assertNotIn("core", std_mods)
        # Exported symbol completion inside `{...}`, omitting private and already-imported names, respecting unsaved overlays.
        client.open("lib/util.slop", "pub fn helper()->usize = 1\npub fn live_added()->usize = 3\nfn hidden()->usize = 2\n")
        client.change("main.slop", "use lib.util.{}\nfn main()->Unit = ()\n", 4)
        syms = [one["label"] for one in client.ask("textDocument/completion", client.at("main.slop", "{", 1))]
        self.assertEqual(syms, ["helper", "live_added"])
        client.change("main.slop", "use lib.util.{helper, li}\nfn main()->Unit = ()\n", 5)
        found = client.ask("textDocument/completion", client.at("main.slop", "li}", 2))
        self.assertEqual([one["label"] for one in found], ["live_added"])
        self.assertEqual(applied(client.sources["main.slop"], [found[0]["textEdit"]]), "use lib.util.{helper, live_added}\nfn main()->Unit = ()\n")
        self.assertEqual(client.close(), 0)

    def test_code_actions(self):
        client = self.client("--std-root", str(ROOT / "std"))
        # 1. Missing match arms (both unit and payload variants, with UTF-16 emoji before the match).
        missing_match = """\
type Status = Ready(usize) | Busy | Done
fn show(s:Status)->usize = {
  let tag = "é😀"
  match s {
    Ready(n) => n
  }
}
fn main()->Unit = print_num(show(Busy))
"""
        client.open("match.slop", missing_match)
        diags = client.problems("match.slop", 1, bool)
        self.assertEqual(len(diags), 1)
        pos = client.at("match.slop", "match s")["position"]
        actions = client.ask("textDocument/codeAction", {"textDocument": {"uri": client.uri("match.slop")}, "range": {"start": pos, "end": pos}, "context": {"diagnostics": []}})
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["kind"], "quickfix")
        self.assertIn("Busy", actions[0]["title"])
        self.assertIn("Done", actions[0]["title"])
        edits = actions[0]["edit"]["documentChanges"][0]["edits"]
        fixed_match = applied(missing_match, edits)
        self.assertIn("Busy => _", fixed_match)
        self.assertIn("Done => _", fixed_match)
        # Missing payload variant gets `Ready(_) => _`.
        missing_payload = missing_match.replace("Ready(n) => n", "Busy => 1,\n    Done => 2")
        client.change("match.slop", missing_payload, 2)
        client.problems("match.slop", 2, bool)
        actions = client.ask("textDocument/codeAction", {"textDocument": {"uri": client.uri("match.slop")}, "range": {"start": pos, "end": pos}, "context": {"diagnostics": []}})
        fixed_payload = applied(missing_payload, actions[0]["edit"]["documentChanges"][0]["edits"])
        self.assertIn("Ready(_) => _", fixed_payload)

        # 2. Missing effect annotation quick fix.
        missing_eff = """\
fn talk()->Unit !{} = {
  print_num(1)
}
fn main()->Unit = talk()
"""
        client.open("eff.slop", missing_eff)
        client.problems("eff.slop", 1, bool)
        eff_pos = client.at("eff.slop", "print_num")["position"]
        actions = client.ask("textDocument/codeAction", {"textDocument": {"uri": client.uri("eff.slop")}, "range": {"start": eff_pos, "end": eff_pos}, "context": {"diagnostics": []}})
        eff_fix = next(a for a in actions if "io" in a["title"])
        fixed_eff = applied(missing_eff, eff_fix["edit"]["documentChanges"][0]["edits"])
        self.assertIn("fn talk()->Unit !{io} =", fixed_eff)
        client.change("eff.slop", fixed_eff, 2)
        self.assertEqual(client.problems("eff.slop", 2, lambda rows: not rows), [])

        # 3. Missing import quick fix (both inserting a new `use` line and merging into an existing one).
        missing_imp = "fn main()->Unit = print_num(double(2))\n"
        client.open("imp.slop", missing_imp)
        client.problems("imp.slop", 1, bool)
        imp_pos = client.at("imp.slop", "double(2)")["position"]
        actions = client.ask("textDocument/codeAction", {"textDocument": {"uri": client.uri("imp.slop")}, "range": {"start": imp_pos, "end": imp_pos}, "context": {"diagnostics": []}})
        imp_fix = next(a for a in actions if a["title"] == "Import 'double' from 'lib.math'")
        fixed_imp = applied(missing_imp, imp_fix["edit"]["documentChanges"][0]["edits"])
        self.assertEqual(fixed_imp, "use lib.math.{double}\n" + missing_imp)
        client.change("imp.slop", fixed_imp, 2)
        self.assertEqual(client.problems("imp.slop", 2, lambda rows: not rows), [])
        # Merge into existing `use lib.math.{double}` when `Point` is used without importing it.
        merge_imp = "use lib.math.{double}\nfn main()->Unit = {\n  let p = Point(double(1), \"ok\")\n  print_num(p.across)\n}\n"
        client.change("imp.slop", merge_imp, 3)
        client.problems("imp.slop", 3, bool)
        pt_pos = client.at("imp.slop", "Point(")["position"]
        actions = client.ask("textDocument/codeAction", {"textDocument": {"uri": client.uri("imp.slop")}, "range": {"start": pt_pos, "end": pt_pos}, "context": {"diagnostics": []}})
        pt_fix = next(a for a in actions if a["title"] == "Import 'Point' from 'lib.math'")
        fixed_merge = applied(merge_imp, pt_fix["edit"]["documentChanges"][0]["edits"])
        self.assertIn("use lib.math.{double,Point}\n", fixed_merge)
        client.change("imp.slop", fixed_merge, 4)
        self.assertEqual(client.problems("imp.slop", 4, lambda rows: not rows), [])

        # `only` filter and invalid range handling.
        self.assertEqual(client.ask("textDocument/codeAction", {"textDocument": {"uri": client.uri("imp.slop")}, "range": {"start": pt_pos, "end": pt_pos}, "context": {"diagnostics": [], "only": ["refactor"]}}), [])
        self.assertEqual(client.ask("textDocument/codeAction", {"textDocument": {"uri": client.uri("imp.slop")}, "range": {"start": {"line": -1, "character": 0}, "end": {"line": 0, "character": 0}}})["code"], -32602)
        self.assertEqual(client.close(), 0)

        # Plain client (no `documentChanges` capability) uses `changes`.
        plain = self.client(plain=True)
        plain.open("imp.slop", missing_imp)
        plain.problems("imp.slop", 1, bool)
        p_pos = plain.at("imp.slop", "double(2)")["position"]
        p_actions = plain.ask("textDocument/codeAction", {"textDocument": {"uri": plain.uri("imp.slop")}, "range": {"start": p_pos, "end": p_pos}, "context": {"diagnostics": []}})
        self.assertIn("changes", p_actions[0]["edit"])
        self.assertEqual(plain.close(), 0)

    def test_inlay_hints(self):
        client = self.client("--contracts")
        text = """\
use lib.math.{double,Point}
fn typed_pure(x:usize)->usize !{} = {
  let explicit:usize = x
  let inferred = double(explicit)
  inferred
}
fn loud(n:usize)->Unit = {
  let tag = "é😀"
  let p = Point(n, tag)
  let joined = join_bytes(p.name, "!")
  print_num(joined.len)
}
pub fn checked(x:usize)->usize
  requires x<50
  ensures out==x+x
= x+x
fn main()->Unit = loud(typed_pure(checked(2)))
"""
        client.open("hints.slop", text)
        full_range = {"start": {"line": 0, "character": 0}, "end": {"line": 25, "character": 0}}
        hints = client.ask("textDocument/inlayHint", {"textDocument": {"uri": client.uri("hints.slop")}, "range": full_range})
        by_line = {}
        for hint in hints:
            by_line.setdefault(hint["position"]["line"], []).append((hint["position"]["character"], hint["label"]))
        # Explicitly typed `explicit:usize` gets no type hint; `inferred` gets `: usize`; `typed_pure` already has `!{}` so no effect hint.
        self.assertNotIn(2, by_line)
        self.assertEqual(by_line[3], [(14, ": usize")])
        self.assertNotIn(1, by_line)
        # `loud` has no explicit effects -> `!{io,alloc}` or `!{alloc,io}`; `tag` `: Bytes`, `p` `: Point`, `joined` `: Bytes`.
        self.assertTrue(any(label.startswith("!{") and "io" in label for _, label in by_line[6]), by_line)
        self.assertEqual(by_line[7], [(9, ": Bytes")])
        self.assertEqual(by_line[8], [(7, ": Point")])
        self.assertEqual(by_line[9], [(12, ": Bytes")])
        # Range filtering strictly limits hints to the requested slice.
        sub_range = {"start": {"line": 7, "character": 0}, "end": {"line": 8, "character": 20}}
        sub_hints = client.ask("textDocument/inlayHint", {"textDocument": {"uri": client.uri("hints.slop")}, "range": sub_range})
        self.assertEqual([(h["position"]["line"], h["label"]) for h in sub_hints], [(7, ": Bytes"), (8, ": Point")])
        # Proof summary hint appears after saving with `--contracts`.
        client.problems("hints.slop")
        self.write({"hints.slop": text})
        client.save("hints.slop")
        # Wait until proof runs (poll diagnostics/hover cleanly by checking inlay hints for [proved]).
        end = time.monotonic() + 30
        proved_labels = []
        while time.monotonic() < end:
            h = client.ask("textDocument/inlayHint", {"textDocument": {"uri": client.uri("hints.slop")}, "range": {"start": {"line": 12, "character": 0}, "end": {"line": 13, "character": 0}}})
            proved_labels = [one["label"] for one in h]
            if "[proved]" in proved_labels:
                break
            time.sleep(.1)
        self.assertIn("[proved]", proved_labels)
        # Invalid range returns -32602.
        self.assertEqual(client.ask("textDocument/inlayHint", {"textDocument": {"uri": client.uri("hints.slop")}, "range": {"start": {"line": -1, "character": 0}, "end": {"line": 0, "character": 0}}})["code"], -32602)
        self.assertEqual(client.close(), 0)

    # Which files

    def test_folders(self):
        other = self.outside / "other folder"
        self.write({"main.slop": MAIN.replace("double(n)", "n"), "lib/math.slop": MATH.replace("double", "half").replace("Point", "Dot") + "pub fn double()->Unit = ()\npub type Point = { off:usize }\n"}, other)
        client = self.client(more={"workspaceFolders": [{"uri": "file://" + str(self.work), "name": "a"}, {"uri": "file://" + quote(str(other)), "name": "b"}]})
        client.open("main.slop")
        client.open("../other folder/main.slop")
        self.assertEqual(client.problems("main.slop"), [])
        self.assertEqual(len(client.problems("../other folder/main.slop")), 1)
        self.assertEqual(client.ask("textDocument/definition", client.at("../other folder/main.slop", "double"))["uri"], "file://" + quote(str(other / "lib/math.slop")))
        self.assertEqual(len(client.ask("textDocument/references", client.at("main.slop", "double(n)"))), 3)
        client.tell("workspace/didChangeWorkspaceFolders", {"event": {"added": [], "removed": [{"uri": "file://" + quote(str(other)), "name": "b"}]}})
        client.change("../other folder/main.slop", "fn main()->Unit = 1\n", 2)
        # It isn't part of an open folder any more, so only its syntax counts.
        self.assertEqual(client.problems("../other folder/main.slop", 2), [])
        client.close()

    def test_hidden_folders(self):
        """What the other tools leave out isn't a part of the project here either, but it can be a project of its own."""
        three = "use lib.math.{triple}\nfn main()->Unit = print_num(triple(1))\n"
        self.write({".work/tree/main.slop": three, ".work/tree/lib/math.slop": "pub fn triple(n:usize)->usize = n*3\n", ".work/tree/.git": "gitdir: elsewhere\n",
                    ".work/two/main.slop": three + "fn two()->usize = \"\"\n", ".kept/more.slop": "pub fn more()->usize = \"\"\n"})
        (self.work / "kept").symlink_to(".kept")
        client = self.client()
        for name in ("main.slop", ".work/tree/main.slop", ".work/two/main.slop"):
            client.open(name)
            self.assertEqual(client.problems(name), [], name)
        self.assertEqual(client.ask("textDocument/definition", client.at(".work/tree/main.slop", "triple"))["uri"], client.uri(".work/tree/lib/math.slop"))
        self.assertIsNone(client.ask("textDocument/definition", client.at(".work/two/main.slop", "triple")))
        # A link that isn't hidden leads here.
        client.open("kept/more.slop")
        self.assertEqual(len(client.problems("kept/more.slop")), 1)
        client.change("main.slop", "use kept.more.{more}\n" + MAIN.replace("double(n)", "more()"), 2)
        client.change("kept/more.slop", "pub fn more()->Unit = ()\n", 2)
        self.assertEqual(client.problems("kept/more.slop", 2), [])
        self.assertEqual(len(client.problems("main.slop", 2, bool)), 1)

    def test_a_project_in_another_one(self):
        self.write({"lib/x.slop": "pub fn x()->usize = 1\n", "sub/lib/x.slop": "pub fn x()->Bytes = \"\"\n", "sub/lib/y.slop": "use lib.x.{x}\npub fn y()->Bytes = x()\n"})
        client = self.client(more={"workspaceFolders": [{"uri": "file://" + str(one), "name": one.name} for one in (self.work, self.work / "sub")]})
        for name in ("main.slop", "sub/lib/y.slop", "lib/x.slop"):
            client.open(name)
            self.assertEqual(client.problems(name), [], name)
        client.change("main.slop", MAIN + "\n", 2)
        client.problems("main.slop", 2)
        self.assertEqual(client.problems("sub/lib/y.slop"), [])
        # Programs of both projects use this one. The first one that finds a mistake in it is in the other project.
        self.write({"a/use.slop": "use lib.x.{x}\nfn main()->Unit = print_num(x())\n", "b.slop": "use lib.x.{x}\nfn main()->Unit = print_num(x())\n"})
        client.tell("workspace/didChangeWorkspaceFolders", {"event": {"added": [{"uri": "file://" + str(self.work / "a"), "name": "a"}], "removed": []}})
        client.change("lib/x.slop", "pub fn x()->usize = \"x\"\n", 2)
        self.assertEqual(client.problems("lib/x.slop", 2, bool)[0][:3], (0, 20, 1))

    def test_folders_that_come_and_go(self):
        later, door = self.outside / "later", self.outside / "door"
        door.symlink_to("later")
        self.write({".h/x.slop": "fn x()->usize = 1\n"})
        client = self.client("--contracts", more={"workspaceFolders": [{"uri": "file://" + str(one), "name": one.name} for one in (self.work, later, door)]})
        client.open(".h/x.slop")
        self.assertEqual(client.problems(".h/x.slop"), [])
        self.write({"main.slop": "fn main()->Unit = 1\n", "sub/a.slop": "pub fn same(x:usize)->usize\n  requires x<9\n  ensures out==x\n= x+1\n"}, later)
        client.open("../later/main.slop")
        self.assertEqual(len(client.problems("../later/main.slop", 1, bool)), 1)
        client.tell("workspace/didChangeWorkspaceFolders", {"event": {"added": [], "removed": [{"uri": "file://" + str(door), "name": "door"}]}})
        client.change("../later/main.slop", "fn main()->Unit = 2\n", 2)
        self.assertEqual(len(client.problems("../later/main.slop", 2)), 1)
        client.change("../later/main.slop", "fn main()->Unit = ()\n", 3)
        # A file that nobody changed is proved again in its new project.
        client.open("../later/sub/a.slop")
        self.assertEqual(client.problems("../later/sub/a.slop"), [])
        client.save("../later/sub/a.slop")
        [mistake] = client.problems("../later/sub/a.slop", 1, bool)
        client.tell("workspace/didChangeWorkspaceFolders", {"event": {"added": [{"uri": "file://" + str(later / "sub"), "name": "sub"}], "removed": []}})
        client.change(".h/x.slop", "fn x()->usize = (\n", 2)
        self.assertEqual(len(client.problems(".h/x.slop", 2)), 1)
        self.assertEqual(client.problems("../later/sub/a.slop", 1, bool), [mistake])
        self.assertNotIn("bug in slop lsp", client.said())
        self.assertNotIn("Error", client.said())

    def test_a_folder_that_nobody_may_read(self):
        client = self.client("--root", str(self.work))
        client.open("main.slop")
        self.assertEqual(client.problems("main.slop"), [])
        (self.work / "lib").chmod(0)
        try:
            if os.access(self.work / "lib", os.R_OK):
                self.skipTest("this user may read everything")
            client.change("main.slop", MAIN + "// 2\n", 2)
            self.assertEqual(client.problems("main.slop", 2), [(0, 0, 1, "Slop can't read lib: Permission denied")])
        finally:
            (self.work / "lib").chmod(0o755)
        self.assertEqual(client.problems("main.slop", 2, lambda rows: not rows), [])
        self.work.rename(self.outside / "gone")
        client.change("main.slop", MAIN + "// 3\n", 3)
        self.assertIn("--root needs a folder", client.problems("main.slop", 3)[0][3])
        (self.outside / "gone").rename(self.work)
        self.assertEqual(client.problems("main.slop", 3, lambda rows: not rows), [])

    def test_the_library_next_to_a_project(self):
        shutil.copytree(ROOT / "std", self.outside / "std")
        client = self.client("--std-root", str(self.outside / "std"))
        client.open("main.slop")
        client.problems("main.slop")
        text = (ROOT / "std/parse.slop").read_text()
        client.open("../std/parse.slop", text + "fn half(\n")
        self.assertEqual(client.problems("../std/parse.slop")[0][3][:8], "expected")
        client.change("../std/parse.slop", "fn fresh()->Unit = ()\n" + text, 2)
        self.assertEqual(client.problems("../std/parse.slop", 2), [])
        self.assertEqual(client.ask("textDocument/documentSymbol", client.at("../std/parse.slop", "fresh"))[0]["name"], "fresh")
        self.assertIn("isn't part of a project", client.ask("textDocument/rename", client.at("../std/parse.slop", "fresh", newName="stale"))["message"])

    def test_two_spellings_of_a_uri(self):
        wrong = "pub fn same(x:usize)->usize\n  requires x<9\n  ensures out==x\n= x+1\n"
        project = self.outside / "a@b"
        self.write({"claim.slop": wrong, "bad.slop": "pub fn bad()->usize = same(1)\n", "main.slop": "use bad.{bad}\nfn main()->Unit = print_num(bad())\n", "use.slop": ""}, project)
        client = self.client("--contracts", folder=project)
        client.open("main.slop")
        new = client.uri("bad.slop")
        old = new.replace("%40", "@")
        self.assertEqual(len(client.problems(old, None, bool)), 1)
        told = len(client.notes)
        client.open(new, "pub fn bad()->usize = same(1)\n")
        self.assertEqual(len(client.problems(new)), 1)
        # For the editor, it's one file, so the last list counts.
        self.assertEqual([(note["params"]["uri"], len(note["params"]["diagnostics"])) for note in client.notes[told:] if note["params"].get("uri") in (old, new)][-1], (new, 1))
        # The same goes for a contract that's wrong in a file that a saved one uses.
        client.change(new, "pub fn bad()->usize = 1\n", 2)
        client.open("use.slop", "use claim.{same}\nfn main()->Unit = print_num(same(1))\n")
        client.problems("use.slop")
        client.save("use.slop")
        new = client.uri("claim.slop")
        old = new.replace("%40", "@")
        [mistake] = client.problems(old, None, bool)
        client.open(new, wrong)
        self.assertEqual((client.problems(new, 1, bool), client.shown[old][1]), ([mistake], []))

    def test_a_file_outside_of_the_project(self):
        self.write({"secret.slop": "pub fn secret()->usize = 7\n", "alone.slop": "fn main()->Unit = 1\nfn ("}, self.outside)
        client = self.client()
        client.open("../alone.slop")
        self.assertEqual(client.problems("../alone.slop")[0][:3], (1, 3, 1))
        for uri in ("untitled:Untitled-1", "file://elsewhere/a.slop", "file:///a%00b.slop", "file:///etc/passwd", "http://a/b.slop", "file:///a.slop?query"):
            client.open(uri, "fn go()->usize = 1\n")
            self.assertEqual(client.problems(uri), [], uri)
            self.assertEqual([one["name"] for one in client.ask("textDocument/documentSymbol", {"textDocument": {"uri": uri}})], ["go"])
            for question in ("hover", "definition", "references", "prepareRename"):
                self.assertIsNone(client.ask("textDocument/" + question, {"textDocument": {"uri": uri}, "position": {"line": 0, "character": 3}}))
            self.assertIn("isn't part of a project", client.ask("textDocument/rename", {"textDocument": {"uri": uri}, "position": {"line": 0, "character": 3}, "newName": "gone"})["message"])
            client.change(uri, "// More\nfn go()->usize = 1\nfn (\n", 2)
            self.assertEqual([(one["name"], one["range"]["start"]["line"]) for one in client.ask("textDocument/documentSymbol", {"textDocument": {"uri": uri}})], [("go", 1)])
        # Without its text, nobody gets to know what's in it.
        for uri in (client.uri("../secret.slop"), "file://" + str(self.work) + "/../secret.slop", "file:///etc/hosts", "file:///dev/zero"):
            for question in ("hover", "definition", "references", "documentSymbol", "formatting", "completion"):
                self.assertFalse(client.ask("textDocument/" + question, {"textDocument": {"uri": uri}, "position": {"line": 0, "character": 8}}), (uri, question))

    def test_links(self):
        self.write({"secret.slop": "pub fn secret()->usize = 7\n"}, self.outside)
        (self.work / "elsewhere.slop").symlink_to("../secret.slop")
        (self.work / "away").symlink_to("..")
        (self.work / "near.slop").symlink_to("lib/math.slop")
        (self.outside / "door").symlink_to("project")
        client = self.client(folder=self.outside / "door")
        client.open("main.slop", "use elsewhere.{secret}\n" + MAIN)
        self.assertIn("elsewhere", client.problems("main.slop")[0][3])
        self.assertIsNone(client.ask("textDocument/hover", {"textDocument": {"uri": client.uri("elsewhere.slop")}, "position": {"line": 0, "character": 8}}))
        client.change("main.slop", MAIN, 2)
        self.assertEqual(client.problems("main.slop", 2), [])
        # Answers spell the folder like the editor does.
        self.assertEqual(client.ask("textDocument/definition", client.at("main.slop", "double(n)"))["uri"], client.uri("lib/math.slop"))
        found = client.ask("textDocument/rename", client.at("main.slop", "double(n)", newName="twice"))["documentChanges"]
        self.assertEqual(sorted(one["textDocument"]["uri"] for one in found), [client.uri("lib/math.slop"), client.uri("main.slop")])
        # The text of a link belongs to the file that it leads to.
        client.open("near.slop", MATH.replace("double", "twice"))
        self.assertEqual(client.problems("main.slop", 2, bool)[0][3], "unknown import double")

    def test_a_folder_that_becomes_a_link(self):
        self.write({"d/x.slop": "pub fn two()->usize = 2\n", "e/x.slop": "pub fn one()->usize = 1\npub fn two()->usize = 2\n", "main.slop": "use e.x.{one}\nfn main()->Unit = print_num(one())\n"})
        client = self.client()
        client.open("main.slop")
        client.open("d/x.slop")
        self.assertEqual((client.problems("main.slop"), client.problems("d/x.slop")), ([], []))
        shutil.rmtree(self.work / "d")
        (self.work / "d").symlink_to("e")
        client.tell("workspace/didChangeWatchedFiles", {"changes": []})
        text = "// More\npub fn one()->usize = 3\n"
        client.change("d/x.slop", text, 2)
        self.assertEqual(client.problems("d/x.slop", 2), [])
        # It's the same file as e/x.slop now, and this is what's in it.
        found = {one["textDocument"]["uri"]: one["edits"] for one in client.ask("textDocument/rename", client.at("main.slop", "one()", newName="uno"))["documentChanges"]}
        self.assertEqual(applied(text, found[client.uri("d/x.slop")]), text.replace("one", "uno"))
        self.assertEqual(set(found), {client.uri("main.slop"), client.uri("d/x.slop")})
        client.tell("textDocument/didClose", {"textDocument": {"uri": client.uri("d/x.slop")}})
        self.assertEqual(client.ask("textDocument/definition", client.at("main.slop", "one()"))["range"]["start"], {"line": 0, "character": 7})
        client.change("main.slop", "use e.x.{two}\nfn main()->Unit = print_num(two(1))\n", 2)
        self.assertEqual(len(client.problems("main.slop", 2)), 1)

    def test_a_link_that_moves(self):
        links = self.outside / "links"
        links.mkdir()
        self.write({"v1/math.slop": "pub fn go()->usize = 1\n", "v2/math.slop": "\npub fn go(x:usize)->usize = x\n", "main.slop": "use now.math.{go}\nfn main()->Unit = print_num(go())\n"})
        (links / "now").symlink_to("../project/v1")
        (self.work / "now").symlink_to("../links/now")
        client = self.client()
        client.open("main.slop")
        client.open("now/math.slop")
        self.assertEqual(client.problems("main.slop"), [])
        self.assertEqual(client.ask("textDocument/definition", client.at("main.slop", "go()"))["uri"], client.uri("now/math.slop"))
        client.tell("textDocument/didClose", {"textDocument": {"uri": client.uri("now/math.slop")}})
        (links / "now").unlink()
        (links / "now").symlink_to("../project/v2")
        client.save("main.slop")
        self.assertEqual(client.problems("main.slop", 1, bool), [(1, 28, 1, "wrong number of arguments")])
        self.assertEqual(client.ask("textDocument/definition", client.at("main.slop", "go()"))["uri"], client.uri("v2/math.slop"))

    def test_one_file_that_is_open_twice(self):
        (self.work / "same.slop").symlink_to("main.slop")
        client = self.client()
        client.open("main.slop")
        client.open("same.slop")
        self.assertEqual((client.problems("main.slop"), client.problems("same.slop")), ([], []))
        # The one that changed last counts for a check, and a question is about the text that somebody looks at.
        client.change("main.slop", "\n" + MAIN.replace("double(n)", '"x"'), 2)
        self.assertEqual([row[0] for row in client.problems("main.slop", 2)], [4])
        client.change("main.slop", "\n\n" + MAIN, 3)
        [one] = client.ask("textDocument/rename", client.at("main.slop", "pick(Yes", newName="take"))["documentChanges"]
        self.assertEqual((one["textDocument"], applied("\n\n" + MAIN, one["edits"])), ({"uri": client.uri("main.slop"), "version": 3}, "\n\n" + MAIN.replace("pick", "take")))
        [one] = client.ask("textDocument/rename", client.at("same.slop", "pick(Yes", newName="take"))["documentChanges"]
        self.assertEqual((one["textDocument"], applied(MAIN, one["edits"])), ({"uri": client.uri("same.slop"), "version": 1}, MAIN.replace("pick", "take")))

    def test_strange_names(self):
        name = ("a b%20漢#é.slop" if sys.platform == "darwin" else os.fsdecode(b"a b%20\xff#\xc3\xa9.slop"))
        self.write({name: "fn go()->usize = 1\nfn main()->Unit = print_num(go())\n"})
        client = self.client()
        uri = "file://" + quote(os.fsencode(self.work / name))
        found = client.ask("textDocument/definition", {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 29}})
        self.assertEqual((found["uri"], found["range"]["start"]), (uri, {"line": 0, "character": 3}))

    # Messages

    def test_the_start_and_the_end(self):
        client = self.client(start=False)
        self.assertEqual(client.ask("textDocument/hover", {})["code"], -32002)
        client.tell("textDocument/didOpen", {"textDocument": {}})
        info = client.ask("initialize", {"processId": None, "rootUri": None, "capabilities": {}})["serverInfo"]
        self.assertEqual(f"{info['name']} {info['version']}\n", subprocess.check_output([ROOT / "slop", "--version"], text=True))
        self.assertEqual(client.ask("initialize", {"capabilities": {}})["code"], -32600)
        self.assertEqual(client.ask("textDocument/nonsense", {})["code"], -32601)
        self.assertEqual(client.ask("textDocument/hover", {})["code"], -32602)
        client.tell("$/setTrace", {"value": "off"})
        # Some editors send this without params, and others say that they are null.
        client.send({"jsonrpc": "2.0", "id": 99, "method": "shutdown", "params": None})
        self.assertIsNone(client.wait(99)["result"])
        self.assertEqual(client.ask("textDocument/hover", {})["code"], -32600)
        client.tell("exit")
        self.assertEqual(client.process.wait(60), 0)
        for end in (lambda one: one.tell("exit"), lambda one: one.process.stdin.close()):
            client = self.client()
            client.open("main.slop")
            end(client)
            self.assertEqual(client.process.wait(60), 1)
        client = self.client()
        client.process.stdout.close()
        client.request("textDocument/documentSymbol", client.at("main.slop", "pick"))
        self.assertEqual(client.process.wait(20), 1)
        client = self.client()
        client.problems("main.slop") if client.open("main.slop") else None
        client.process.send_signal(signal.SIGTERM)
        self.assertEqual(client.process.wait(60), 143)
        self.assertEqual([path.name for path in self.outside.iterdir()], ["project"])

    def test_headers(self):
        client = self.client()
        body = json.dumps({"jsonrpc": "2.0", "id": "a", "method": "textDocument/documentSymbol", "params": client.at("main.slop", "u")}).encode()
        whole = b"content-type: application/vscode-jsonrpc; charset=utf-8\r\nCONTENT-LENGTH:%d\r\n\r\n" % len(body) + body
        for at in range(0, len(whole), 7):
            client.raw(whole[at:at + 7])
        self.assertEqual(len(client.wait("a")["result"]), 3)
        client.raw(whole + whole.replace(b'"a"', b'"b"'))
        self.assertEqual((client.wait("a")["id"], client.wait("b")["id"]), ("a", "b"))
        # After a message that nobody can read, the next one still counts.
        for bad, code in ((b"Content-Length: 1\r\n\r\n{", -32700), (b"Content-Length: 0\r\n\r\n", -32700), (b"Content-Length: 4\r\n\r\n\"\xff\"\xff", -32700), (b"Length: 0\r\n\r\n", -32700),
                          (b"Content-Length: 5\r\nContent-Length: 6\r\n\r\n", -32700), (b"Content-Length: -5\r\n\r\n", -32700), (b"Content-Length: 2\r\n\r\n[]", -32600), (b"Content-Length: 1\r\n\r\n7", -32600)):
            client.raw(bad)
            self.assertEqual(client.wait(None)["error"]["code"], code, bad)
        for body in (b'{"jsonrpc":"2.0","id":5,"method":"textDocument/hover","params":[]}', b'{"jsonrpc":"2.0","id":5,"method":"textDocument/hover","params":{"textDocument":{"uri":7}}}',
                     b'{"jsonrpc":"2.0","id":5,"method":"textDocument/hover","params":{"textDocument":{"uri":"file:///x.slop"},"position":{"line":1e99,"character":0}}}'):
            client.send(body)
            self.assertIn(client.wait(5).get("error", {}).get("code"), (-32602, None))
        client.raw(b"Content-Length: %d\r\n\r\n" % (lsp_server.LONGEST + 1))
        self.assertEqual(client.wait(None)["error"]["code"], -32600)
        for _ in range(lsp_server.LONGEST >> 20):
            client.raw(b"x" * (1 << 20))
        client.raw(b"x")
        self.assertEqual(client.close(), 0)
        client = self.client()
        client.raw(b"x" * 5000)
        self.assertEqual(client.wait(None)["error"]["code"], -32700)
        self.assertEqual(client.process.wait(60), 1)

    def test_values_of_the_wrong_type(self):
        for wrong in ({"processId": 1 << 40}, {"processId": "x"}, {"rootUri": "file:///\ud800"}, {"rootUri": 5}, {"workspaceFolders": True}, {"workspaceFolders": [5, {"uri": 5}]},
                      {"capabilities": {"textDocument": {"hover": {"contentFormat": 5}}, "general": 5}}, {"capabilities": None}, {"initializationOptions": 5}):
            client = self.client(start=False)
            self.assertIn("capabilities", client.ask("initialize", wrong), wrong)
            self.assertEqual(client.close(), 0)
        client = self.client()
        for method, params in (("workspace/didChangeWorkspaceFolders", {"event": {"added": True}}), ("workspace/didChangeWorkspaceFolders", {"event": {"removed": 5}}), ("textDocument/didSave", {}),
                               ("textDocument/didOpen", {"textDocument": {"uri": "file:///\ud800.slop", "text": "\ud800"}}), ("textDocument/didChange", {"textDocument": 5}), ("$/cancelRequest", {"id": [1]})):
            client.tell(method, params)
        self.assertEqual(len(client.ask("textDocument/documentSymbol", client.at("main.slop", "u"))), 3)
        for method in lsp_server.ANSWERS:
            for uri in (["x"], {"name": "x"}):
                self.assertEqual(client.ask(method, {"textDocument": {"uri": uri}, "position": 5})["code"], -32602)

    def test_invalid_versions_are_unknown(self):
        client = self.client()
        client.open("main.slop", version=True)
        self.assertEqual(client.problems("main.slop", None), [])
        client.change("main.slop", MAIN.replace("double(n)", '"x"'), False)
        self.assertEqual(len(client.problems("main.slop", None, bool)), 1)
        client.change("main.slop", MAIN, "2")
        self.assertEqual(client.problems("main.slop", None, lambda rows: not rows), [])
        edits = client.ask("textDocument/rename", client.at("main.slop", "pick", newName="choose"))
        self.assertIsNone(edits["documentChanges"][0]["textDocument"]["version"])

    def test_rename_error_with_cr_line_endings(self):
        self.write({"cr.slop": "pub fn a()->usize = 1\rpub fn b()->usize = (\r"})
        client = self.client()
        error = client.ask("textDocument/rename", client.at("cr.slop", "a()", newName="z"))
        self.assertTrue(error["message"].startswith("cr.slop:3:1: expected an expression here, found the end of the file"), error)

    def test_opened_again(self):
        client, text = self.client(), MAIN.replace("double(n)", '"x"')
        client.open("main.slop", text)
        self.assertEqual(len(client.problems("main.slop")), 1)
        client.tell("textDocument/didClose", {"textDocument": {"uri": client.uri("main.slop")}})
        client.shown.clear()
        client.open("main.slop", text)
        self.assertEqual(len(client.problems("main.slop", 1)), 1)

    def test_code_that_is_nested_deeply(self):
        client = self.client()
        client.open("main.slop", "fn main()->Unit = print_num(" + "+".join(["1"] * 20_000) + ")\n")
        client.open("lib/math.slop")
        self.assertEqual(client.problems("lib/math.slop"), [])
        client.change("main.slop", MAIN, 2)
        self.assertIn("Twice", self.hover(client, "main.slop", "double(n)"))
        self.assertEqual(client.problems("main.slop", 2), [])

    def test_a_check_that_breaks(self):
        """Whatever goes wrong in a check, somebody has to answer the next question."""
        code = f"import sys; sys.path.insert(0, {str(ROOT / 'tools')!r}); import lsp_server; lsp_server.Checks.compiled = lambda *all: 1/0; sys.exit(lsp_server.main())"
        client = self.client(command=[sys.executable, "-c", code])
        client.open("main.slop")
        self.assertIn("Twice", self.hover(client, "main.slop", "double(n)"))
        self.assertEqual(client.problems("main.slop"), [(0, 0, 3, "Slop couldn't check this file. This is a bug in slop lsp: ZeroDivisionError.")])
        self.assertEqual(client.close(), 0)

    def test_two_questions_with_one_id(self):
        client = self.client()
        question = {"jsonrpc": "2.0", "id": 5, "method": "textDocument/references", "params": client.at("main.slop", "double(n)")}
        client.send([question, question])
        codes = [client.wait(5).get("error", {}).get("code") for _ in range(2)]
        self.assertIn(sorted(codes, key=str), ([-32600, None], [None, None]))

    def test_an_editor_that_is_gone(self):
        # The pipes stay open here, but the process that asked for the server is gone.
        with subprocess.Popen(["sleep", "600"]) as editor:
            client = self.client(more={"processId": editor.pid})
            self.assertEqual(len(client.ask("textDocument/documentSymbol", client.at("main.slop", "u"))), 3)
            editor.kill()
        self.assertEqual(client.process.wait(30), 1)

    def test_a_completion_after_the_editor_is_gone(self):
        with subprocess.Popen(["sleep", "600"]) as editor:
            client, _ = self.slow(more={"processId": editor.pid})
            self.write({"slopc.py": FOREVER.replace('if "--json" in sys.argv', 'if "--overlay-stdin" in sys.argv')}, self.outside)
            client.open("main.slop", MAIN.replace("double(n)", "_") + "// slow\n")
            client.request("textDocument/completion", client.at("main.slop", "_,"))
            started = self.outside / "started"
            end = time.monotonic() + 30
            while time.monotonic() < end and not (started.exists() and started.read_text().strip()):
                time.sleep(.05)
            calls = started.read_text().split()
            self.assertTrue(any(map(self.runs, calls)))
            # The server, its pipes and its compiler still exist after this.
            editor.kill()
        self.assertEqual(client.process.wait(20), 1)
        self.assertFalse(any(map(self.runs, calls)))

    def slow(self, *options, **kwargs):
        """A compiler that never finishes with a file that says slow."""
        self.write({"slopc.py": FOREVER}, self.outside)
        fake = self.outside / "bin/slopc"
        fake.parent.mkdir()
        fake.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{self.outside}/slopc.py" "$@"\n')
        fake.chmod(0o755)
        started = self.outside / "started"
        client = self.client("--std-root", str(ROOT / "std"), *options, SLOPC=str(fake), REAL=str(COMPILER), STARTED=str(started), **kwargs)

        def running(text):
            """Wait until it compiles something."""
            end, seen = time.monotonic() + 60, len(started.read_text().split()) if started.exists() else 0
            client.change("main.slop", text, client.version)
            while time.monotonic() < end:
                for one in (started.read_text().split() if started.exists() else ())[seen:]:
                    if self.runs(one):
                        return int(one)
                time.sleep(.02)
            raise AssertionError("nothing runs")
        return client, running

    def test_a_check_that_takes_long(self):
        client, running = self.slow()
        client.open("main.slop")
        client.version = 2
        process = running(MAIN + "// slow\n")
        # A new version stops the old check.
        client.change("main.slop", MAIN.replace("double(n)", '"x"'), 3)
        self.assertEqual(len(client.problems("main.slop", 3)), 1)
        self.assertFalse(self.runs(process))
        self.assertNotIn(2, [note["params"].get("version") for note in client.notes])
        client.version = 4
        process = running(MAIN + "// slow again\n")
        self.assertEqual(client.close(), 0)
        self.assertFalse(self.runs(process))
        self.assertEqual(sorted(path.name for path in self.outside.iterdir()), ["bin", "project", "slopc.py", "started"])

    def test_the_end_in_the_middle_of_something(self):
        def leave(client, how):
            if how == "end":
                client.process.stdin.close()
                # Without this, somebody could still wait for the answer.
                client.process.stdout.close()
            else:
                client.tell("exit")
            self.assertEqual(client.process.wait(20), 1)
        for how in ("end", "exit"):
            for what in ("proof", "question"):
                with self.subTest(how=how, what=what):
                    if (self.outside / "bin").exists():
                        shutil.rmtree(self.outside / "bin")
                        (self.outside / "started").unlink()
                    client, _ = self.slow(*(["--contracts"] if what == "proof" else []))
                    client.open("lib/math.slop")
                    client.problems("lib/math.slop")
                    if what == "proof":
                        self.write({"slopc.py": FOREVER.replace('if b"slow"', 'if any("/proof/" in one for one in sys.argv) or b"slow"')}, self.outside)
                        client.save("lib/math.slop")
                    else:
                        client.open("main.slop", MAIN.replace("double(n)", "_") + "// slow\n")
                        client.request("textDocument/completion", client.at("main.slop", "_,"))
                    end, stay = time.monotonic() + 30, []
                    while time.monotonic() < end and not stay:
                        time.sleep(.2)
                        stay = [one for one in (self.outside / "started").read_text().split() if self.runs(one)]
                    self.assertTrue(stay)
                    leave(client, how)
                    end = time.monotonic() + 20
                    while time.monotonic() < end and any(map(self.runs, stay)):
                        time.sleep(.05)
                    self.assertFalse(any(map(self.runs, stay)))
                    self.assertEqual(sorted(path.name for path in self.outside.iterdir()), ["bin", "project", "slopc.py", "started"])

    def runs(self, process):
        if sys.platform == "darwin":
            result = subprocess.run(["ps", "-ww", "-p", str(int(process)), "-o", "command="], capture_output=True)
            return b"slopc.py" in result.stdout
        try:
            return b"slopc.py" in Path(f"/proc/{process}/cmdline").read_bytes()
        except OSError:
            return False

    def test_cancel(self):
        client, running = self.slow()
        text = MAIN.replace("double(n)", "_") + "// slow\n"
        client.open("main.slop")
        client.problems("main.slop")
        client.change("main.slop", text, 2)
        # The first one runs, and the second one waits.
        first, second = client.request("textDocument/completion", client.at("main.slop", "_,")), client.request("textDocument/hover", client.at("main.slop", "pick"))
        client.tell("$/cancelRequest", {"id": second})
        time.sleep(.3)
        client.tell("$/cancelRequest", {"id": 12345})
        client.tell("$/cancelRequest", {"id": first})
        self.assertEqual([client.wait(one)["error"]["code"] for one in (first, second)], [-32800, -32800])
        client.change("main.slop", MAIN, 3)
        self.assertEqual(client.problems("main.slop", 3), [])
        self.assertIn("Twice", self.hover(client, "main.slop", "double(n)"))

    def test_the_launcher(self):
        client = self.client(command=["sh", str(ROOT / "slop"), "lsp", "--stdio"])
        client.open("main.slop")
        self.assertEqual(client.problems("main.slop"), [])
        self.assertEqual(client.close(), 0)
        done = subprocess.run(["sh", str(ROOT / "slop"), "lsp", "--nonsense"], capture_output=True, text=True, env={**os.environ, "SLOPC": str(COMPILER)})
        self.assertEqual((done.returncode, done.stdout), (2, ""))

    # Parts

    def test_places(self):
        choose = random.Random(5)
        for _ in range(2000):
            text = "".join(choose.choice("ab é😀\n\r\n") for _ in range(choose.randrange(12)))
            source, at = text.encode(), choose.randrange(len(text) + 1)
            offset, lines = len(text[:at].encode()), Lines(source)
            for unit, code, size in (("utf-8", "utf-8", 1), ("utf-16", "utf-16-le", 2)):
                place = lines.place(offset, unit)
                # An editor has no place between CR and LF.
                split = text[at - 1:at + 1] == "\r\n"
                self.assertEqual(lines.offset(place, unit), offset - split, (text, at))
                before = text[:at].replace("\r\n", "\n").replace("\r", "\n") if not split else text[:at - 1].replace("\r\n", "\n").replace("\r", "\n") + "\r"
                self.assertEqual(place, {"line": before.count("\n"), "character": len(before[before.rfind("\n") + 1:].encode(code)) // size}, (text, at))
        lines = Lines("a😀b\n".encode())
        # In the middle of a character means before it, and too far to the right means the end of the line.
        self.assertEqual([lines.offset({"line": 0, "character": one}, "utf-16") for one in (0, 1, 2, 3, 4, 5, 99)], [0, 1, 1, 5, 6, 6, 6])
        self.assertEqual([lines.offset({"line": 0, "character": one}, "utf-8") for one in (1, 2, 4, 5, 99)], [1, 1, 1, 5, 6])

        file = names.File("x", b"a\n\nbc\r\nd")
        self.assertEqual([file.position(one) for one in (0, 1, 2, 3, 5, 7, 8)], [(1, 1), (1, 2), (2, 1), (3, 1), (3, 3), (4, 1), (4, 2)])

    def test_unreadable_bytes_keep_their_offsets(self):
        source = b"\xfe\xfe\xc3\n\xc3\xa9\r\n"
        lines = Lines(source)
        for byte in (0, 1, 2, 3, 4, 6, 8):
            self.assertEqual(lines.offset(lines.place(byte, "utf-16"), "utf-16"), byte)
        self.assertEqual(lsp_server.column(b"\xff\xff", 1, "utf-16"), 1)
        self.assertEqual(lsp_server.edited(source, [((0, 2), (0, 4), b"")], "utf-16"), b"\xfe\xfe\n\xc3\xa9\r\n")

    def test_many_edits_at_once(self):
        choose = random.Random(7)
        for _ in range(3000):
            text = "".join(choose.choice("ab é😀\n\r\n") for _ in range(choose.randrange(12)))
            source, edits = text.encode(), []
            for unit in ("utf-8", "utf-16"):
                now, edits = source, []
                for _ in range(choose.randrange(4)):
                    start, end = (tuple({"line": choose.randrange(5), "character": choose.randrange(6)}.values()) for _ in range(2))
                    new = "".join(choose.choice("x\n\ré") for _ in range(choose.randrange(4))).encode()
                    edits.append((start, end, new))
                    lines = Lines(now)
                    first, last = sorted(lines.offset({"line": line, "character": character}, unit) for line, character in (start, end))
                    now = now[:first] + new + now[last:]
                self.assertEqual(lsp_server.edited(source, edits, unit), now, (text, edits))

    def test_edits_between_versions(self):
        choose = random.Random(6)

        def some():
            return "".join(choose.choice(("a\n", "b\n", "\n", "é😀\n", "x", "\r\n")) for _ in range(choose.randrange(9)))
        for _ in range(2000):
            same, before, after, end = some(), some(), some(), some()
            old, new = (same + before + end).encode(), (same + after + end).encode()
            self.assertEqual(applied(old.decode(), rewritten(old, new, "utf-16")).encode(), new, (old, new))
            change = Change(old, new)
            self.assertEqual([old[was:was + size] for was, _, size in change.same], [new[now:now + size] for _, now, size in change.same])
            start = choose.randrange(len(old) + 1)
            stop = choose.randrange(start, len(old) + 1)
            if place := change.carry(start, stop):
                self.assertLessEqual(place[0], place[1])
                if len(new[place[0]:place[1]]) == stop - start and any(was <= start and stop <= was + size for was, _, size in change.same):
                    self.assertEqual(old[start:stop], new[place[0]:place[1]])
        # A name keeps its place between two changes.
        old, new = b"a\nfn b()\nc\n", b"ax\nfn b()\nd\n"
        # So does a whole line next to a new one that starts or ends like it.
        old, new = b"fn mk()\nfn go()\n", b"fn more()\nfn mk()\nfn go()\nfn no()\n"
        self.assertEqual((Change(old, new).carry(0, 7), Change(old, new).carry(3, 5), Change(old, new).carry(8, 16), Change(old, new).carry(3)), ((10, 17), (13, 15), (18, 26), 13))
        old, new = b"a\nfn b()\nc\n", b"ax\nfn b()\nd\n"
        self.assertEqual((Change(old, new).carry(2, 8), Change(old, new).carry(5, 6), Change(old, new).carry(9, 10), Change(old, new).around(0, 8)), ((3, 9), (6, 7), None, (None, 9)))

    def test_equal_lines_in_other_functions(self):
        """An edit moves a function, but never into another one."""
        body = "  let y=x\n  let z=y\n  z\n}\n"
        old = f"pub fn one(x:usize)->usize = {{\n{body}pub fn two(x:Bytes)->Bytes = {{\n{body}fn main()->Unit = print_num(one(1))\n"
        new = old.replace("let z=y", "let z=(y", 1).replace("(x:usize)", "(x:usize, n:usize)").replace("(x:Bytes)", "(x:Bytes, n:usize)").replace("one(1)", "one(1,2)")
        change, at = Change(old.encode(), new.encode()), old.index("pub fn two")
        for name in ("let y=x", "z\n"):
            for start, moved in ((0, 0), (at, new.index("pub fn two"))):
                place, found = old.index(name, start), new.index(name, moved)
                self.assertEqual(change.carry(place, place + len(name)), (found, found + len(name)))
        # The start of a word that's new doesn't belong to the name after it.
        old = b"  main(across)\n"
        self.assertEqual(Change(old, b"  match a main(across)\n").carry(2, 6), (10, 14))
        self.assertEqual(Change(old, b"  main(a b across)\n").carry(7, 13), (11, 17))
        # Between two edits that are far apart, everything stays.
        lines = [f"fn f{number}()->usize = {{\n  let y=1\n  y\n}}\n" for number in range(600)]
        old, new = "".join(lines).encode(), ("".join(lines).replace("y=1", "y=(1", 1) + "// End\n").encode()
        change = Change(old, new)
        self.assertEqual([place for line in re.finditer(rb"\w[^\n]*", old) if not (place := change.carry(line.start(), line.end())) or old[slice(*line.span())] != new[slice(*place)]], [(21, 29)])
        self.assertEqual(len(rewritten(old, new, "utf-16")), 2)
        # A lot of repeated or shuffled lines can't take long.
        choose, started = random.Random(3), time.monotonic()
        for some in (lambda: b"%d\n" % choose.randrange(9), lambda: b"fn f%d()\n" % choose.randrange(30_000)):
            old, new = (b"".join(some() for _ in range(30_000)) for _ in range(2))
            change = Change(old, new)
            self.assertTrue(all(old[was:was + size] == new[now:now + size] for was, now, size in change.same))
        self.assertLess(time.monotonic() - started, 20)

    def test_what_stays_in_memory(self):
        folder = self.outside / "copies"
        folder.mkdir()
        os.environ["SLOPC"], was = str(COMPILER), os.environ.get("SLOPC")
        confined = lsp_server.names.CONFINED
        try:
            view = lsp_server.View(str(self.work), None, str(folder / "1"))
            path = str(self.work / "main.slop")
            for number in range(20):
                for source in (MAIN + f"// {number}\n", MAIN + f"fn ( {number}"):
                    contents = {path: source.encode()}
                    view.update(view.readable(contents))
                    self.assertEqual(view.load(view.copied(path))[1].source, (MAIN + f"// {number}\n").encode())
                    view.update(contents)
                    self.assertEqual(Path(view.root, "main.slop").read_text(), source)
            for number in range(10):
                # Files that aren't open change too.
                self.write({"lib/math.slop": MATH + f"// {number}\n"})
                view.update(view.readable(contents))
                view.load(view.copied(path))
            self.assertLessEqual(len([source for source in view.trees if source.startswith(MATH.encode())]), 1)
            mine = [source for source in view.trees if source.startswith(MAIN.encode())]
            self.assertLessEqual(len(mine), 3)
            self.assertLessEqual(len([source for source in view.known if source.startswith(MAIN.encode())]), 3)
            view.update({})
            self.assertEqual(Path(view.root, "main.slop").read_text(), MAIN)
            self.assertEqual(view.good, {})
            # What a check adds to a file mustn't stay, but the imports that it tries can.
            view.trees[MAIN.encode() + b"// old\nfn main()->Unit = ()\n"] = view.trees[b"use lib.math.{x}\n"] = view.trees[MATH.encode()] = ()
            self.write({"more.slop": "fn more()->Unit = ()\n"})
            view.update({})
            self.assertEqual({source for source in view.trees if b"old" in source or b"{x}" in source}, {b"use lib.math.{x}\n"})
            # Something can have deleted old files.
            shutil.rmtree(folder)
            view.counted = 0
            view.update({})
            self.assertEqual(Path(view.root, "main.slop").read_text(), MAIN)
        finally:
            os.environ.pop("SLOP_CONFINED", None)
            lsp_server.names.CONFINED = confined
            if was is None:
                del os.environ["SLOPC"]
            else:
                os.environ["SLOPC"] = was


if __name__ == "__main__":
    unittest.main()
