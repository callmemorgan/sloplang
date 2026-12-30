import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import built_in  # noqa: E402
from tools.test_pkg import FILES, project, relock  # noqa: E402

COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()
MATH = """\
// Twice a number.
pub fn double(x:usize)->usize
  requires x<100
  ensures out==x+x
= x+x
pub fn first[T](a b:T)->T = a
"""
MAIN = """\
use lib.math.{double}
type Reply = Yes(usize) | No
fn pick(r:Reply)->usize = match r {
  Yes(n) => n,
  No => 0
}
fn main()->Unit = {
  if argc()==0 { print_num(pick(Yes(double(2)))) } else { print_line("more") }
}
"""
LATE = """\
import sys, threading
sys.path.insert(0, sys.argv[1])
import mcp_server
server = mcp_server.Server(mcp_server.Project(".", None), sys.stdin.buffer, sys.stdout.buffer)
begin, stop, taken, stopped = server.tools.begin, server.tools.stop, threading.Event(), threading.Event()
server.tools.begin = lambda: (taken.set(), stopped.wait(), begin())
server.tools.stop = lambda: (stop(), stopped.set())
server.request(1, "tools/call", {"name": "slop_outline"})
server.waiting.put(None)
threading.Thread(target=server.serve).start()
taken.wait()
server.finish()
print("ended" if server.done.is_set() else "still running")
"""
TESTS = "four\tmain.slop\t\t4\\n\t\t0\n"
FOREVER = """\
fn main()->Unit = {
  let mut i=0
  let mut sum=0
  while i<900000000000 decreases 900000000000-i { sum=(sum*31+i)%1000003
    i=i+1 }
  print_num(sum)
}
"""


def revision(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class Client:
    """A program that talks to the server, one line at a time."""

    def __init__(self, folder, *options, command=None, log=None, **env):
        self.log = log or tempfile.TemporaryFile()
        self.process = subprocess.Popen(command or [sys.executable, str(ROOT / "tools/mcp_server.py"), *options], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=self.log, env={**os.environ, "SLOPC": str(COMPILER), **env})
        self.count, self.buffer = 0, b""

    def write(self, line):
        self.process.stdin.write(line + b"\n")
        self.process.stdin.flush()

    def send(self, method, params=None, id=None):
        self.write(json.dumps({"jsonrpc": "2.0", "method": method, **({} if id is None else {"id": id}), **({} if params is None else {"params": params})}).encode())

    def read(self, limit=60):
        """The next message. Nothing but messages may come out."""
        while b"\n" not in self.buffer:
            if not select.select([self.process.stdout], [], [], limit)[0]:
                raise AssertionError("no answer")
            more = os.read(self.process.stdout.fileno(), 1 << 20)
            if not more:
                assert not self.buffer, self.buffer
                return None
            self.buffer += more
        line, _, self.buffer = self.buffer.partition(b"\n")
        return json.loads(line)

    def ask(self, method, params=None):
        self.count += 1
        self.send(method, params, self.count)
        answer = self.read()
        assert answer["id"] == self.count and answer["jsonrpc"] == "2.0", answer
        return answer.get("result", answer.get("error"))

    def tool(self, name, **arguments):
        return self.ask("tools/call", {"name": "slop_" + name, "arguments": arguments})

    def text(self, name, **arguments):
        result = self.tool(name, **arguments)
        assert not result["isError"] and "structuredContent" not in result, result
        return result["content"][0]["text"]

    def data(self, name, **arguments):
        result = self.tool(name, format="json", **arguments)
        assert not result["isError"], result
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        return result["structuredContent"]

    def problem(self, name, **arguments):
        result = self.tool(name, **arguments)
        assert result["isError"], result
        return result["content"][0]["text"]

    def draft(self, **arguments):
        """The number of the draft that an edit leaves."""
        result = self.data("edit", **arguments)
        assert not result["saved"] and result["draft"], result
        return result["draft"]

    def close(self):
        with self.process:
            self.process.stdin.close()
            code = self.process.wait(60)
        self.log.close()
        return code


class McpTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.effects = built_in.effects(lambda command, input: subprocess.run(command, input=input, capture_output=True, check=False), str(COMPILER), str(ROOT / "std/core.slop"), str(ROOT / "std"))

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.outside = Path(folder.name).resolve()
        self.work = self.outside / "project"
        self.write({"lib/math.slop": MATH, "main.slop": MAIN, "tests.tsv": TESTS})

    def write(self, files, folder=None):
        for name, text in files.items():
            path = (folder or self.work) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def whole(self, name, text):
        """An edit that replaces everything in a file."""
        return {"file": name, "old_text": (self.work / name).read_text(), "new_text": text}

    def snapshot(self):
        return {str(path.relative_to(self.work)): path.read_bytes() for path in sorted(self.work.rglob("*")) if path.is_file()}

    def start(self, *options, **more):
        client = Client(self.work, *options, **more)
        self.addCleanup(client.log.close)
        self.addCleanup(client.process.stdout.close)
        self.addCleanup(client.process.stdin.close)
        self.addCleanup(client.process.wait)
        self.addCleanup(client.process.kill)
        return client

    def git(self, *command):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *command], cwd=self.work, check=True, capture_output=True)

    # The protocol

    def test_a_session(self):
        client = self.start()
        hello = client.ask("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
        self.assertEqual(f"slop {hello['serverInfo']['version']}\n", subprocess.check_output([ROOT / "slop", "--version"], text=True))
        self.assertEqual((hello["protocolVersion"], hello["capabilities"], hello["serverInfo"]["name"]), ("2025-03-26", {"tools": {"listChanged": False}}, "slop"))
        client.send("notifications/initialized")
        self.assertEqual(client.ask("ping"), {})
        self.assertEqual(client.ask("initialize", {"protocolVersion": "1999-01-01"})["protocolVersion"], "2025-11-25")
        tools = {tool["name"]: tool for tool in client.ask("tools/list")["tools"]}
        self.assertEqual(sorted(tools), ["slop_changes", "slop_edit", "slop_focus", "slop_holes", "slop_outline", "slop_receipt", "slop_refs", "slop_rename"])
        for tool in tools.values():
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertLessEqual(set(tool["inputSchema"].get("required", ())), set(tool["inputSchema"]["properties"]))
        self.assertEqual([name for name, tool in tools.items() if tool["annotations"]["readOnlyHint"]], ["slop_outline", "slop_refs", "slop_holes"])
        self.assertEqual(client.close(), 0)
        tools = self.start("--read-only").ask("tools/list")["tools"]
        self.assertEqual([tool["name"] for tool in tools if tool["annotations"]["readOnlyHint"]], ["slop_outline", "slop_refs", "slop_holes", "slop_edit", "slop_rename"])

    def test_what_an_agent_pays_before_its_first_call(self):
        client = self.start()
        told = client.ask("initialize", {})["instructions"]
        tools = [{key: tool[key] for key in ("name", "description", "inputSchema")} for tool in client.ask("tools/list")["tools"]]
        # Every session of every agent reads this, even if it never calls a tool.
        self.assertLess(len(told) + len(json.dumps(tools, separators=(",", ":"))), 3_800)
        for word in ("dry_run", "std.option.map", "slop_changes"):
            self.assertIn(word, told)
        shown = json.dumps(tools)
        for word in ("additionalProperties", "minItems", "maxItems", "minimum", "rare", "format", "strict", "entry"):
            self.assertNotIn(f'"{word}"', shown)
        # What isn't listed works anyway, and a wrong call says so.
        self.assertEqual(client.data("outline", path="main.slop")["files"][0]["file"], "main.slop")
        self.assertIn("It takes base, head, suite, affected, strict, entry, format", client.problem("changes", nope=1))
        self.assertIn("symbols needs 1 to 100 items", client.problem("focus", symbols=[]))
        self.assertIn("line has to be at least 1", client.problem("refs", symbol="main", file="main.slop", line=0))

    def test_messages_that_make_no_sense(self):
        client = self.start()
        for line, id, code in ((b"{", None, -32700), (b"\xff", None, -32700), (b"[" * 100_000, None, -32700), (b"[]", None, -32600), (b"3", None, -32600), (b'{"id":1}', 1, -32600),
                               (b'{"jsonrpc":"2.0","id":null,"method":"ping"}', None, -32600), (b'{"jsonrpc":"2.0","id":true,"method":"ping"}', None, -32600),
                               (b'{"jsonrpc":"2.0","id":"\\ud800","method":"ping"}', None, -32600), (b'{"jsonrpc":"2.0","id":[1],"method":"ping"}', None, -32600),
                               (b'{"jsonrpc":"2.0","id":1e999,"method":"ping"}', None, -32600), (b'{"jsonrpc":"2.0","id":NaN,"method":"ping"}', None, -32700),
                               (b'{"jsonrpc":"2.0","id":2,"method":3}', 2, -32600), (b'{"jsonrpc":"2.0","id":"a","method":"nope"}', "a", -32601),
                               (b'{"jsonrpc":"2.0","id":3,"method":"ping","params":[1]}', 3, -32602), (b'{"jsonrpc":"2.0","id":4,"method":"tools/call"}', 4, -32602),
                               (b'{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"slop_ls"}}', 5, -32602),
                               (b'{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"slop_refs","arguments":[]}}', 6, -32602),
                               (b'"' + b"x" * (17 << 20) + b'"', None, -32600)):
            with self.subTest(line=line[:80]):
                client.write(line)
                answer = client.read()
                self.assertEqual((answer["id"], answer["error"]["code"]), (id, code))
        # Nobody gets an answer to these.
        for line in (b"", b"  ", b'{"jsonrpc":"2.0","method":"nope"}', b'{"jsonrpc":"2.0","method":"ping","params":3}', b'{"jsonrpc":"2.0","id":9,"result":{}}',
                     b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":{}}}', b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":77}}'):
            client.write(line)
        # Older clients can put several messages on one line.
        client.write(b'[{"jsonrpc":"2.0","id":7,"method":"ping"},{"jsonrpc":"2.0","method":"nope"},4]')
        self.assertEqual([client.read().get("id") for _ in range(2)], [7, None])
        # A message can come in pieces, and the last one doesn't need the end of its line.
        for part in (b'{"jsonrpc":"2.0",', b'"id":8,"method":"ping"}\r\n{"jsonrpc":"2.0","id":9,"method":"ping"}'):
            client.process.stdin.write(part)
            client.process.stdin.flush()
            time.sleep(.05)
        client.process.stdin.close()
        self.assertEqual([client.read(), client.read(), client.read()], [{"jsonrpc": "2.0", "id": 8, "result": {}}, {"jsonrpc": "2.0", "id": 9, "result": {}}, None])
        self.assertEqual(client.process.wait(60), 0)

    def test_arguments(self):
        client = self.start()
        for name, arguments, message in (("focus", {}, "the call needs symbols"), ("focus", {"symbols": "main"}, "symbols has to be an array"), ("focus", {"symbols": []}, "symbols needs 1 to 100 items"),
                                         ("focus", {"symbols": [3]}, "symbols[0] has to be a string"), ("outline", {"effects": 1}, "effects has to be a boolean"),
                                         ("refs", {"symbol": "main", "line": True}, "line has to be an integer"), ("refs", {"symbol": "main", "line": 0, "file": "main.slop"}, "line has to be at least 1"),
                                         ("refs", {"symbol": "main", "line": 1}, "a line needs a file"), ("refs", {"symbol": "\ud800"}, "symbol isn't valid Unicode"),
                                         ("rename", {"symbol": "pick", "new_name": "x\0y"}, "new_name can't contain a zero byte"), ("changes", {"base": "HEAD\0"}, "base can't contain a zero byte"),
                                         ("edit", {"edits": [{"file": "a\0b.slop", "code": ""}]}, "edits[0].file can't contain a zero byte"),
                                         ("outline", {"format": "xml"}, "format has to be one of text, json"), ("outline", {"root": "/"}, "the call has no root. It takes path, find, effects, format"),
                                         ("receipt", {"file": "main.slop", "skip": ["types"]}, "skip[0] has to be one of proof, tests, inputs"),
                                         ("edit", {"edits": [{"file": "main.slop", "mode": 1}]}, "edits[0] has no mode. It takes file, symbol, code, old_text, new_text"),
                                         ("rename", {"symbol": "pick", "new_name": "x", "line": 3}, "a position needs file, line and column")):
            with self.subTest(name=name, arguments=arguments):
                self.assertEqual(client.problem(name, **arguments), message)
        # A name never turns into an option of a command.
        self.assertIn("--json", client.problem("rename", symbol="pick", new_name="--json", file="main.slop"))
        self.assertEqual(client.problem("changes", base="--strict"), "--strict is not a Git revision")
        result = client.tool("focus", symbols=["nope"], format="json")
        self.assertEqual(result["structuredContent"]["error"], "unknown_name")

    # Reading

    def test_outline(self):
        self.write({"broken.slop": "fn main( = 3\n"})
        client = self.start()
        self.assertEqual(client.text("outline").splitlines(), [
            "Only declared effects are shown. Pass effects to infer the others.", "",
            f"broken.slop (revision {revision('fn main( = 3' + chr(10))}): line 1: expected a name here, found =", "  > 1 | fn main( = 3", f"lib/math.slop (revision {revision(MATH)})", "  2: pub fn double(x:usize)->usize",
            "      requires x<100", "      ensures out==x+x", "  6: pub fn first[T](a b:T)->T", f"main.slop (revision {revision(MAIN)})", "  2: type Reply = Yes(usize) | No",
            "  3: fn pick(r:Reply)->usize", "  7: fn main()->Unit"])
        # One file also gets the effects that nobody wrote down.
        self.assertIn("  7: fn main()->Unit  can use io", client.text("outline", path="main.slop"))
        rows = client.data("outline", path="lib")["files"]
        self.assertEqual([(row["name"], row["public"], row["contract"]) for row in rows[0]["declarations"]], [("double", True, ["requires x<100", "ensures out==x+x"]), ("first", True, [])])
        self.assertIn("pub type Option[T]", client.text("outline", path="std/option.slop"))
        self.assertEqual(client.text("outline", path="broken.slop").count("\n"), 1)
        # Nothing says what a generic function can do if nothing calls it.
        self.assertIn("  6: pub fn first[T](a b:T)->T  effects not known, because nothing here calls it", client.text("outline", path="lib/math.slop"))
        self.assertIn("std/option.slop", client.text("outline", path="std"))
        self.assertEqual(client.text("outline", path="lib"), client.text("outline", path="lib/"))
        for path, message in (("nowhere", "there is no folder nowhere"), ("gone.slop", "there is no file gone.slop"), ("tests.tsv", "tests.tsv is not a Slop file or a folder")):
            self.assertEqual(client.problem("outline", path=path), message)
        (self.work / "empty").mkdir()
        self.assertEqual(client.text("outline", path="empty"), "There are no Slop files in empty.")

    def test_a_search(self):
        self.write({"lib/words.slop": "// Cut a line into words.\npub fn cut(line:Bytes)->usize = line.len\nfn private_words()->usize = 1\npub fn words()->usize = 2\npub type Word = {text:Bytes}\n"})
        client = self.start("--std-root", str(ROOT / "std"))
        # The best name comes first, and a comment or a path counts too. An s at the end doesn't matter.
        rows = client.data("outline", find="words", path="lib")["files"]
        self.assertEqual([(row["file"], [one["name"] for one in row["declarations"]]) for row in rows], [("lib/words.slop", ["words", "Word", "private_words", "cut"])])
        self.assertEqual(client.text("outline", find="How to cut lines", path="lib").splitlines(), ["lib/words.slop", "  2: pub fn cut(line:Bytes)->usize", "Only declared effects are shown. Pass effects to infer the others."])
        # The library and the language count unless a path says otherwise. What's private in the library is no use to anybody.
        text = client.text("outline", find="regex pattern")
        self.assertIn("\n  regex_compile(Bytes,Bool)->Pattern !{alloc}", text)
        self.assertRegex("\n" + text, r"\nstd/regex\.slop\n(  .*\n)*  \d+: pub fn pattern\(source:Bytes,fold:Bool\)->Result\[Pattern,Bytes\] !\{alloc\}")
        self.assertNotIn("Part", client.text("outline", find="regex part"))
        self.assertIn("regex_compile", client.text("outline", find="regex", path="std"))
        self.assertNotIn("regex_compile", client.text("outline", find="regex", path="std/regex.slop"))
        self.assertIn("pub fn is_some", client.text("outline", find="is_some"))
        # A project can contain the library. Then it isn't listed twice.
        own = self.start("--std-root", str(ROOT / "std"), "--root", str(ROOT))
        self.assertEqual(own.text("outline", find="is_some", path="std").count("pub fn is_some"), 1)
        # If nothing has all words, some of them are better than nothing.
        self.assertTrue(client.text("outline", find="cut nonsense", path="lib").startswith("Nothing has all of these words. These have some of them:\nlib/words.slop\n  2: pub fn cut"))
        found = client.data("outline", find="cut the nonsense", path="lib")
        self.assertEqual((found["words"], found["matched"], found["more"], found["unread"]), (["cut", "nonsense"], 1, 0, []))
        self.assertEqual(client.text("outline", find="nonsense gibberish"), "Nothing has nonsense or gibberish in its name, signature, comment or path.")
        self.assertEqual(client.text("outline", find="nonsense", path="lib"), "Nothing here has nonsense in its name, signature, comment or path.")
        self.assertEqual(client.text("outline", find="alias", path="lib"), "Nothing here has alias in its name, signature, comment or path.")
        self.assertLess(len(client.text("outline", find="x" * 600)), 200)
        self.assertEqual(client.problem("outline", find=" + "), "find needs a word")
        for find in ("a b " * 11, "x" * 601):
            self.assertEqual(client.problem("outline", find=find), "find takes up to 20 words and 600 characters")
        self.write({"many.slop": "".join(f"fn thing{number}()->usize = {number}\n" for number in range(25)) + "fn thing()->usize = 0\n"})
        text = client.text("outline", find="thing", path="many.slop")
        self.assertEqual((text.count("->usize"), text.splitlines()[-2]), (20, "and 6 more. Add a word to see fewer."))
        self.assertIn("fn thing()->usize", text)
        self.assertEqual(client.data("outline", find="thing", path="many.slop")["more"], 6)

    def test_the_order_of_a_search(self):
        noise = "".join(f"// This one can print an error.\nfn odd{index}()->usize = 1\nfn start{index}()->usize = 1\n" for index in range(12))
        self.write({"noise.slop": noise + "fn start()->usize = 1\ntype Line = {print:usize}\npub fn report_error()->usize = 1\n"})
        client = self.start("--std-root", str(ROOT / "std"))
        # A name that's exactly the question comes first, also if it has a small word.
        for find, name in (("starts with", "starts_with"), ("print line", "print_line"), ("number to text", "number_text"), ("join_bytes", "join_bytes"), ("word map", "word_map")):
            self.assertEqual(client.text("outline", find=find).removeprefix("Not all of these have every word:\n").splitlines()[:2], ["Built into the language", "  " + f"{built_in.signatures()[name]} !{{{','.join(self.effects[name])}}}"], find)
        # Two words in a comment don't hide a good name.
        text = client.text("outline", find="print error")
        self.assertTrue(text.startswith("Not all of these have every word:\n"), text)
        self.assertIn("fn report_error", text)
        # The whole project is the default, however somebody asks for it.
        self.assertEqual(client.text("outline", find="print_line", path="."), client.text("outline", find="print_line"))
        # std/core.slop has the code of eight functions of the language, but nobody can import it.
        self.assertNotIn("core.slop", client.text("outline", find="ascii_eq"))
        self.assertIn("\n  10: pub fn ascii_eq", client.text("outline", find="ascii_eq", path="std/core.slop"))
        self.assertIn("ascii_eq: built into the language, so it needs no import", client.text("focus", symbols=["ascii_eq"]))

    def test_what_a_search_leaves_out(self):
        self.write({"bad.slop": "pub fn parse_order()->usize = 1\nfn total()->usize = (1\n", "long.slop": f"type Wide = {{{','.join(f'field{index}:usize' for index in range(90))}}}\n",
                    "sure.slop": "fn sure(n:usize)->usize\n  requires n>0\n= n\nfn talk()->Unit = print_line(\"\")\ntype Small = One | Two\n"})
        client = self.start()
        # A file with a mistake can have what somebody is looking for.
        text = client.text("outline", find="parse_order")
        self.assertRegex(text, r"^Not searched: bad\.slop \(line 3: .*\)\.\nNothing has all of these words\. These have some of them:\n")
        self.assertRegex(client.text("outline", find="parse_order", path="bad.slop"), r"^Nothing here has parse or order in its name, signature, comment or path\.\nNot searched: bad\.slop \(line 3: .*\)\.$")
        self.assertEqual([row["file"] for row in client.data("outline", find="parse_order")["unread"]], ["bad.slop"])
        self.assertNotIn("Not searched", client.text("outline", find="sure"))
        text = client.text("outline", find="wide")
        self.assertTrue("field40:usize" in text and "field50:usize" not in text and " ..." in text, text)
        # A contract is only worth a hint, and effects are inferred for whoever asks.
        self.assertIn("  1: fn sure(n:usize)->usize  has a contract\n", client.text("outline", find="sure"))
        self.assertEqual(client.data("outline", find="sure")["files"][0]["declarations"][0]["contract"], ["requires n>0"])
        self.assertEqual(client.text("outline", find="talk", effects=True), "sure.slop\n  4: fn talk()->Unit  can use io")
        self.write({"lost.slop": "use lib.gone.{x}\nfn talkative()->Unit = ()\n"})
        self.assertRegex(client.text("outline", find="talk", effects=True), r"^sure\.slop\n  4: fn talk\(\)->Unit  can use io\nlost\.slop\n  The effects aren't known: (.*\n)+  2: fn talkative\(\)->Unit$")
        # The line of a type says everything about it, so an edit can replace it. A line that's cut doesn't.
        client.ask("initialize", {})
        self.assertIn("5: type Small = One | Two", client.text("outline", find="small"))
        self.assertIn("Saved sure.slop", client.text("edit", edits=[{"code": "type Small = One | Two | Three"}]))
        client.text("outline", find="wide")
        self.assertIn("you haven't seen the current version of Wide", client.text("edit", edits=[{"code": "type Wide = {a:usize}"}]))

    def test_functions_of_the_language(self):
        """No file declares them, but an agent wants to know what they take."""
        client = self.start()
        self.assertEqual(client.text("focus", symbols=["regex_test", "vec_push", "print_view"]), "Built into the language:\n  regex_test(Pattern,Bytes)->Bool !{}\n  vec_push(mut ByteVec,u8)->Unit !{alloc,state}\n  print_view(ByteView)->Unit !{io}")
        text = client.text("focus", symbols=["argc", "pick", "nope"], context=False)
        self.assertIn("\nfn pick(r:Reply)->usize", text)
        self.assertIn("\nBuilt into the language:\n  argc()->usize !{args}\n\nnope: nothing in this project", text)
        self.assertEqual(client.data("focus", symbols=["argc"])["built_in"], [{"name": "argc", "signature": "argc()->usize !{args}"}])
        self.assertIn("\n\nargc, print_num: built into the language, and no tool lists what uses that", client.text("focus", symbols=["argc", "print_num"], callers=True))
        # A function of the project comes first.
        self.write({"own.slop": "fn own()->usize = 1\n"})
        self.assertNotIn("Built", client.text("focus", symbols=["own"]))
        # The compiler agrees with the list, and knows the effects of each.
        known = built_in.signatures()
        self.assertEqual(self.effects.keys(), known.keys())
        table = re.findall(r'\b(?:service|native)\([\w+]*,"[^"]*","[^"]*","([^"]*)"\)', (ROOT / "compiler/compile.slop").read_text())
        self.assertEqual({name for names in table for name in names.split()}, known.keys() - built_in.FOLDS.keys())
        folds = re.search(r"fn parallel_fold.*?\n\n", source := (ROOT / "compiler/parallel.slop").read_text(), re.S)[0] + re.search(r"fn chunk_fold.*", source)[0]
        self.assertEqual(set(re.findall(r'"(\w+)"', folds)), set(built_in.FOLDS))
        for name in ("regex_error", "contains", "print_num", "word_get", "map_put", *built_in.FOLDS):
            said = subprocess.run([COMPILER, "--focus", name, "--file", self.work / "own.slop"], capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(said.replace("self:", "").replace("integer", "usize"), known[name])
        # If the compiler fails once, the next answer has the effects again.
        flaky = self.work.parent / "flaky"
        flaky.write_text(f'#!/bin/sh\ncase "$*" in *--symbols*) [ -e "$0.ran" ] || {{ : > "$0.ran"; exit 1; }};; esac\nexec "{COMPILER}" "$@"\n')
        flaky.chmod(0o755)
        client = self.start("--std-root", str(ROOT / "std"), SLOPC=str(flaky))
        self.assertEqual([client.text("outline", find="read_file", path="std").splitlines()[1] for _ in range(2)], ["  read_file(Bytes)->Bytes", "  read_file(Bytes)->Bytes !{io,fs,alloc}"])

    def test_a_long_outline_gets_shorter(self):
        def many(count, size, public=True):
            for index in range(count):
                self.write({f"many/m{index}.slop": "".join(f"{'pub ' * (public or each % 2)}fn {'long_name_' * 3}{each}(x:usize)->usize = x\n" for each in range(size))})
        client = self.start()
        many(4, 100, False)
        text = client.text("outline")
        self.assertIn("Contracts and private functions are left out, and only declared effects are shown.", text)
        self.assertNotIn("name_0(", text)
        many(4, 100)
        self.assertIn("\n  long_name_long_name_long_name_0, long_name_", client.text("outline"))
        many(400, 3)
        self.assertIn("\nmany/m399.slop: 3 declarations", client.text("outline"))
        many(1000, 1)
        self.assertIn("\nmany: 1,000 files with 1,000 declarations", client.text("outline"))
        self.write({"big.slop": "fn main()->Unit = {\n" + "  print_num(1)\n" * 5000 + "}\n"})
        cut = client.text("focus", symbols=["main"], file="big.slop")
        self.assertLess(len(cut), 31_000)
        self.assertRegex(cut, r"\n\nThis is only the start\. [\d,]+ more lines didn't fit\. Ask for less at once\.$")

    def small_library(self):
        """Slop's own library grows, so a new name in it could be close to one that a test gets wrong on purpose."""
        self.write({"core.slop": "", "option.slop": "pub type Option[T] = Some(T) | None\npub fn map(x:usize)->usize = x\n"}, self.outside / "std")
        return "--std-root", str(self.outside / "std")

    def test_focus(self):
        client = self.start(*self.small_library())
        text = client.text("focus", symbols=["double", "pick", "doubel"], callers=True)
        self.assertEqual(text.splitlines(), [
            f"lib/math.slop:1-5 (revision {revision(MATH)})", *MATH.splitlines()[:5], "Used by:", "  main.slop:7:4: main calls it at 8:37", "",
            f"main.slop:3-6 (revision {revision(MAIN)})", *MAIN.splitlines()[2:6], "Used by:", "  main.slop:7:4: main calls it at 8:28", "",
            "What these use:", "main.slop", "  2: type Reply = Yes(usize) | No", "Also in lib/math.slop:", "  first", "Also in main.slop:", "  use lib.math.{double}", "",
            "doubel: nothing in this project or the standard library declares doubel. Did you mean double?"])
        found, = client.data("focus", symbols=["pick", "pick"], suite="tests.tsv")["symbols"]
        self.assertEqual((found["file"], found["line"], found["end_line"], found["source"]), ("main.slop", 3, 6, "\n".join(MAIN.splitlines()[2:6])))
        self.assertEqual([(row["line"], row["text"], row["branch"]) for row in found["untested"]], [(5, "No", "arm")])
        self.assertEqual([(row["name"], row["file"], row["signature"]) for row in found["context"]], [("Reply", "main.slop", "type Reply = Yes(usize) | No")])
        self.write({"tests.tsv": TESTS + "bad\tmain.slop\t\t5\\n\t\t0\n"})
        text = client.text("focus", symbols=["pick"], suite="tests.tsv")
        self.assertIn("No test reaches:\n  5:3 No (never matched)", text)
        self.assertIn("tests.tsv: these tests don't pass, so they may reach more: bad", text)
        self.assertIn("std/option.slop:", client.text("focus", symbols=["Option"]))
        self.assertIn("type Reply", client.text("focus", symbols=["No"]))
        # The source is there even if the rest isn't.
        self.write({"lost.slop": "use lib.gone.{x}\nfn lost()->usize = x()\n"})
        text = client.text("focus", symbols=["lost"])
        self.assertIn("fn lost()->usize = x()", text)
        self.assertIn("lost: nobody knows what it uses. lost.slop:1:5: cannot find lib.gone. Check the --root of slop mcp", text)
        self.assertNotIn("nobody knows", client.text("focus", symbols=["lost"], context=False))

    def test_a_session_shows_what_code_uses_once(self):
        client = self.start()
        double = "lib/math.slop\n  2: pub fn double(x:usize)->usize\n      requires x<100\n      ensures out==x+x"
        text = client.text("focus", symbols=["main"])
        self.assertIn(double, text)
        self.assertIn("\nAlso in main.slop:\n  use lib.math.{double}", text)
        self.assertTrue(client.text("focus", symbols=["main"]).endswith("\n\nAlso uses pick, Reply, double, with signatures as shown before."))
        text = client.text("focus", symbols=["main"], include_seen=True)
        self.assertIn(double, text)
        self.assertIn("\nAlso in main.slop:\n  use lib.math.{double}", text)
        # Objects are for programs, which can't look back.
        self.assertEqual(len(client.data("focus", symbols=["main"])["symbols"][0]["context"]), 3)
        # An edit elsewhere in the file doesn't matter. Another contract does.
        self.write({"lib/math.slop": MATH.replace("=> a", "=> b") + "fn more()->usize = 1\n"})
        self.assertIn("as shown before", client.text("focus", symbols=["main"]))
        self.write({"lib/math.slop": MATH.replace("x<100", "x<99")})
        text = client.text("focus", symbols=["main"])
        self.assertIn(double.replace("100", "99"), text)
        self.assertIn("Also uses pick, Reply, with signatures as shown before.", text)
        # What was asked for is always there. A new session starts from nothing.
        self.assertIn("type Reply = Yes(usize) | No", client.text("focus", symbols=["Reply"]))
        client.ask("initialize")
        self.assertIn(double.replace("100", "99"), client.text("focus", symbols=["main"]))
        # An outline shows signatures too, unless it's too long for that.
        client.ask("initialize")
        client.text("outline", path="lib")
        text = client.text("focus", symbols=["main"])
        self.assertIn("Also uses double, with signatures as shown before.", text)
        self.assertIn("  2: type Reply = Yes(usize) | No", text)
        # An answer that nobody got doesn't count.
        client.ask("initialize")
        client.data("outline")
        self.write({"big.slop": "use lib.math.{double}\nfn big()->Unit = {\n" + "  print_num(double(1))\n" * 5000 + "}\n"})
        self.assertIn("This is only the start.", client.text("focus", symbols=["big"]))
        self.assertIn(double.replace("100", "99"), client.text("focus", symbols=["main"]))

    def test_names_with_a_path(self):
        self.write({"app/math.slop": "pub fn double(x:usize)->usize = x\npub type Reply = Yes | Maybe\n", "app/deep/tool.slop": "fn tool(size:usize)->usize = size\nfn main()->Unit = print_num(tool(1))\n"})
        client = self.start(*self.small_library())
        for name in ("lib.math.double", "lib/math.slop.double", "lib/math.slop:double", "lib.math.slop.double"):
            self.assertTrue(client.text("focus", symbols=[name]).startswith("lib/math.slop:1-5 "), name)
        for name, file in (("tool.slop.tool", "app/deep/tool.slop"), ("deep.tool.tool", "app/deep/tool.slop"), ("app.math.Reply", "app/math.slop"), ("app.math.Reply.Maybe", "app/math.slop"),
                           ("std.option.map", "std/option.slop"), ("option.slop.map", "std/option.slop")):
            self.assertTrue(client.text("focus", symbols=[name]).startswith(file + ":"), name)
        text = client.text("focus", symbols=["math.double"])
        self.assertIn("lib/math.slop:1-5 ", text)
        self.assertIn("app/math.slop:1-1 ", text)
        # The other tools take the same names, and the end of a path does for a file too.
        self.assertIn("app/math.slop:1:8: function double", client.text("refs", symbol="app.math.double"))
        self.assertIn("app/deep/tool.slop:1:9: parameter tool.size", client.text("refs", symbol="tool.slop.tool.size"))
        self.assertIn("Would rename function double to twice", client.text("rename", symbol="app.math.double", new_name="twice", dry_run=True))
        self.assertIn("fn tool", client.text("outline", path="deep/tool.slop"))
        self.assertIn("app/deep/tool.slop", client.text("outline", path="deep"))
        self.assertIn("fn tool", client.text("focus", symbols=["tool"], file="tool.slop"))
        self.assertEqual(client.problem("outline", path="math.slop"), "2 files end with math.slop:\n  app/math.slop\n  lib/math.slop")
        for name, message in (("app.math.treble", "nothing in app/math.slop declares treble"), ("other.math.double", "nothing with a path like that declares double. double is in app/math.slop and lib/math.slop"),
                              ("math.slop.pick", "nothing in app/math.slop or lib/math.slop declares pick. pick is in main.slop"), ("Reply.Perhaps", "Reply has no Perhaps. It has Yes, "),
                              ("Vec", "Vec is built into the language, so no file declares it"), ("match", "match is a keyword"),
                              ("nofile.pick", "nothing in this project or the standard library declares nofile. pick is in main.slop"), ("no.file.main", "nothing with a path like that declares main. main is in main.slop"),
                              ("..", "nothing with a path like that declares ")):
            self.assertIn(message, client.problem("focus", symbols=[name]))
        for name, file, message in (("math.double", "main.slop", "nothing in main.slop declares double. double is in app/math.slop and lib/math.slop"), ("half", "main.slop", "nothing in main.slop declares half")):
            self.assertIn(message, client.problem("focus", symbols=[name], file=file))
        # A path and a file together mean the same as each alone.
        self.assertIn("app/math.slop:1:8: function double", client.text("refs", symbol="app.math.double", file="app/math.slop"))
        self.assertIn("app/math.slop:1:8: function double", client.text("refs", symbol="math.double", file="app/math.slop"))
        self.assertIn("Would rename function double to twice", client.text("rename", symbol="app.math.double", new_name="twice", file="app/math.slop", dry_run=True))
        # A function can have the name of a file, and a file can have a dot in its name.
        self.write({"run.slop": "pub fn split(x:usize)->usize = x\nfn broken( = 1\n", "tool2.slop": "fn run()->usize = 1\nfn main()->Unit = print_num(run())\n", "x.y.slop": "fn odd()->usize = 1\nfn main()->Unit = print_num(odd())\n"})
        self.assertIn("run.slop may declare it, but it can't be read: line 2: expected a name here, found =", client.problem("focus", symbols=["run.split"]))
        self.assertIn("x.y.slop:1-1", client.text("focus", symbols=["x.y.slop:odd"]))
        self.assertEqual(client.problem("focus", symbols=["one", "app.math.two"]).splitlines(), ["nothing in this project or the standard library declares one", "nothing in app/math.slop declares two"])
        self.assertIn("Did you mean app/deep/tool.slop?", client.problem("edit", edits=[{"file": "tool.slop", "code": "fn other()->usize = 1"}]))

    def test_what_else_is_in_the_file(self):
        """An agent gets the names of the declarations near the one it asked for, once in a session."""
        begin = f"use lib.math.{{double,\n  first}}\n// {', '.join(['alpha', 'beta', 'gamma'] * 12)}\n"
        self.write({"far.slop": "use std.option.{Option}\n" + begin + "".join(f"fn f{index}(x:usize)->usize = x\n" for index in range(130)) + "fn main()->Unit = { let n=double(1) }\n"})
        client = self.start()

        def nearby(name, **more):
            return client.text("focus", symbols=[name], **more).partition("Also in far.slop:\n")[2].splitlines()

        def listed(*indexes):
            return "  " + ", ".join(f"f{index}" for index in indexes)
        # A function that needs no import still gets the last one, because a new one can go there.
        imports = ["  use lib.math.{double,", "    first}", "  and 1 more use line"]
        self.assertEqual(nearby("f55"), [*imports, listed(*range(5, 55), *range(56, 105)) + " and 30 more"])
        self.assertEqual(nearby("f57"), [listed(105, 106) + " and 30 more"])
        self.assertNotIn("Also in", client.text("focus", symbols=["f57"]))
        self.assertEqual(nearby("f1", include_seen=True), [*imports, listed(0, *range(2, 100)) + " and 30 more"])
        self.assertEqual(nearby("f129", include_seen=True), [*imports, listed(*range(31, 129)) + " and 31 more"])
        # Several functions share the names.
        text = client.text("focus", symbols=["f3", "f120"], include_seen=True)
        self.assertIn(listed(*range(3), *range(4, 47)) + ", " + listed(*range(78, 120), *range(121, 130)).strip(), text)
        found, = client.data("focus", symbols=["main"], file="far.slop")["symbols"]
        self.assertEqual((found["imports"], [row["name"] for row in found["nearby"]]), (["use lib.math.{double,\n  first}"], [f"f{index}" for index in range(120, 130)]))
        self.assertNotIn("Also in", client.text("focus", symbols=["f28"], context=False))
        # Generated copies are listed, not repeated.
        self.write({"copy.slop": "fn f3(x:usize)->usize = x\n"})
        text = client.text("focus", symbols=["f3"])
        self.assertEqual(text.count("fn f3("), 1)
        self.assertRegex(text, r"\nfar\.slop:8-8 \(revision \w+\) is a copy of copy\.slop:1\.")

    def test_copies(self):
        """The same text can call other functions, and other code can use it."""
        self.write({"a.slop": "pub fn limit()->usize = 1\npub fn helper()->usize = limit()+1\n", "b.slop": "pub fn limit()->usize = 1\npub fn helper()->usize = limit()+2\n",
                    "c.slop": "use d.{limit}\npub fn helper()->usize = limit()+1\n", "d.slop": "pub fn limit()->usize = 7\n", "main2.slop": "use c.{helper}\nfn main()->Unit = print_num(helper())\n"})
        client = self.start()
        text = client.text("focus", symbols=["helper"], callers=True)
        self.assertRegex(text, r"\nc\.slop:2-2 \(revision \w+\) is a copy of a\.slop:2\.\nUsed by:\n  main2\.slop:2:4: main calls it at 2:29\n")
        self.assertIn("\nd.slop\n  1: pub fn limit()->usize\n", text)
        self.assertEqual([[one["file"] for one in row["context"]] for row in client.data("focus", symbols=["helper"])["symbols"]], [["a.slop"], ["b.slop"], ["d.slop"]])
        self.assertIn("Also uses limit (a.slop), limit (b.slop), limit (d.slop), with signatures as shown before.", client.text("focus", symbols=["helper"]))
        # What a build puts together comes last.
        self.write({"build/all.slop": "pub fn single()->usize = 1\n", "src/one.slop": "pub fn single()->usize = 1\n"})
        self.assertRegex(client.text("focus", symbols=["single"]), r"\Asrc/one\.slop:1-1 [^\n]*\npub fn single\(\)->usize = 1\n(.*\n)*build/all\.slop:1-1 \(revision \w+\) is a copy of src/one\.slop:1\.")
        self.write({f"many/m{index}.slop": f"fn many()->usize = {index}\n" for index in range(10)})
        self.assertIn("many: 2 more declarations have this name, in many/m8.slop and many/m9.slop. Pass file to choose one", client.text("focus", symbols=["many"]))

    def test_two_libraries(self):
        """A project can have a std folder of its own that isn't the library in use."""
        self.write({"std/option.slop": "pub type Option[T] = Extra | None | Some(T)\n", "opt.slop": "use std.option.{Option}\nfn go(o:Option[usize])->Option[usize] = o\nfn main()->Unit = ()\n"})
        client, library = self.start(), str(ROOT / "std") + "/"
        text = client.text("focus", symbols=["go", "std.option.Option"])
        self.assertIn("pub type Option[T] = Extra | None | Some(T)", text)
        self.assertIn(f"What these use:\n{library}option.slop\n  1: pub type Option[T] = None | Some(T)", text)
        self.assertIn("None | Some(T)", client.text("focus", symbols=["Option"], file=library + "option.slop"))
        self.assertIn(f"{library}option.slop:1:10: union Option", client.text("refs", symbol="Option", file=library + "option.slop"))

    def test_use_lines_that_change(self):
        names = [f"name_{index}" for index in range(100)]
        self.write({"wide.slop": "".join(f"pub fn {name}()->usize = 1\n" for name in names), "a.slop": f"use wide.{{{','.join(names)}}}\nuse lib.math.{{double}}\nfn a()->usize = double(1)\nfn b()->usize = name_3()+name_7()\n"})
        client = self.start()
        self.assertIn("  use lib.math.{double}\n  and 1 more use line\n", client.text("focus", symbols=["a"]))
        self.assertIn("  use wide.{name_3,name_7 ...} is cut here, because it has 100 names. Read it in the file before you change it\n", client.text("focus", symbols=["b"]))
        self.write({"a.slop": "use lib.math.{double,first}\nfn a()->usize = 1\n"})
        text = client.text("focus", symbols=["a"])
        self.assertIn("  use lib.math.{double,first}\n  This line was shown before, but it's gone or different now: use lib.math.{double}", text)
        self.assertNotIn("Also", client.text("focus", symbols=["a"]))
        # Nobody can compare a line that was cut.
        self.write({"a.slop": f"use wide.{{{','.join(names)}}}\nfn b()->usize = name_3()\nfn c()->usize = name_4()\n"})
        self.assertIn("  use wide.{name_3 ...} is cut here", client.text("focus", symbols=["b"]))
        self.assertIn("  use wide.{name_4 ...} is cut here", text := client.text("focus", symbols=["c"]))
        self.assertNotIn("gone", text)
        self.assertNotIn("use wide", client.text("focus", symbols=["b"]))

    def test_names_from_a_file(self):
        client = self.start("--std-root", str(ROOT / "std"))
        # Nobody can import what's private in the library.
        text = client.text("focus", symbols=["std.map.put"])
        self.assertRegex(text, r"\nAlso in std/map\.slop:\n(.*\n)*  .*\bclear, .*\blookup\b")
        for name in ("relink", "locate", "insert"):
            self.assertNotRegex(text.partition("Also in std/map.slop")[2], rf"\b{name}\b")
        # Whoever has seen a signature hears about it when it's different, and a name isn't one.
        self.write({"a.slop": "fn helper(x:usize)->usize = x\nfn one()->usize = helper(1)\nfn two()->usize = 2\n"})
        self.assertIn("1: fn helper(x:usize)->usize", client.text("focus", symbols=["one"]))
        self.assertNotIn("helper", client.text("focus", symbols=["two"]))
        self.write({"a.slop": "fn helper(x y:usize)->usize = x\nfn one()->usize = helper(1,2)\nfn two()->usize = 2\n"})
        self.assertTrue((text := client.text("focus", symbols=["two"])).endswith("\n\nAlso in a.slop:\n  1: fn helper(x y:usize)->usize"), text)
        self.assertNotIn("helper", client.text("focus", symbols=["two"]))

    def test_a_part_of_a_long_function(self):
        body = [f"  let v{index}={index}" for index in range(60)]
        self.write({"long.slop": "// Long.\nfn long(x:usize)\n  ->usize = {\n" + "\n".join(body) + "\n  v20+v41+x\n}\nfn main()->Unit = print_num(long(1))\n"})
        client = self.start()
        text = client.text("focus", symbols=["long"], around="V20", context=False)
        self.assertEqual(text.splitlines(), [text.splitlines()[0], "// Long.", "fn long(x:usize)", "  ->usize = {", "... 15 lines ...", *body[15:26], "... 29 lines ...", *body[55:], "  v20+v41+x", "}"])
        self.assertRegex(text, r"^long\.slop:1-65 \(revision \w+\), in part\n")
        self.assertIn("\n... 61 lines ...\n}\nNo line of the body has nothing.", client.text("focus", symbols=["long"], around="nothing", context=False))
        # Nobody can replace what they've only seen in part.
        code = [{"code": "fn long(x:usize)->usize = x"}]
        self.assertIn("you haven't seen the current version of long", client.text("edit", edits=code))
        client.ask("initialize", {})
        self.assertIn("let v41=41", client.data("focus", symbols=["long"], around="v20")["symbols"][0]["source"])
        self.assertIn("Saved long.slop", client.text("edit", edits=code))
        # That's also true for a copy of what they've seen in part.
        self.write({"copy.slop": (self.work / "long.slop").read_text(), "a.slop": MAIN})
        long = "fn long(x:usize)->usize = {\n" + "\n".join(body) + "\n  x\n}\n"
        self.write({"one.slop": long, "two.slop": long})
        client.ask("initialize", {})
        self.assertRegex(client.text("focus", symbols=["long"], around="v20"), r"\ntwo\.slop:1-63 \(revision \w+\) is a copy of one\.slop:1\.")
        for name in ("one.slop", "two.slop"):
            self.assertIn("you haven't seen the current version of long", client.text("edit", edits=[{"file": name, **code[0]}]))
        self.assertNotIn("part", client.data("focus", symbols=["long"], around="v20")["symbols"][0])
        # The body can start next to the signature.
        self.write({"one.slop": long.replace("= {", "= if argc()==7 then 1 else {")})
        text = client.text("focus", symbols=["one.long"], around="argc", context=False)
        self.assertEqual(text.splitlines()[1:], ["fn long(x:usize)->usize = if argc()==7 then 1 else {", *body[:5], "... 56 lines ...", "}"])
        self.assertIn("No line of the body has Usize.", client.text("focus", symbols=["one.long"], around="Usize", context=False))
        # A short function is shown in full, and so is one with the word all over it.
        self.assertIn("No => 0", client.text("focus", symbols=["pick"], around="Yes"))
        self.write({"long.slop": "fn long()->usize = {\n" + "\n".join(body) + "\n  v20\n}\n"})
        self.assertNotIn("...", client.text("focus", symbols=["long"], around="let", context=False))

    def test_what_tests_reach(self):
        self.write({"sub/lib.slop": "pub fn a(x:usize)->usize = if x>5 then 1 else x\npub fn b(x:usize)->usize = x\npub fn c()->usize = 1\n",
                    "sub/app.slop": "use lib.{a,b}\nfn main()->Unit = print_num(a(2)+b(1))\n", "sub.tsv": "one\tsub/app.slop\t\t3\\n\t\t0\ntwo\tmain.slop\t\t4\\n\t\t0\nbroken\tgone.slop\t\t\t\t0\n", "gone.slop": "use nowhere.{x}\nfn main()->Unit = x()\n"})
        client = self.start()
        # The imports of these programs start in their own folder.
        text = client.text("focus", symbols=["a", "b", "c"], suite="sub.tsv")
        self.assertEqual([line for line in text.splitlines() if "each" in line or "never" in line], ["No test reaches:", "  1:28 if x>5 (never true)", "The tests reach all of its branches.", "No test reaches:", "  3:5 fn c (never called)",
                                                                                                         "sub.tsv: nobody knows what broken would reach. gone.slop:1:5: cannot find nowhere. Check the --root of slop mcp"])
        # Each program starts in its own folder, and those that don't use these files don't matter.
        rows = client.data("focus", symbols=["a", "pick"], suite="sub.tsv")["symbols"]
        self.assertEqual([(row["name"], [(one["line"], one["text"]) for one in row["untested"]]) for row in rows], [("a", [(1, "if x>5")]), ("pick", [(5, "No")])])
        self.assertIn("No program of the suite uses this file.", client.text("focus", symbols=["a"], suite="tests.tsv"))
        # A program that can't be read may use the file too.
        self.write({"cut.slop": "use sub.lib.{a}\nfn main()->Unit = print_num(a(1)\n", "cut.tsv": "cut\tcut.slop\t\t1\\n\t\t0\n"})
        text = client.text("focus", symbols=["a"], suite="cut.tsv")
        self.assertIn("No other program of the suite uses this file.", text)
        self.assertIn("cut.tsv: nobody knows what cut would reach. cut.slop:", text)
        # Contracts don't run.
        self.write({"claim.slop": "pub fn small(x:usize)->Bool = x<9\n", "claims.slop": "use claim.{small}\nfn one(x:usize)->usize\n  requires small(x)\n= x\nfn main()->Unit = print_num(one(1))\n", "claims.tsv": "one\tclaims.slop\t\t1\\n\t\t0\n"})
        self.assertIn("Coverage doesn't count this. No call in a program of the suite leads here.", client.text("focus", symbols=["small"], suite="claims.tsv"))
        self.write({"opt.slop": "use std.option.{Option,unwrap_or}\nfn main()->Unit = print_num(unwrap_or(Some(1),2))\n", "opt.tsv": "opt\topt.slop\t\t1\\n\t\t0\n"})
        self.assertIn("No test reaches:\n  12:3 None (never matched)", client.text("focus", symbols=["std.option.unwrap_or"], suite="opt.tsv"))
        self.assertIn("suite: nobody knows what the tests reach. nowhere.tsv", client.text("focus", symbols=["a"], suite="nowhere.tsv").replace("there is no file ", ""))
        # One run is enough for all names.
        count = self.outside / "count"
        slow = self.outside / "cc"
        slow.write_text(f"#!/bin/sh\necho x >> '{count}'\nexec cc \"$@\"\n")
        slow.chmod(0o755)
        client = self.start(CC=str(slow))
        client.text("focus", symbols=["a", "b", "c", "main"], file="sub/lib.slop", suite="sub.tsv")
        self.assertEqual(count.read_text(), "x\nx\n")

    def test_refs(self):
        self.write({"other.slop": "fn pick()->usize = 1\nfn main()->Unit = print_num(pick())\n"})
        client = self.start()
        self.assertEqual(client.text("refs", symbol="double").splitlines(), [
            "lib/math.slop:2:8: function double: pub fn double(x:usize)->usize", "main.slop:1:15: import: use lib.math.{double}",
            'main.slop:8:37: call in main: if argc()==0 { print_num(pick(Yes(double(2)))) } else { print_line("more") }', "2 references in 1 file"])
        self.assertEqual(client.problem("refs", symbol="pick").splitlines()[1:], ["  main.slop:3 fn pick(r:Reply)->usize", "  other.slop:1 fn pick()->usize"])
        self.assertEqual(client.text("refs", symbol="pick", file="other.slop", callers=True).splitlines()[-1], "1 function uses it")
        self.assertEqual(client.data("refs", symbol="Reply.No")["references"][0]["file"], "main.slop")
        self.assertIn("parameter pick.r", client.text("refs", symbol="pick.r", file="main.slop"))
        self.write({"two.slop": "fn one(n:usize)->usize = n\nfn two(n:usize)->usize = n+1\n"})
        self.assertEqual(client.problem("refs", symbol="n", file="two.slop").splitlines(), ["n has 2 meanings here. Choose one", "  two.slop:1:8 parameter two.slop.one.n", "  two.slop:2:8 parameter two.slop.two.n"])
        self.assertEqual([row["file"] for row in client.tool("refs", symbol="n", file="two.slop", format="json")["structuredContent"]["choices"]], ["two.slop", "two.slop"])
        self.assertIn("parameter two.n", client.text("refs", symbol="two.slop.two.n"))

    def test_holes(self):
        self.write({"hole.slop": MAIN.replace("double(2)", "_")})
        client = self.start()
        self.assertIn("double(_)", client.text("holes", file="hole.slop"))
        self.assertEqual(client.data("holes", file="hole.slop")["holes"][0]["type"], "usize")

    # Every answer is about the files as they are now

    def test_a_change_on_disk_shows_at_once(self):
        client = self.start()
        path = self.work / "lib/math.slop"
        for _ in range(2):
            self.assertIn("ensures out==x+x", client.text("focus", symbols=["double"]))
            self.assertIn("ensures out==x+x", client.text("outline"))
            self.assertIn("4:3", client.text("refs", symbol="pick", callers=True) + client.text("refs", symbol="Reply.Yes"))
        # The same size and the same times.
        before = path.stat()
        path.write_text(MATH.replace("x+x\n=", "x*2\n="))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertIn("ensures out==x*2", client.text("focus", symbols=["double"]))
        self.assertIn("ensures out==x*2", client.text("outline"))
        self.write({"new.slop": "use lib.math.{double}\nfn main()->Unit = print_num(double(1))\n"})
        self.assertIn("new.slop:2:4: main calls it", client.text("focus", symbols=["double"], callers=True))
        (self.work / "new.slop").unlink()
        self.assertNotIn("new.slop", client.text("refs", symbol="double"))
        path.rename(self.work / "lib/maths.slop")
        self.assertIn("lib/maths.slop", client.text("focus", symbols=["double"]))

    def test_links(self):
        self.write({"v1/x.slop": "pub fn f()->usize = 1\n", "v2/x.slop": "pub fn f(a:Bytes)->Bool = true\n", ".hidden/deep.slop": "pub fn inner()->usize = 7\n",
                    "uses.slop": "use now.x.{f}\nuse shown.deep.{inner}\nuse all.lib.math.{double}\nfn main()->Unit = { print_num(f()); print_num(inner()+double(1)) }\n"})
        (self.work / "uses.slop").write_text((self.work / "uses.slop").read_text().replace("; ", "\n  "))
        for name, target in (("now", "v1"), ("shown", ".hidden"), ("all", ".")):
            (self.work / name).symlink_to(target)
        client = self.start()
        self.assertIn("fn f()->usize", client.text("outline", path="now/x.slop"))
        self.assertIn("uses.slop:1:12: import", client.text("refs", symbol="f", file="v1/x.slop"))
        # The compiler follows these links too.
        self.assertIn("It compiles in uses.slop.", client.text("edit", edits=[{"file": "uses.slop", "old_text": "inner()+", "new_text": "inner()*"}]))
        self.assertIs(client.data("edit", edits=[{"file": "shown/new.slop", "code": "pub fn more()->usize = 1"}])["saved"], True)
        self.assertEqual((self.work / ".hidden/new.slop").read_text(), "pub fn more()->usize = 1\n")
        (self.work / "now").unlink()
        (self.work / "now").symlink_to("v2")
        self.assertIn("fn f(a:Bytes)->Bool", client.text("outline", path="now/x.slop"))
        self.assertIn("No references", client.text("refs", symbol="f", file="v1/x.slop"))
        self.assertIn("uses.slop:1:12: import", client.text("refs", symbol="f", file="v2/x.slop"))
        # A search skips other hidden files, but an answer about one isn't old either.
        for count in (1, 2):
            self.write({".other/y.slop": "pub fn g()->usize = 1\nfn h()->usize = " + "+".join(["g()"] * count) + "\n"})
            self.assertIn(f"\n{count} reference", client.text("refs", symbol="g", file=".other/y.slop"))
        self.assertIn(".other/y.slop is hidden", client.problem("outline", path=".other/y.slop"))

    def test_a_slop_link_to_a_file_with_another_extension(self):
        self.write({"number.src": "pub fn number()->usize = 42\n", "user.slop": "use number.{number}\nfn main()->Unit = print_num(number())\n"})
        (self.work / "number.slop").symlink_to("number.src")
        client = self.start()
        edit = {"file": "number.slop", "old_text": "usize = 42", "new_text": "Bool = true"}
        result = client.data("edit", edits=[edit])
        self.assertEqual((result["saved"], result["problems"][0]["file"]), (False, "user.slop"))
        self.assertEqual((self.work / "number.src").read_text(), "pub fn number()->usize = 42\n")
        self.assertTrue(client.data("edit", edits=[dict(edit, new_text="usize = 43")])["saved"])
        self.assertTrue((self.work / "number.slop").is_symlink())
        self.assertEqual((self.work / "number.src").read_text(), "pub fn number()->usize = 43\n")

    def test_files_that_cannot_be_read(self):
        self.write({"big.slop": "// " + "x" * (5 << 20) + "\n", "locked.slop": "fn locked()->usize = 1\n"})
        (self.work / "locked.slop").chmod(0)
        client = self.start()
        text = client.text("outline")
        self.assertIn("big.slop: files over 4 MiB are left out", text)
        self.assertIn("fn double", text)
        self.assertIn("big.slop: files over 4 MiB are left out", client.text("outline", path="big.slop"))
        self.assertIn("\n  big.slop may declare it, but it can't be read: files over 4 MiB are left out", client.problem("focus", symbols=["locked_up"]))
        text = client.text("edit", edits=[{"symbol": "double", "old_text": "x+x\n=", "new_text": "2*x\n="}])
        self.assertTrue(text.startswith("Saved lib/math.slop (changed double). It compiles in "))
        self.assertIn("Not checked: big.slop: files over 4 MiB are left out", text)
        if os.getuid():
            self.assertIn("Not checked: locked.slop: Permission denied", text)
            self.assertIn("locked.slop: Permission denied", client.text("outline"))
            self.write({"open.slop": "fn locked()->usize = 2\n"})
            self.assertIn("locked.slop: not searched. Permission denied", client.text("focus", symbols=["locked"]))

    # Changing

    def test_generic_functions_that_nothing_uses(self):
        """The compiler doesn't check them, so an edit that can matter to one isn't fully checked."""
        self.write({"lib/pair.slop": "pub type Pair = {first:usize,second:usize}\npub fn first[T](a b:T)->T = a\npub fn helper()->usize = 1\nfn own(first:usize)->usize = first\n",
                    "lib/gen.slop": "use lib.pair.{Pair,helper}\npub fn g[T](x:T,p:Pair)->usize = p.first\npub fn h[T](x:T)->usize = helper()\npub fn k(first:usize)->usize = first\n",
                    "gen.slop": "use lib.pair.{Pair,helper}\nuse lib.gen.{k}\nfn main()->Unit = {\n  let first=Pair(1,2).first\n  print_num(k(first)+helper())\n}\n"})
        client = self.start()
        for old, new, names in (("{first:usize", "{third:usize", None), ("second:usize", "other:usize", ["lib/gen.slop: g"]), ("T = a", "T = b", ["lib/pair.slop: first"]), ("->usize = 1", "->usize = 2", ["lib/gen.slop: h"])):
            result = client.data("edit", edits=[{"file": "lib/pair.slop", "old_text": old, "new_text": new}], dry_run=True)
            self.assertEqual(result["compiles"], names is not None)
            if names:
                self.assertEqual([row["file"] + row["message"].replace("the compiler skips generic functions that nothing uses", "") for row in result["unchecked"]], names)

        # The same name can come from another file after an edit.
        self.write({"lib/other.slop": "pub fn helper()->Bool = true\n", "one.slop": "use lib.pair.{helper}\nfn only[T](x:T)->usize = helper()\nfn main()->Unit = ()\n"})
        result = client.data("edit", edits=[{"file": "one.slop", "old_text": "lib.pair", "new_text": "lib.other"}])
        self.assertEqual(result["unchecked"], [{"file": "one.slop", "message": "the compiler skips generic functions that nothing uses: only"}])

    def test_programs_that_cannot_be_checked(self):
        """An edit can matter to a program that nobody can compile."""
        self.write({"lost.slop": "use gone.x.{x}\nuse lib.math.{double}\nfn main()->Unit = print_num(double(x()))\n", "above.slop": "use project.lib.math.{double}\nfn main()->Unit = print_num(double(1))\n"})
        client = self.start()
        rows = client.data("edit", edits=[{"file": "lib/math.slop", "old_text": "(x:usize)", "new_text": "(x:u32)"}])["unchecked"]
        above = f"cannot find project.lib.math. Imports seem to start at {self.outside}, so start slop mcp with that --root"
        self.assertEqual([(row["file"], row["message"]) for row in rows if row["file"] in ("lost.slop", "above.slop")], [("above.slop", above), ("lost.slop", "cannot find gone.x")])
        # Nobody knows whether that was a mistake before, so the agent has to say that it wants this. Once is enough.
        edits = [{"file": "above.slop", "code": "fn main()->Unit = print_num(double(2))"}, {"file": "above.slop", "old_text": "use project", "new_text": "// Demo.\nuse project"}]
        client.text("focus", symbols=["main"], file="above.slop")
        answer = client.text("edit", edits=edits)
        self.assertTrue(answer.startswith("Nothing is saved yet, because the compiler can't check above.slop. To save it anyway, pass draft 2 and no edits."), answer)
        self.assertIn("Not checked: above.slop: " + above, answer)
        self.assertIn("Saved above.slop (changed main).", client.text("edit", draft=2))
        self.assertIn("Saved above.slop (changed main).", client.text("edit", edits=[{"file": "above.slop", "old_text": "(2)", "new_text": "(3)"}]))
        # An import that worked until now is a mistake.
        self.assertIn("main.slop:1:5: cannot find lib.gone\n", client.text("edit", edits=[{"file": "main.slop", "old_text": "lib.math", "new_text": "lib.gone"}]))
        (self.work / "lost.slop").unlink()
        (self.work / "above.slop").unlink()
        self.write({"big.slop": "// " + "x" * (5 << 20) + "\n"})
        edits = [{"file": "lib/math.slop", "old_text": "\n= x+x", "new_text": "\n= x*2"}]
        result = client.data("edit", edits=edits, prove=True)
        self.assertIs(result["saved"], False)
        self.assertEqual((result["compiles"], result["regressions"], result["passed"], [row["file"] for row in result["unchecked"]]), (True, 0, False, ["big.slop"]))
        text = client.text("edit", edits=edits, prove=True)
        self.assertIn("Not checked\n! big.slop after the change: files over 4 MiB are left out", text)
        self.assertTrue(text.startswith("Nothing is saved yet, because not everything could be compared. To save it anyway, pass draft "))
        self.assertEqual((self.work / "lib/math.slop").read_text(), MATH)

    def test_the_same_mistake_somewhere_else(self):
        same = "fn a()->usize = {\n  true\n}\nfn b()->usize = {\n  1\n}\nfn main()->Unit = print_num(a()+b())\n"
        broken = "use lib.g.{g}\nfn main()->Unit = print_num(g(1==1))\n"
        self.write({"same.slop": same, "lib/g.slop": "pub fn g[T:Copy](x:T)->usize = x+1\n", "one.slop": broken, "two.slop": broken.replace("1==1", "1")})
        client = self.start()
        content = same.replace("  1\n", "  2\n").replace("true", "1").replace("  2\n", "  true\n")
        answer = client.text("edit", edits=[self.whole("same.slop", content)])
        self.assertIn("same.slop:5:3 in b: type mismatch (expected usize, got Bool)\n", answer)
        answer = client.text("edit", edits=[self.whole("two.slop", broken), self.whole("one.slop", broken + "// More.\n")])
        self.assertTrue(answer.startswith("Nothing is saved, because this doesn't compile. "))
        self.assertEqual(answer.count("lib/g.slop:1:32 in g: type mismatch (expected usize, got Bool)"), 2)
        self.assertIn(", as used by two.slop\n", answer)

    def test_a_program_that_becomes_a_library(self):
        text = "fn helper(n:usize)->usize = n*2\nfn main()->Unit = print_num(helper(2))\n"
        self.write({"run.slop": text, "draft.slop": "use lib.math.{double}\nfn draft()->usize = double(1)+1\n"})
        client = self.start()
        edits = [{"file": "run.slop", "old_text": "fn main()", "new_text": "pub fn start()"}, {"file": "app.slop", "code": "use run.{start}\nfn main()->Unit = start()\n"}]
        self.assertTrue(client.text("edit", edits=edits).startswith("Saved app.slop (new) and run.slop (added start; removed main). It compiles in app.slop and run.slop. "))
        # Nothing can import a file with only private functions, but an edit can break it.
        answer = client.text("edit", edits=[self.whole("lib/math.slop", "pub fn double(x:usize)->Bool = true\n")])
        self.assertIn("draft.slop:2:21 in draft: type mismatch", answer)

    def test_edit(self):
        client = self.start()
        client.text("focus", symbols=["double"])
        self.assertEqual(client.text("edit", edits=[{"code": "pub fn double(x:usize)->usize\n  requires x<100\n  ensures out==x+x\n= 2*x"}]),
                         "Saved lib/math.slop (changed double). It compiles in lib/math.slop and main.slop. Contracts, proofs and tests weren't checked.")
        # The comment stays, because the new code has none.
        math = MATH.replace("= x+x\npub", "= 2*x\npub")
        self.assertEqual((self.work / "lib/math.slop").read_text(), math)
        # What the agent has written itself, it knows. A contract that's gone is worth a line.
        self.assertEqual(client.text("edit", edits=[{"symbol": "double", "old_text": "  ensures out==x+x\n", "new_text": ""}]),
                         "Saved lib/math.slop (changed double). It compiles in lib/math.slop and main.slop. Contracts, proofs and tests weren't checked.\ndouble loses ensures out==x+x")
        client.text("edit", edits=[{"code": math}])
        self.assertEqual((self.work / "lib/math.slop").read_text(), math)
        self.assertEqual(client.text("edit", edits=[{"code": math}]), "The files already say exactly that.")
        self.assertEqual(client.text("edit", edits=[{"file": "main.slop", "code": "use lib.math.{double}"}]), "The files already say exactly that. A use line in code only adds names. To remove one, use old_text.")
        # A program that doesn't change can break too. Several edits belong together.
        edits = [{"file": "lib/math.slop", "old_text": "double(", "new_text": "twice("}]
        self.assertIn("main.slop:1:15: unknown import", client.text("edit", edits=edits))
        edits += [{"file": "main.slop", "old_text": "{double}", "new_text": "{twice}"}, {"symbol": "main", "old_text": "double(2)", "new_text": "twice(2)"}]
        result = client.data("edit", edits=edits)
        self.assertEqual((result["saved"], result["compiles"], result["problems"]), (True, True, []))
        self.assertEqual([{key: value for key, value in row.items() if value and key != "revision"} for row in result["files"]],
                         [{"file": "lib/math.slop", "added": ["twice"], "removed": ["double"]}, {"file": "main.slop", "changed": ["main"]}])
        self.assertEqual(result["files"][1]["revision"], revision((self.work / "main.slop").read_text()))
        self.assertEqual((self.work / "main.slop").read_text(), MAIN.replace("double", "twice"))
        result = client.data("edit", edits=[{"file": "lib/more/new.slop", "code": "\npub fn one()->usize = 1"}])
        self.assertEqual((result["checked"], (self.work / "lib/more/new.slop").read_text()), (["lib/more/new.slop"], "pub fn one()->usize = 1\n"))
        self.assertEqual(sorted(path.name for path in self.work.rglob("*") if path.is_file()), ["main.slop", "math.slop", "new.slop", "tests.tsv"])

    def test_edits_that_dont_compile(self):
        client, before = self.start(), self.snapshot()
        answer = client.text("edit", edits=[{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= true"}])
        self.assertEqual(answer.splitlines(), ["Nothing is saved, because this doesn't compile. To fix this, pass draft 1 and only what has to change in it. The compiler stops at the first mistake in each program, so there can be more.",
                                               "lib/math.slop:5:3 in double: type mismatch (expected usize, got Bool)", "    5 | = true"])
        self.assertEqual(self.snapshot(), before)
        # A syntax error comes with the lines around it, any other mistake only with its own.
        text = client.text("edit", edits=[self.whole("main.slop", "fn main()->Unit = {\n  let x=\n  print_num(1)\n  let\n}\n")])
        self.assertIn("\nmain.slop:5:1: expected a name here, found }\n    3 |   print_num(1)\n    4 |   let\n  > 5 | }", text)
        self.assertEqual(self.snapshot(), before)
        # The draft is a version that wasn't saved.
        self.assertIn("main.slop (changed main; removed Reply and pick)", client.text("edit", edits=[{"file": "main.slop", "old_text": "let\n}", "new_text": "()\n}"}, {"file": "main.slop", "old_text": "let x=\n", "new_text": "print_num(2)\n"}], draft=2))
        self.assertEqual((self.work / "main.slop").read_text(), "fn main()->Unit = {\n  print_num(2)\n  print_num(1)\n  ()\n}\n")
        self.assertEqual(client.problem("edit", draft=2), "there's no draft 2. The last one is 1")
        self.assertEqual(client.problem("edit"), "this needs edits")

    def test_drafts(self):
        client = self.start()
        good = [{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= x*2"}]
        self.assertEqual(client.text("edit", edits=good, dry_run=True), "Nothing is saved, because this is a dry run. To save it, pass draft 1 and no edits. It compiles in lib/math.slop and main.slop. Contracts, proofs and tests weren't checked.")
        # A mistake in a call leaves the draft alone.
        self.assertIn("doesn't appear in double in draft 1 of lib/math.slop", client.problem("edit", edits=good, draft=1))
        # Declarations that are only in the draft count too, and new files.
        draft = client.draft(draft=1, dry_run=True, edits=[{"file": "lib/math.slop", "code": "fn helper()->usize = 1"}, {"file": "lib/far.slop", "code": "pub fn far()->usize = 1"}])
        # Each draft stays as it is, whatever comes in between. Another agent can use the same server.
        other = client.draft(edits=[{"symbol": "pick", "old_text": "No => 0", "new_text": "No => true"}])
        answer = client.text("edit", draft=draft, edits=[{"symbol": "helper", "old_text": "1", "new_text": "2"}, {"file": "far.slop", "old_text": "1", "new_text": "3"}])
        self.assertTrue(answer.startswith("Saved lib/far.slop (new) and lib/math.slop (changed double; added helper). It compiles in lib/far.slop, lib/math.slop and main.slop."), answer)
        self.assertEqual((self.work / "lib/math.slop").read_text(), MATH.replace("\n= x+x", "\n= x*2") + "fn helper()->usize = 2\n")
        self.assertIn(f"there's no draft {draft}. The last one is {other}", client.problem("edit", draft=draft, edits=[]))
        self.assertIn("Saved main.slop (changed pick).", client.text("edit", draft=other, edits=[{"symbol": "pick", "old_text": "true", "new_text": "1"}]))
        # Somebody else can change a file before the draft is done.
        draft = client.draft(edits=[{"symbol": "helper", "old_text": "2", "new_text": "true"}])
        self.write({"lib/math.slop": MATH})
        self.assertIn(f"lib/math.slop has changed since draft {draft}.", client.problem("edit", draft=draft))
        self.assertEqual((self.work / "lib/math.slop").read_text(), MATH)
        # A new session starts without one.
        draft = client.draft(edits=good, dry_run=True)
        client.ask("initialize", {})
        self.assertEqual(client.problem("edit", draft=draft), f"there's no draft {draft}. An edit only leaves one if it isn't saved")
        self.assertEqual((self.work / "lib/math.slop").read_text(), MATH)

    def test_new_files_in_a_draft(self):
        client = self.start()
        draft = client.draft(dry_run=True, edits=[{"file": "new.slop", "code": "fn fresh()->usize = 389"}])
        self.assertIn("can't both be files", client.problem("edit", draft=draft, edits=[{"file": "new.slop/inner.slop", "code": "fn nested()->usize = 1"}]))
        self.assertIn("Saved new.slop (new)", client.text("edit", draft=draft, edits=[{"old_text": "389", "new_text": "390"}]))
        self.assertEqual((self.work / "new.slop").read_text(), "fn fresh()->usize = 390\n")
        draft = client.draft(dry_run=True, edits=[{"file": "nested/f.slop", "code": "fn f()->usize = 1"}])
        (self.work / "nested").symlink_to("lib")
        self.assertIn("has changed since draft", client.problem("edit", draft=draft))
        self.assertFalse((self.work / "lib/f.slop").exists())

    def test_edits_that_dont_work_leave_the_others(self):
        client = self.start()
        edits = [{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= 2*x"}, {"symbol": "gone", "code": ""}, {"symbol": "double", "old_text": "nowhere", "new_text": ""}, {"symbol": "pick", "old_text": "No => 0", "new_text": "No => 1"}]
        result = client.tool("edit", edits=edits, format="json")
        self.assertEqual((result["isError"], result["structuredContent"]["draft"], result["structuredContent"]["error"]), (True, 1, "unknown_name"))
        self.assertEqual(result["structuredContent"]["message"], "edits[1]: nothing in this project or the standard library declares gone\nedits[2]: old_text doesn't appear in double in lib/math.slop\n"
                         "Nothing is saved. The other 2 edits are in draft 1. Pass that draft and only these again.")
        self.assertIn("Saved lib/math.slop (changed double) and main.slop (changed pick).", client.text("edit", draft=1))
        self.assertEqual((self.work / "lib/math.slop").read_text(), MATH.replace("= x+x\npub", "= 2*x\npub"))
        # Two that don't fit together are both wrong.
        edits = [{"symbol": "double", "old_text": "\n= 2*x", "new_text": "\n= x"}, {"symbol": "double", "old_text": "  ensures out==x+x\n=", "new_text": "="}]
        self.assertEqual(client.problem("edit", edits=edits), "edits[0] and edits[1]: two edits change the same code in lib/math.slop. Join them")
        edits.append({"symbol": "first", "old_text": "= a", "new_text": "= b"})
        result = client.tool("edit", edits=edits, format="json")["structuredContent"]
        self.assertIn("The other edit is in draft", result["message"])
        self.assertIn("Saved lib/math.slop (changed first)", client.text("edit", draft=result["draft"]))

    def test_code_that_the_agent_hasnt_seen(self):
        client = self.start()
        code = [{"code": "pub fn first[T](a b:T)->T = b"}]
        answer = client.text("edit", edits=code)
        self.assertEqual(answer.splitlines(), ["Nothing is saved yet, because you haven't seen the current version of first, which this replaces. To save it anyway, pass draft 1 and no edits. "
                                               "It compiles in lib/math.slop and main.slop. Contracts, proofs and tests weren't checked.", "Not checked: lib/math.slop: the compiler skips generic functions that nothing uses: first",
                                               "This is what it replaces:", "lib/math.slop:6-6", "pub fn first[T](a b:T)->T = a"])
        self.assertEqual((self.work / "lib/math.slop").read_text(), MATH)
        # Somebody changes it right after that.
        text = MATH.replace("T = a", "T = {\n  a\n}")
        self.write({"lib/math.slop": text})
        self.assertIn("lib/math.slop has changed since draft 1", client.problem("edit", draft=1))
        self.assertIn("lib/math.slop:6-8\npub fn first[T](a b:T)->T = {\n  a\n}", client.text("edit", edits=code))
        self.assertIn("Saved lib/math.slop (changed first).", client.text("edit", draft=3))
        # Code that this session has shown in any way counts, but only that version.
        client.data("focus", symbols=["pick"])
        pick = {"code": "fn pick(r:Reply)->usize = 1"}
        self.assertIn("Saved main.slop (changed pick).", client.text("edit", edits=[pick]))
        client.text("focus", symbols=["main"], file="main.slop")
        self.write({"main.slop": (self.work / "main.slop").read_text().replace('"more"', '"other"')})
        main = {"file": "main.slop", "code": "fn main()->Unit = ()"}
        self.assertIn("you haven't seen the current version of main,", client.text("edit", edits=[main]))
        # An old text is a proof of its own. New code replaces nothing. And whoever changes something knows what it says.
        client.text("edit", edits=[{"symbol": "main", "old_text": '"other"', "new_text": '"same"'}])
        client.text("rename", symbol="pick", new_name="choose")
        self.assertIn("Saved main.slop (changed choose and main).", client.text("edit", edits=[{"code": "fn choose(r:Reply)->usize = 2"}, main]))
        client.ask("initialize", {})
        self.assertIn("you haven't seen", client.text("edit", edits=[main | {"code": "fn main()->Unit = print_num(1)"}]))

    def test_old_code_inside_a_longer_expression_or_comment(self):
        old = "fn number()->usize = 1"
        self.write({"n.slop": old + "\nfn keep()->usize = 2\n"})
        for code in (old + "23", "// " + old + "\nfn number()->usize = 3"):
            client = self.start()
            result = client.data("edit", edits=[{"code": code}])
            self.assertEqual((result["saved"], result["reasons"], result["unread"][0]["source"]), (False, ["unread"], old))
        # Asking to keep a declaration intact while adding a helper doesn't replace any unseen code.
        self.assertIn("Saved n.slop", self.start().text("edit", edits=[{"code": old + "\nfn more()->usize = 3"}]))

    def test_an_unseen_declaration_with_an_identical_copy(self):
        source = "fn a()->usize = 110+12\nfn b()->usize = 110+12\n"
        self.write({"n.slop": source})
        client = self.start()
        first = client.data("edit", edits=[{"symbol": "a", "code": ""}, {"old_text": "fn b(", "new_text": "fn a("}], dry_run=True)
        self.assertEqual([row["symbol"] for row in first["unread"]], ["a"])
        self.assertEqual((self.work / "n.slop").read_text(), source)
        self.assertIn("Saved n.slop", client.text("edit", draft=first["draft"], edits=[{"old_text": "fn a(", "new_text": "fn b("}]))

    def test_code_that_changed_under_another_name(self):
        """What counts as seen is the text, wherever an edit has moved it."""
        text = "fn keep(n:usize)->usize = n\n\nfn work(n:usize)->usize = n*3\n\nfn main()->Unit = print_num(work(keep(1)))\n"
        theirs = text.replace("n*3", "n*7")
        # The last edit would overwrite the change of somebody else.
        for name, before, edits, last in (
                ("a repair", theirs.replace("keep(n:usize)", "keep(n:usize"), [{"old_text": "keep(n:usize", "new_text": "keep(n:usize)"}], "fn work(n:usize)->usize = n+2"),
                ("another name", theirs, [{"old_text": "fn work(", "new_text": "fn task("}, {"old_text": "work(keep", "new_text": "task(keep"}], "fn task(n:usize)->usize = n+2")):
            for draft in (False, True):
                with self.subTest(name=name, draft=draft):
                    self.write({"n.slop": text})
                    client = self.start()
                    client.text("focus", symbols=["work"], file="n.slop")
                    self.write({"n.slop": before})
                    edits = [{"file": "n.slop", **edit} for edit in edits]
                    more = {"draft": client.draft(edits=edits, dry_run=True)} if draft else client.text("edit", edits=edits) and {}
                    answer = client.text("edit", edits=[{"file": "n.slop", "code": last}], **more)
                    self.assertTrue(answer.startswith("Nothing is saved yet, because you haven't seen the current version of "), answer)
                    self.assertIn("(n:usize)->usize = n*7", answer)
        # An agent that has seen the function still knows it, whatever it's called now.
        self.write({"n.slop": text})
        client = self.start()
        client.text("focus", symbols=["work", "keep"], file="n.slop")
        client.text("edit", edits=[{"file": "n.slop", "old_text": "fn work(n:usize)->usize = n*3", "new_text": "fn task(n:usize)->usize = n*n"}, {"file": "n.slop", "old_text": "work(keep", "new_text": "task(keep"}])
        client.text("rename", symbol="task", new_name="job")
        self.assertIn("Saved n.slop (changed keep and job).", client.text("edit", edits=[{"file": "n.slop", "code": "fn job(n:usize)->usize = 1\nfn keep(n:usize)->usize = 2"}]))
        # An edit of one function says nothing about the others.
        self.assertIn("you haven't seen the current version of main,", client.text("edit", edits=[{"file": "n.slop", "code": "fn main()->Unit = ()"}]))

    def test_what_counts_as_seen(self):
        self.write({"n.slop": "type Kind = One | Two\n// Three.\ntype More = Three\nfn size(n:usize)->usize = n\nfn other(k:Kind size:usize)->usize = size\nfn main()->Unit = print_num(size(1))\n".replace("Kind size", "Kind,size")})
        client = self.start()
        client.text("outline", path="n.slop")
        # A line has said all about the type, but not its comment.
        self.assertIn("Saved n.slop (changed Kind and More).", client.text("edit", edits=[{"file": "n.slop", "code": "type Kind = One\ntype More = Four"}]))
        self.write({"n.slop": (self.work / "n.slop").read_text().replace("Three", "Tres")})
        client.text("outline", path="n.slop")
        self.assertIn("you haven't seen the current version of More", client.text("edit", edits=[{"file": "n.slop", "code": "// Four.\ntype More = Five"}]))
        # A parameter that gets the name of a function doesn't show that function.
        client.text("focus", symbols=["other"])
        client.text("rename", symbol="other.size", new_name="count")
        self.assertIn("you haven't seen the current version of size", client.text("edit", edits=[{"file": "n.slop", "code": "fn size(n:usize)->usize = 2"}]))
        # Nor does an answer that failed or that was cut.
        long = "fn long()->Bytes = \"" + "x" * 450_000 + "\"\n"
        self.write({"long.slop": long + "fn work()->usize = 1\n"})
        self.assertIn("Ask for less at once", client.problem("focus", symbols=["work", "long"], format="json"))
        self.assertIn("This is only the start", client.text("focus", symbols=["work", "long"], context=False))
        self.assertIn("you haven't seen the current version of work", client.text("edit", edits=[{"code": "fn work()->usize = 2"}]))
        # A comment at the end of a line goes away with the line.
        self.write({"long.slop": "fn work()->usize = 1\n"})
        client.text("focus", symbols=["work"])
        self.write({"long.slop": "fn work()->usize = 1 // Keep this.\n\nfn more()->usize = 1\n"})
        self.assertIn("fn work()->usize = 1 // Keep this.", client.text("edit", edits=[{"symbol": "work", "code": ""}]))
        # After a merge, a name can be there twice.
        self.write({"long.slop": "fn work()->usize = 1\nfn work()->usize = 2\n"})
        self.assertEqual(client.problem("edit", edits=[{"symbol": "work", "file": "long.slop", "code": ""}]), "long.slop declares work 2 times, on lines 1, 2. Use old_text and new_text to change one of them")
        self.assertIn("without symbol", client.problem("edit", edits=[{"symbol": "work", "file": "long.slop", "old_text": "usize", "new_text": "u8"}]))

    def test_unseen_code_in_many_short_declarations(self):
        def source(n):
            return "".join(f"fn g{i}()->usize = {n}\n" for i in range(970))
        self.write({"n.slop": source(1)})
        client = self.start()
        first = client.text("edit", edits=[{"file": "n.slop", "code": source(2)}])
        self.assertIn("fn g0()->usize = 1", first)
        self.assertNotIn("This is only the start", first)
        second = client.text("edit", draft=1)
        self.assertNotIn("fn g0()->usize = 1", second)
        self.assertIn("fn g969()->usize = 1", second)
        self.assertIn("Saved n.slop", client.text("edit", draft=2))

    def test_a_lot_of_unseen_code(self):
        """Each answer about a draft shows more of what it replaces, until it can be saved."""
        rows = [f"fn f{number}()->Bytes = \"{str(number) * 7000}\"" for number in range(1, 6)]
        self.write({"n.slop": "\n".join(rows) + "\n"})
        client = self.start()
        edits = [{"file": "n.slop", "code": "\n".join(f"fn f{number}()->Bytes = \"{number}\"" for number in range(1, 6))}]
        answer = client.text("edit", edits=edits)
        self.assertLess(len(answer), 30_000)
        self.assertIn("There wasn't enough room for f3, f4 and f5. The next answer about draft 1 shows more.", answer)
        for number in (1, 2):
            self.assertIn("Nothing is saved yet", answer)
            answer = client.text("edit", draft=number)
        self.assertIn("Saved n.slop", client.text("edit", draft=3))
        # In an object, there's room for everything. One that's too long still says that the files have changed.
        self.write({"n.slop": "\n".join(rows) + "\n"})
        self.assertEqual([row["source"] for row in client.data("edit", edits=edits)["unread"]], rows)
        self.assertTrue(client.data("edit", edits=edits)["saved"])
        many = "".join(f"fn {'long' * 20}{number}()->usize = 1\n" for number in range(6000))
        result = client.data("edit", edits=[{"file": "many.slop", "code": many}])
        self.assertEqual((result["saved"], result["files"], result["shortened"]), (True, ["many.slop"], True))

    def test_what_an_edit_breaks(self):
        """A mistake that was there before is no reason to refuse an edit, but one that the edit causes is."""
        g = "pub fn g[T:Copy](x:T)->usize = x+1\n"
        for name, files, edits, told in (
                ("a library that nothing uses", {"n.slop": "pub fn one()->usize = 1\npub fn two()->usize = one()+1\n"}, [{"symbol": "one", "old_text": "one", "new_text": "uno"}], "n.slop:2:23 in two: unknown function one"),
                ("private functions", {"n.slop": "fn one()->usize = 1\nfn two()->usize = one()+1\n"}, [{"old_text": "fn one", "new_text": "pub fn uno"}], "n.slop:2:19 in two: unknown function one"),
                ("a program that becomes a library", {"n.slop": "fn one()->usize = 1\nfn main()->Unit = print_num(one())\n"}, [{"old_text": "one()->usize = 1", "new_text": "one()->Bool = true"}, {"old_text": "fn main", "new_text": "pub fn start"}], "n.slop:2:34 in start: type mismatch"),
                ("another mistake", {"n.slop": "fn zero()->usize = true\nfn one()->usize = zero()\nfn main()->Unit = print_num(one())\n"}, [{"symbol": "zero", "old_text": "->usize = true", "new_text": "->Bool = true"}], "n.slop:2:19 in one: type mismatch"),
                ("a generic function", {"n.slop": "use h.{g}\nfn main()->Unit = shout()\n", "h.slop": g}, [{"old_text": "shout()", "new_text": "print_num(g(1==1))"}], "h.slop:1:32 in g: type mismatch"),
                ("a name that isn't public", {"h.slop": "fn half()->usize = 1\npub fn mix()->usize = half()\n", "n.slop": "use h.{mix}\nfn main()->Unit = print_num(mix())\n"}, [{"file": "h.slop", "old_text": "pub ", "new_text": ""}], "n.slop:1:8: private declaration"),
                ("two folders", {"h.slop": "pub fn one()->usize = 1\n", "a/h.slop": "pub fn one()->usize = 1\n", "a/n.slop": "use h.{one}\npub fn two()->usize = one()\n"}, [{"file": "a/n.slop", "old_text": "= one()", "new_text": "= nope()"}], "a/n.slop:2:23 in two: unknown function nope"),
                ("a name for a file that no program can import", {"my-n.slop": "pub fn two()->usize = 2\n"}, [{"file": "my-n.slop", "old_text": "= 2", "new_text": "= nope()"}], "my-n.slop:1:23 in two: unknown function nope"),
                ("a new line outside of the declarations", {"n.slop": "use h.{gone}\nfn main()->Unit = ()\n", "h.slop": g}, [{"old_text": "{gone}", "new_text": "{lost}"}], "n.slop:1:8: unknown import lost")):
            with self.subTest(name=name):
                shutil.rmtree(self.work)
                self.write(files)
                client, before = self.start(), self.snapshot()
                answer = client.text("edit", edits=[{"file": "n.slop", **edit} for edit in edits])
                self.assertTrue(answer.startswith("Nothing is saved, because this doesn't compile."), answer)
                self.assertIn("\n" + told, answer)
                self.assertEqual(self.snapshot(), before)
        # Two mistakes in lines that the edit doesn't touch, one after the other.
        for text, old, new in (("use h.{one}\nuse h.{two}\nfn main()->Unit = ()\n", "{one}", "{g}"), ("fn a( = 1\nfn b( = 1\nfn main()->Unit = ()\n", "a( ", "a()->usize ")):
            self.write({"n.slop": text, "h.slop": g})
            answer = self.start().text("edit", edits=[{"file": "n.slop", "old_text": old, "new_text": new}])
            self.assertTrue(answer.startswith("Saved n.slop. It doesn't compile, but it didn't before either. The compiler stops at the first mistake in each program, so there can be more, also in the new code.\nn.slop:2:"), answer)

    def test_what_an_edit_leaves_out(self):
        text = "fn small(x:usize)->Bool = x<100\nfn double(x:usize)->usize\n  requires small(x)\n  requires x<100 // Both.\n  ensures out==x+x\n= x+x\nfn main()->Unit = print_num(double(1))\n"
        self.write({"n.slop": text})
        client = self.start()
        client.text("focus", symbols=["n.double"])
        # The same clause with other spaces, or for another name of the parameter, is still there.
        self.assertNotIn("loses", client.text("edit", edits=[{"file": "n.slop", "code": "fn double(n:usize)->usize\n  requires small(n)\n  requires n < 100\n  ensures out == n+n\n= n+n"}]))
        answer = client.text("edit", edits=[{"file": "n.slop", "symbol": "double", "code": "fn twice(n:usize)->usize\n  requires small(n)\n= n+n"}, {"file": "n.slop", "old_text": "double(1)", "new_text": "twice(1)"}])
        self.assertIn("\ndouble loses requires n < 100; ensures out == n+n", answer)
        answer = client.text("edit", edits=[{"file": "n.slop", "symbol": "small", "old_text": "small", "new_text": "little"}])
        self.assertIn("\nThe contract of twice still names small, which is gone.", answer)
        self.assertIn("\nn.slop has no main any more, so it's not a program.", client.text("edit", edits=[{"file": "n.slop", "old_text": "fn main", "new_text": "fn start"}]))

    def test_hints_about_a_mistake(self):
        self.write({"lib/more.slop": "fn hidden(n:usize)->usize = n\npub fn more()->usize = hidden(1)\n", "n.slop": "type R = A | B\nfn one(r:R)->usize = match r { A => 1, B => 2 }\nfn two(n:usize)->usize = n\nfn three(r:R)->usize = {\n  match r { A => 1, B => 2 }\n}\nfn main()->Unit = print_num(one(A)+two(1)+three(A))\n"})
        client = self.start()
        self.assertIn("in one: non-exhaustive match (missing n.slop.C). So are these: three (n.slop:5)\n", client.text("edit", edits=[{"file": "n.slop", "old_text": "A | B", "new_text": "A | B | C"}]))
        edits = [{"file": "n.slop", "old_text": "A | B", "new_text": "A | B | C | D"}]
        row = client.data("edit", edits=edits)["problems"][0]
        self.assertEqual((row["missing"], row["missing_cases"]), ("n.slop.C", ["n.slop.C", "n.slop.D"]))
        self.assertIn("missing n.slop.C, n.slop.D", client.text("edit", edits=edits))
        for code, told in (("double(1)", "unknown function double. Does it need use lib.math.{double}?"), ("byte_len(\"\")", "unknown function byte_len. Does it need use std.text.{byte_len}?"), ("hidden(1)", "unknown function hidden. lib/more.slop has one, but it isn't pub"), ("nope(1)", "unknown function nope\n")):
            self.assertIn(told, client.text("edit", edits=[{"file": "n.slop", "old_text": "print_num(one(A)+two(1)+three(A))", "new_text": f"print_num({code})"}]))

    def test_which_file_an_edit_means(self):
        self.write({"a/n.slop": "fn show()->usize = 1\nfn main()->Unit = print_num(show())\n", "b/n.slop": "type Rec = {size:usize}\nfn show()->usize = 2\nfn size(n:usize)->usize = n\n", "b/cut.slop": "fn lost( = 1\n"})
        client, before = self.start(), self.snapshot()
        for edit, message in (({"symbol": "Rec.size", "file": "b/n.slop", "code": ""}, "Rec.size isn't a declaration of b/n.slop. A symbol here has to be a whole function or type"),
                              ({"symbol": "Rec.size", "code": ""}, "size is only a part of Rec. Pass symbol Rec"),
                              ({"symbol": "math.size", "file": "b/n.slop", "old_text": "= n", "new_text": "= n+1"}, "math.size isn't a declaration of b/n.slop"),
                              ({"symbol": "lost", "code": ""}, "b/cut.slop may declare it, but it can't be read: line 1: "), ({"file": "std/text.slop", "code": "fn a()->usize = 1"}, "std/ is the standard library, which slop_edit doesn't change"),
                              ({"file": "./std/text.slop", "code": "fn a()->usize = 1"}, "std/ is the standard library"), ({"symbol": "", "file": "b/n.slop", "code": ""}, "code is empty. To delete a declaration, pass its symbol"),
                              ({"symbol": "show", "code": ""}, "2 files declare show. Pass file:\n  a/n.slop:1 fn show()->usize\n  b/n.slop:2 fn show()->usize"),
                              ({"file": "n.slop", "symbol": "show", "code": ""}, "there is no file n.slop. Did you mean a/n.slop or b/n.slop?"),
                              ({"file": "b/n.slop", "code": "fn a()->usize = 1\nfn a()->usize = 2"}, "code declares a 2 times"), ({"file": "b/n.slop", "code": "fn a()->usize = 1\nuse lib.math.{double}"}, "use lines have to come before the declarations in code"),
                              ({"symbol": "b.n.size", "old_text": "n", "new_text": "s"}, "old_text appears 3 times in size in b/n.slop, on line 3. Make it longer")):
            with self.subTest(edit=edit):
                self.assertIn(message, client.problem("edit", edits=[edit]))
        self.assertEqual(self.snapshot(), before)
        # The text itself can tell which one is meant.
        self.assertEqual([row["file"] for row in client.data("edit", edits=[{"symbol": "show", "old_text": "= 2", "new_text": "= 3"}, {"old_text": "print_num(show())", "new_text": "print_num(4)"}], dry_run=True)["files"]], ["a/n.slop", "b/n.slop"])
        # The file of the draft comes before others that declare the same.
        draft = client.draft(edits=[{"file": "b/n.slop", "old_text": "= 2", "new_text": "= true"}])
        self.assertIn("Saved b/n.slop (changed show).", client.text("edit", draft=draft, edits=[{"symbol": "show", "old_text": "true", "new_text": "4"}]))
        # Every program has a main, so that doesn't tell which file is meant.
        client.text("focus", symbols=["main"], file="a/n.slop")
        self.write({"a/app.slop": "fn main()->Unit = ()\n"})
        self.assertIn("Did you mean a/app.slop? To make a new one, pass ./app.slop", client.problem("edit", edits=[{"file": "app.slop", "code": "fn main()->Unit = print_num(1)"}]))
        self.write({"c/d/e.slop": "fn e()->usize = 1\n"})
        self.assertIn("Saved c/d/e.slop (added f).", client.text("edit", edits=[{"file": "d/e.slop", "code": "fn f()->usize = 1"}]))

    def test_the_same_fields_in_every_object(self):
        client = self.start("--read-only")
        good, same = [{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= x*2"}], [{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= x+x"}]
        readonly = client.data("edit", edits=good)
        self.assertEqual((readonly["saved"], readonly["reasons"]), (False, ["read_only"]))
        client = self.start()
        for arguments, reasons in (({"edits": same}, ["unchanged"]), ({"edits": good, "dry_run": True}, ["dry_run"]), ({"edits": [{"code": "pub fn first[T](a b:T)->T = b"}]}, ["unread"]),
                                   ({"edits": [{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= true"}], "prove": True}, ["does_not_compile", "not_compared"]),
                                   ({"edits": [{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= x+x+1"}], "prove": True, "dry_run": True}, ["regressions", "dry_run"]), ({"edits": good}, [])):
            result = client.data("edit", **arguments)
            self.assertEqual((result["saved"], result["reasons"], result["draft"] is None), (not reasons, reasons, reasons in ([], ["unchanged"])))
            self.assertLessEqual(readonly.keys(), result.keys())
            self.assertEqual([row["symbol"] for row in result["unread"]], ["first"] * (reasons == ["unread"]))

    def test_a_file_that_changes_during_a_call(self):
        """The compiler of this server runs a script once, before it does its work."""
        hook, real = self.outside / "hook", self.outside / "build" / "slopc"
        real.parent.mkdir()
        real.write_text(f'#!/bin/sh\nif [ -f "{hook}" ] && mv "{hook}" "{hook}.now"; then sh "{hook}.now"; fi\nexec "{COMPILER}" "$@"\n')
        real.chmod(0o755)
        client = self.start("--std-root", str(ROOT / "std"), SLOPC=str(real))
        client.text("focus", symbols=["double", "pick", "main"])
        # An edit starts again with the new file, and finds out what it doesn't know.
        hook.write_text(f"cat >> '{self.work}/lib/math.slop' <<'END'\nfn theirs()->usize = 1\nEND\n")
        self.assertIn("Saved lib/math.slop (changed double)", client.text("edit", edits=[{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= x*2"}]))
        self.assertFalse(hook.exists())
        self.assertEqual((self.work / "lib/math.slop").read_text(), MATH.replace("\n= x+x", "\n= x*2") + "fn theirs()->usize = 1\n")
        hook.write_text(f"sed -i.bak 's/No => 0/No => 7/' '{self.work}/main.slop'\n")
        self.assertIn("No => 7", client.text("edit", edits=[{"code": "fn pick(r:Reply)->usize = 1"}]))
        self.assertIn("No => 7", (self.work / "main.slop").read_text())
        # A rename of something else says nothing about a change that comes in the meantime.
        client.text("focus", symbols=["pick"])
        hook.write_text(f"sed -i.bak 's/No => 7/No => 8/' '{self.work}/main.slop'\n")
        client.text("rename", symbol="first", new_name="either")
        self.assertIn("No => 8", client.text("edit", edits=[{"code": "fn pick(r:Reply)->usize = 1"}]))
        self.assertIn("No => 8", (self.work / "main.slop").read_text())

    def test_saving(self):
        """Nothing is written over what somebody has just saved, and a failure leaves no trace."""
        script = """\
import os, sys
sys.path.insert(0, sys.argv[1])
import mcp_server
from types import SimpleNamespace as New
tools = mcp_server.Tools(mcp_server.Project(".", None))
def tried(link=os.link, unlink=os.unlink, **made):
    os.link, os.unlink, real = link, unlink, (os.link, os.unlink)
    try:
        tools.save({name.replace("_", "/") + ".slop": New(old=old, new=new) for name, (old, new) in made.items()})
        print("saved", end=" ")
    except mcp_server.Problem as problem:
        print(problem.code, problem, end=" ")
    os.link, os.unlink = real
    print(sorted(os.path.join(folder, name)[2:] for folder, inner, names in os.walk(".") for name in names + inner))
def late(source, target, real=os.link):
    open(target, "x").write("theirs")
    real(source, target)
def second(source, target, real=os.link):
    if "z" in target:
        raise OSError(28, "No space left on device")
    real(source, target)
def raced(source, target, real=os.link):
    if target.endswith("y.slop"):
        open("x.slop", "w").write("theirs")
        raise OSError(28, "No space left on device")
    real(source, target)
def stuck(path, real=os.unlink):
    raise OSError(5, "Input/output error")
open("a.slop", "w").write("old")
tried(a=(b"older", b"new"), b_c=(None, b"new"))
tried(a=(b"old", b"new"), b_c=(None, b"new"), b_z=(None, b"new"), link=second)
tried(a=(None, b"new"))
tried(a=(b"old", b"new"), d=(None, b"new"), link=late)
print(open("a.slop").read(), open("d.slop").read())
tried(a=(b"old", b"new"), e_f=(None, b"new"), unlink=stuck)
print(open("a.slop").read(), open("e/f.slop").read())
tried(x=(None, b"new"), y=(None, b"new"), link=raced)
print(open("x.slop").read())
"""
        folder = self.outside / "save"
        folder.mkdir()
        done = subprocess.run([sys.executable, "-c", script, ROOT / "tools"], cwd=folder, env=dict(os.environ, SLOPC=str(COMPILER)), capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.stderr, "")
        rows = done.stdout.splitlines()
        self.assertEqual(rows[:4], ["stale_context nothing is saved, because a.slop has just changed. Look at it again ['a.slop']", "not_editable nothing is saved, because a new file can't be written: No space left on device ['a.slop']",
                                    "stale_context nothing is saved, because a.slop has just changed. Look at it again ['a.slop']", "not_editable nothing is saved, because a new file can't be written: File exists ['a.slop', 'd.slop']"])
        self.assertEqual((rows[4], rows[5].split()[0], rows[6]), ("old theirs", "saved", "new new"))
        self.assertIn("Could not remove x.slop", rows[7])
        self.assertEqual(rows[8], "theirs")

    def test_where_code_goes(self):
        """The rest of a file stays as it is, with its comments."""
        old = "// All about numbers.\n\nuse lib.math.{double}\n\n// One.\nfn one()->usize = 1 // really\n\n// Two\n// lines.\nfn two()->usize = double(1)\n\nfn main()->Unit = print_num(one()+two())\n"
        for name, edits, wanted in (
                ("a new comment", [{"code": "// Uno.\nfn one()->usize = 2-1"}], old.replace("// One.\nfn one()->usize = 1 //", "// Uno.\nfn one()->usize = 2-1 //")),
                ("a comment at the end", [{"code": "fn one()->usize = 2-1 // new"}], old.replace("fn one()->usize = 1 // really", "fn one()->usize = 2-1 // new")),
                ("a helper above", [{"code": "fn half(n:usize)->usize = n/2\n\nfn two()->usize = half(4)"}], old.replace("// Two\n// lines.\nfn two()->usize = double(1)", "fn half(n:usize)->usize = n/2\n\n// Two\n// lines.\nfn two()->usize = half(4)")),
                ("a helper below", [{"code": "fn one()->usize = uno()\nfn uno()->usize = 1"}], old.replace("fn one()->usize = 1 // really", "fn one()->usize = uno() // really\nfn uno()->usize = 1")),
                ("two at once", [{"code": "fn two()->usize = 3\n// Uno.\nfn one()->usize = 4"}], old.replace("double(1)", "3").replace("// One.\nfn one()->usize = 1 ", "// Uno.\nfn one()->usize = 4 ")),
                ("above main", [{"file": "n.slop", "code": "\n\nfn three()->usize = 3\n\n"}], old.replace("fn main", "fn three()->usize = 3\n\nfn main")),
                ("an import that's there", [{"code": "use lib.math.{double}\nfn two()->usize = double(2)"}], old.replace("double(1)", "double(2)")),
                ("one more name", [{"code": "use lib.math.{first,double}\nfn two()->usize = first(2,1)"}], old.replace("double(1)", "first(2,1)").replace("{double}", "{double,first}")),
                ("another import", [{"code": "use std.option.{Option}\nuse std.option.{is_some}\nfn two()->usize = if is_some(Some(1)) then 1 else 2"}],
                 old.replace("double(1)", "if is_some(Some(1)) then 1 else 2").replace("{double}\n", "{double}\nuse std.option.{Option,is_some}\n")),
                ("only an import", [{"file": "n.slop", "code": "use lib.math.{first}"}], old.replace("{double}", "{double,first}")),
                ("another name", [{"symbol": "one", "code": "fn uno()->usize = 1"}, {"file": "n.slop", "old_text": "(one()", "new_text": "(uno()"}], old.replace("fn one", "fn uno").replace("(one()", "(uno()")),
                ("nothing", [{"symbol": "one", "code": ""}, {"symbol": "n.main", "old_text": "one()+", "new_text": ""}], old.replace("// One.\nfn one()->usize = 1 // really\n\n", "").replace("one()+", ""))):
            with self.subTest(name=name):
                self.write({"n.slop": old})
                client = self.start()
                client.text("focus", symbols=["one", "two", "main"], file="n.slop")
                self.assertTrue(client.text("edit", edits=edits).startswith("Saved n.slop"))
                self.assertEqual((self.work / "n.slop").read_text(), wanted)
        # Each of these is about comments or empty lines, so what the functions do doesn't matter.
        for text, edits, wanted in (
                # A file that comes back as code doesn't get its comments twice.
                ("// Demo.\n\nfn a()->usize = 1\n\n// ---- Output\n\nfn b()->usize = 2\n", [{"code": "// Demo.\n\nfn a()->usize = 3\n\n// ---- Output\n\n// B.\nfn b()->usize = 2\n\n// End."}], "// Demo.\n\nfn a()->usize = 3\n\n// ---- Output\n\n// B.\nfn b()->usize = 2\n\n// End.\n"),
                ("// Demo.\n\n// A.\nfn a()->usize = 1\n", [{"code": "// Demo.\n\nfn a()->usize = 3"}], "// Demo.\n\n// A.\nfn a()->usize = 3\n"),
                # The new declaration keeps the comment of the old one, not its helper.
                ("// A.\nfn a()->usize = 1\n", [{"symbol": "a", "code": "fn half(n:usize)->usize = n/2\n\nfn c()->usize = half(2)"}], "fn half(n:usize)->usize = n/2\n\n// A.\nfn c()->usize = half(2)\n"),
                ("type T = A | B // two\nfn b()->usize = 2\n", [{"code": "type T = A | B | C // three"}], "type T = A | B | C // three\nfn b()->usize = 2\n"),
                ("fn a()->usize = 1//ok\nfn b()->usize = 2\n", [{"code": "fn a()->usize = 3"}], "fn a()->usize = 3//ok\nfn b()->usize = 2\n"),
                ("  // A.\n  fn a()->usize = 1\n\n  fn b()->usize = 2\n", [{"code": "// Uno.\nfn a()->usize = 3"}], "// Uno.\nfn a()->usize = 3\n\n  fn b()->usize = 2\n"),
                # A comment that stands on its own stays like that.
                ("type A = X\ntype B = Y\n\n// Move these.\n", [{"code": "type C = Z"}], "type A = X\ntype B = Y\n\n// Move these.\n\ntype C = Z\n"),
                ("// About.\n", [{"code": "use lib.math.{double}\nfn c()->usize = 1"}], "// About.\n\nuse lib.math.{double}\n\nfn c()->usize = 1\n"),
                # The first line of a file is probably about all of it.
                ("// A licence.\nfn a()->usize = 1\nfn b()->usize = 2\n", [{"symbol": "a", "code": ""}], "// A licence.\n\nfn b()->usize = 2\n"),
                ("fn a()->usize = 1\nfn b()->usize = 2 // two\n\nfn c()->usize = 3\nfn d()->usize = 4\n", [{"symbol": "b", "code": ""}], "fn a()->usize = 1\n\nfn c()->usize = 3\nfn d()->usize = 4\n"),
                ("fn a()->usize = 1\n\nfn b()->usize = 2\n", [{"symbol": "b", "code": ""}, {"code": "fn c()->usize = 3"}, {"code": "fn d()->usize = 4"}], "fn a()->usize = 1\n\nfn c()->usize = 3\n\nfn d()->usize = 4\n"),
                ("fn a()->usize = 1\n  \nfn b()->usize = 2", [{"code": "fn c()->usize = 3\r\n"}], "fn a()->usize = 1\n  \nfn b()->usize = 2\n\nfn c()->usize = 3\n"),
                ("fn a()->usize = {\r\n  1 }\nfn b()->usize = 2\n", [{"old_text": "{\n  1", "new_text": "{\n  3"}], "fn a()->usize = {\n  3 }\nfn b()->usize = 2\n"),
                ("fn a()->usize = {\r\n  1 }\n", [{"old_text": "\n  1", "new_text": "\n  3"}], "fn a()->usize = {\n  3 }\n"),
                ("use lib.math.{double} // twice\nfn a()->usize = 1\n", [{"code": "use lib.math.{first} // one\nuse std.option.{Option}"}], "use lib.math.{double,first} // twice\nuse std.option.{Option}\nfn a()->usize = 1\n"),
                (None, [{"code": "use lib.math.{double}\n\nfn a()->usize = 1"}, {"code": "fn b()->usize = 2"}], "use lib.math.{double}\n\nfn a()->usize = 1\n\nfn b()->usize = 2\n")):
            with self.subTest(text=text, edits=edits):
                path = self.work / "n.slop"
                path.unlink(missing_ok=True)
                if text is not None:
                    path.write_bytes(text.encode())
                client = self.start()
                client.ask("tools/call", {"name": "slop_focus", "arguments": {"symbols": list("abcdT"), "file": "n.slop"}})
                self.assertTrue(client.text("edit", edits=[{"file": "n.slop", **edit} for edit in edits]).startswith("Saved n.slop"))
                self.assertEqual(path.read_bytes().decode(), wanted)
        # Files with other line ends keep them, and the agent never has to know.
        with open(self.work / "n.slop", "w", newline="") as file:
            file.write(old.replace("\n", "\r\n"))
        client.text("focus", symbols=["one"], file="n.slop")
        client.text("edit", edits=[{"code": "use std.option.{Option}\n// Uno.\nfn one()->usize = {\n  1\n}"}, {"file": "n.slop", "old_text": "// lines.\nfn two", "new_text": "// rows.\nfn two"}])
        self.assertEqual((self.work / "n.slop").read_bytes().decode(), old.replace("{double}\n", "{double}\nuse std.option.{Option}\n").replace("// One.\nfn one()->usize = 1 ", "// Uno.\nfn one()->usize = {\n  1\n} ").replace("// lines", "// rows").replace("\n", "\r\n"))

    def test_mistakes_that_were_there_before(self):
        text = "fn main()->Unit = {\n  shout()\n  print_num(1)\n}\n"
        self.write({"old.slop": text})
        client = self.start()
        # A broken program can stay broken, or nobody could repair it step by step.
        answer = client.text("edit", edits=[{"file": "old.slop", "old_text": "(1)", "new_text": "(2)"}])
        self.assertTrue(answer.startswith("Saved old.slop (changed main). It doesn't compile, but it didn't before either. The compiler stops at the first mistake"))
        self.assertIn("old.slop:2:3 in main: unknown function shout (also on disk)\n    2 |   shout()", answer)
        # The place can move. Another mistake of the same kind is a new one.
        text = "fn one()->usize = true\nfn two()->usize = 2\nfn main()->Unit = print_num(one()+two())\n"
        self.write({"old.slop": text})
        answer = client.text("edit", edits=[self.whole("old.slop", "// More.\n" + text)])
        self.assertIn("old.slop:2:19 in one: type mismatch (expected usize, got Bool) (also on disk)", answer)
        answer = client.text("edit", edits=[{"file": "old.slop", "symbol": "one", "old_text": "true", "new_text": "1"}, {"file": "old.slop", "symbol": "two", "old_text": "2", "new_text": "true"}])
        self.assertTrue(answer.startswith("Nothing is saved, because this doesn't compile. "))
        self.assertIn("old.slop:3:19 in two: type mismatch (expected usize, got Bool)\n", answer)
        # The next mistake was hidden until now, and it isn't in the new code.
        self.write({"old.slop": text.replace("= 2", "= false")})
        answer = client.text("edit", edits=[{"file": "old.slop", "symbol": "one", "old_text": "true", "new_text": "1"}])
        self.assertTrue(answer.startswith("Saved old.slop (changed one). It doesn't compile, but it didn't before either."))
        self.assertIn("old.slop:2:19 in two: type mismatch (expected usize, got Bool)\n", answer)
        # A file that can't be read.
        self.write({"old.slop": "fn a()->usize = 1\nfn b()->usize = (1\nfn main()->Unit = ()\n"})
        answer = client.text("edit", edits=[{"file": "old.slop", "old_text": "fn a()->usize = 1", "new_text": "fn a()->usize = 2"}])
        self.assertTrue(answer.startswith("Saved old.slop."), answer)
        self.assertIn("old.slop:3:1: expected ) here, found the keyword fn. The line above may need its closing ) (also on disk)", answer)
        self.assertNotIn("Not checked", answer)
        # What was there before isn't new, although nobody could read it.
        answer = client.text("edit", edits=[{"file": "old.slop", "old_text": "(1\n", "new_text": "1 // One.\n"}])
        self.assertEqual(answer, "Saved old.slop. It compiles in old.slop. Contracts, proofs and tests weren't checked.")

    def test_proofs_of_an_edit(self):
        client = self.start()
        edits = [{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= x+x+1"}]
        text = client.text("edit", edits=edits, prove=True)
        self.assertTrue(text.startswith("Nothing is saved yet, because there are regressions. To save it anyway, pass draft 1 and no edits. It compiles in lib/math.slop and main.slop.\nCompared with the files on disk: 1 regression.\n"), text)
        self.assertIn("! lib/math.slop:2 double was proved and is now known to fail", text)
        self.assertEqual((self.work / "lib/math.slop").read_text(), MATH)
        text = client.text("edit", edits=[{"symbol": "double", "old_text": "x+x+1", "new_text": "2*x"}], draft=1, prove=True)
        self.assertTrue(text.startswith("Saved lib/math.slop (changed double). It compiles in lib/math.slop and main.slop.\nCompared with the files on disk: no regressions."), text)
        # What doesn't compile can't be compared.
        text = client.text("edit", edits=[{"symbol": "double", "old_text": "2*x", "new_text": "true"}], prove=True)
        self.assertIn("lib/math.slop:5:3 in double: type mismatch (expected usize, got Bool)\n    5 | = true", text)
        self.write({"main.slop": MAIN.replace("0\n", "true\n")})
        text = client.text("edit", edits=[{"symbol": "double", "old_text": "2*x", "new_text": "x*2"}], prove=True)
        self.assertTrue(text.startswith("Nothing is saved yet, because there's nothing to compare. To save it anyway, pass draft 4 and no edits. It doesn't compile, but it didn't before either."), text)

    def test_edits_that_are_refused(self):
        self.write({"nested.slop": "fn main()->Unit = {{{()}}}\n", "other.slop": "fn pick()->usize = 1\n", "cut.slop": "fn cut( = 1\n"})
        client, before = self.start(), self.snapshot()
        for edit, message in (({"file": "lib/math.slop"}, "each edit needs either code, or old_text and new_text"),
                              ({"file": "lib/math.slop", "old_text": "x"}, "each edit needs either"),
                              ({"file": "lib/math.slop", "code": "fn a()->usize = 1", "old_text": "x", "new_text": "y"}, "each edit needs either"),
                              ({"file": "lib/math.slop", "code": " "}, "code is empty. To delete a declaration, pass its symbol"),
                              ({"file": "lib/math.slop", "code": "x*2"}, "code can't be read. line 1: expected fn or type here, found x. Only use, type and fn stand outside a function\n  > 1 | x*2\nIt has to be whole declarations, such as fn one()->usize = 1"),
                              ({"file": "lib/math.slop", "old_text": "usize", "new_text": ""}, "old_text appears 2 times in lib/math.slop, on line 2. Make it longer, or pass symbol"),
                              ({"file": "lib/math.slop", "old_text": "", "new_text": ""}, "old_text is empty"),
                              ({"file": "lib/math.slop", "old_text": "requires  x < 100", "new_text": ""}, "old_text doesn't appear in lib/math.slop"),
                              ({"file": "lib/math.slop", "old_text": "requires x<100\n\tensures", "new_text": ""}, "Only the spaces differ here:\nrequires x<100\n  ensures"),
                              ({"file": "nested.slop", "old_text": "}}", "new_text": "}\n}"}, "old_text appears 2 times"),
                              ({"symbol": "double", "old_text": "first", "new_text": ""}, "old_text doesn't appear in double in lib/math.slop"),
                              ({"file": "cut.slop", "code": "fn cut()->usize = 1"}, "cut.slop can't be read. line 1: expected a name here, found ="),
                              ({"file": "lib/math.slop", "symbol": "double", "code": "pub fn first[T](a b:T)->T = b"}, "code has no new declaration that could replace double"),
                              ({"file": "lib/math.slop", "symbol": "main", "code": ""}, "lib/math.slop doesn't declare main"),
                              ({"symbol": "gone", "code": ""}, "nothing in this project or the standard library declares gone"), ({"symbol": "Option", "code": ""}, "Option is in the standard library (std/option.slop), which slop_edit doesn't change"),
                              ({"code": "fn gone()->usize = 1"}, "nothing in this project declares gone. Pass file to say where it goes"),
                              ({"code": "fn pick()->usize = 1"}, "2 files declare pick. Pass file:\n  main.slop:3 fn pick(r:Reply)->usize\n  other.slop:1 fn pick()->usize"),
                              ({"code": "use lib.math.{double}"}, "pass the file of this edit"), ({"old_text": "a", "new_text": "b"}, "3 files have this old_text. Pass file:\n  lib/math.slop\n  main.slop"), ({"old_text": "nowhere", "new_text": "b"}, "no file of this project has this old_text"),
                              ({"file": "main.slop/x.slop", "code": "fn a()->usize = 1"}, "main.slop/x.slop can't be a file, because main.slop isn't a folder"),
                              ({"file": "gone.slop", "old_text": "a", "new_text": "b"}, "there is no file gone.slop. To make a new one, pass ./gone.slop and only code"),
                              ({"file": "math.slop", "code": "fn a()->usize = 1"}, "there is no file math.slop. Did you mean lib/math.slop? To make a new one, pass ./math.slop and only code"),
                              ({"file": "tests.tsv", "code": "fn a()->usize = 1"}, "tests.tsv is not a Slop file of this project"),
                              ({"file": ".git/x.slop", "code": "fn a()->usize = 1"}, "is not a Slop file of this project"), ({"file": "../x.slop", "code": "fn a()->usize = 1"}, "../x.slop is outside the root")):
            with self.subTest(edit=edit):
                self.assertIn(message, client.problem("edit", edits=[edit]))
        self.assertIn("two edits change the same code in lib/math.slop. Join them", client.problem("edit", edits=[{"symbol": "double", "old_text": "\n= x+x", "new_text": "\n= x"}, {"symbol": "double", "old_text": "  ensures out==x+x\n=", "new_text": "="}]))
        self.assertEqual(self.snapshot(), before)

    def test_many_matches(self):
        self.write({"many.slop": "// xxxxxxxxxx\n" * 10000})
        text = self.start().problem("edit", edits=[{"file": "many.slop", "old_text": "xx", "new_text": "x"}])
        self.assertIn("90000 times in many.slop, on lines 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 and more", text)

    def test_files_that_cannot_be_written(self):
        """Either all files are new, or none."""
        client = self.start()
        client.text("focus", symbols=["double", "main"])
        edits = [{"file": "lib/math.slop", "old_text": "double(", "new_text": "twice("}, self.whole("main.slop", MAIN.replace("double", "twice")), {"file": "a/b/c.slop", "code": "pub fn c()->usize = 1"}]
        (self.work / "main.slop").chmod(0o444)
        before = self.snapshot()
        if os.getuid():
            self.assertEqual(client.problem("edit", edits=edits), "nothing is saved. main.slop: the file is read-only\nOnce that works, pass draft 1 and no edits.")
            self.assertEqual((self.snapshot(), (self.work / "a").exists()), (before, False))
        (self.work / "main.slop").chmod(0o640)
        self.assertIn("Saved a/b/c.slop (new), lib/math.slop", client.text("edit", **({"draft": 1} if os.getuid() else {"edits": edits})))
        self.assertEqual((self.work / "main.slop").stat().st_mode & 0o777, 0o640)
        # A server that may only read says what it thinks, and saves nothing.
        client, before = self.start("--read-only"), self.snapshot()
        edits = [{"file": "lib/math.slop", "old_text": "\n= x+x", "new_text": "\n= x*2"}]
        for arguments in ({"edits": edits}, {"draft": 1}):
            self.assertTrue(client.text("edit", **arguments).startswith("Nothing is saved, because slop mcp runs with --read-only. It compiles in"))
        # Not even code that nobody has seen comes with a way to save it.
        self.assertNotIn("To save", client.text("edit", edits=[{"file": "lib/math.slop", "code": "pub fn twice(x:usize)->usize = 3"}]))
        answer = client.text("rename", symbol="twice", new_name="double")
        self.assertIn("Would rename function twice to double", answer)
        self.assertIn("Nothing is saved, because slop mcp runs with --read-only.", answer)
        self.assertEqual([row["name"] for row in client.ask("tools/list")["tools"] if "never saves anything" in row["description"]], ["slop_edit", "slop_rename"])
        self.assertEqual(self.snapshot(), before)

    def test_rename(self):
        client = self.start()
        text = client.text("rename", symbol="double", new_name="twice", dry_run=True)
        self.assertIn("Would rename function double to twice in 3 places, and everything still compiles. Nothing is saved.", text)
        self.assertEqual((self.work / "main.slop").read_text(), MAIN)
        key = client.data("rename", symbol="double", new_name="twice", dry_run=True)["revision"]
        self.write({"main.slop": MAIN + "// A note.\n"})
        self.assertIn("changed after that revision", client.problem("rename", symbol="double", new_name="twice", revision=key))
        self.assertIn("Renamed function double to twice in 3 places, and everything still compiles.\n", client.text("rename", symbol="double", new_name="twice"))
        self.assertEqual((self.work / "main.slop").read_text(), MAIN.replace("double", "twice") + "// A note.\n")
        self.assertIn("fn twice", client.text("focus", symbols=["twice"]))
        self.assertIn("isn't in this project", client.problem("rename", symbol="Option", new_name="Maybe"))

    # Checking

    def test_receipt_and_changes(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "one")
        client = self.start()
        text = client.text("receipt", file="main.slop", skip=["inputs"])
        self.assertIn("main.slop: no check failed", text)
        self.assertIn("Pass suite to run tests.", text)
        result = client.data("receipt", file="main.slop", suite="tests.tsv")
        self.assertEqual([row["path"] for row in result["modules"]], ["lib/math.slop", "main.slop"])
        self.assertEqual({row["check"]: row["status"] for row in result["checks"]}["tests"], "passed")
        self.assertIn("0 Slop files changed, no regressions", client.text("changes"))
        self.write({"lib/math.slop": MATH.replace("= x+x\n", "= x+x+1\n")})
        text = client.text("changes", strict=True)
        self.assertIn("! lib/math.slop:2 double was proved and is now known to fail", text)
        self.assertTrue(text.endswith("Pass suite to include them.\n\nslop changes --strict fails."))
        self.assertEqual(client.data("changes", strict=True)["strict"], "fails")
        self.assertIn("nowhere is not a Git revision", client.problem("changes", base="nowhere"))

    # Locked packages

    LOCKED = ("use math.calc.{answer,origin,Point}\nfn mine(n:usize)->usize = answer()+%n\nfn at()->Point = origin()\n"
              "fn main()->Unit !{io} = print_num(mine(1))\n")
    BREAKS = "a change would break its lock in slop.packages. Change the package yourself, then run slop pkg lock"

    def packages(self):
        """A server for a project with the packages of tools/test_pkg.py next to it."""
        shutil.rmtree(self.work)
        self.work = project(self.outside, {"proj/main.slop": self.LOCKED, "proj/tests.tsv": "one\tmain.slop\t\t43\\n\t\t0\n"})
        return self.start()

    def test_reading_locked_packages(self):
        client = self.packages()
        self.assertEqual([row["file"] for row in client.data("outline", find="wrapped")["files"]], ["../pkg/calc.slop"])
        text = client.text("outline", path="../pkg/calc.slop", effects=True)
        self.assertIn("4: pub fn answer()->usize !{}\n      ensures out==42", text)
        text = client.text("focus", symbols=["mine", "answer", "Bits"], suite="tests.tsv")
        for line in ("fn mine(n:usize)->usize = answer()+%n", "The tests reach all of its branches.", "../pkg/calc.slop:4-4 ", "../util/bits.slop:1-1 ",
                     "pub type Bits = {n:usize,on:Bool}", "3: pub fn number()->usize !{}"):
            self.assertIn(line, text)
        found = client.data("refs", symbol="answer")
        self.assertEqual([(row["file"], row["line"]) for row in found["references"]], [("main.slop", 1), ("main.slop", 2)])
        self.assertEqual({row["file"] for row in client.data("refs", symbol="Bits")["references"]}, {"../util/bits.slop", "../pkg/calc.slop"})
        # The definition of a name can be in a package, but nothing next to a package is part of it.
        self.write({"other.slop": "pub fn other()->usize = 1\n"}, self.outside)
        self.assertEqual(client.problem("outline", path="../other.slop"), "../other.slop is outside the root")
        self.assertIn("proved", {row["proof"] and row["proof"]["status"] for row in client.data("receipt", file="main.slop", skip=["inputs"])["functions"]})
        self.write({"main.slop": self.LOCKED.replace("= origin()", "= _")})
        text = client.text("holes", file="main.slop")
        self.assertIn("main.slop:3:18: Point in at", text)
        self.assertIn("origin()", text)

    def test_changing_a_project_with_locked_packages(self):
        client = self.packages()
        before = {path: path.read_bytes() for path in self.outside.rglob("*") if path.is_file() and self.work not in path.parents}
        client.text("focus", symbols=["mine", "at"])
        good = client.data("edit", edits=[{"symbol": "mine", "code": "fn mine(n:usize)->usize = answer()+%n+%0"}], prove=True)
        self.assertEqual((good["saved"], good["checked"]), (True, ["main.slop"]))
        bad = client.data("edit", edits=[{"symbol": "mine", "code": "fn mine(n:usize)->usize = answers()+%n"}])
        self.assertEqual((bad["saved"], [row["message"] for row in bad["problems"]]), (False, ["unknown function answers. Write answer"]))
        bad = client.data("edit", edits=[{"symbol": "at", "code": "fn at()->Point = wrapped(1)"}])
        self.assertIn("use math.calc.{wrapped}", bad["problems"][0]["message"])
        self.assertIn("Renamed function mine to ours in 2 places", client.text("rename", symbol="mine", new_name="ours"))
        for name, arguments, file in (
                ("edit", {"edits": [{"symbol": "answer", "code": "pub fn answer()->usize = 1"}]}, "../pkg/calc.slop"),
                ("edit", {"edits": [{"file": "../pkg/calc.slop", "symbol": "answer", "code": "pub fn answer()->usize = 1"}]}, "../pkg/calc.slop"),
                ("edit", {"edits": [{"file": "../util/more.slop", "code": "pub fn more()->usize = 1"}]}, "../util/more.slop"),
                ("rename", {"symbol": "answer", "new_name": "reply"}, "../pkg/calc.slop")):
            self.assertEqual(client.problem(name, **arguments).replace("../pkg/slop.packages", "slop.packages"),
                             f"{file} is in the package {'math' if 'pkg' in file else 'util'}, and {self.BREAKS}")
        self.assertEqual({path: path.read_bytes() for path in before}, before)

    def test_a_lock_that_does_not_hold(self):
        client, wrong = self.packages(), "util: expected SHA-256"
        secret = "pub fn secret_name()->usize = 1\n"
        self.write({"util/bits.slop": FILES["util/bits.slop"] + secret}, self.outside)
        # A file next to the project only counts if a lock covers what's in it.
        self.assertNotIn("secret_name", client.text("outline", find="secret_name"))
        self.assertEqual(client.problem("outline", path="../util/bits.slop"), "../util/bits.slop is outside the root")
        self.assertIn(wrong, client.problem("refs", symbol="mine"))
        self.assertIn(wrong, client.problem("receipt", file="main.slop"))
        edit = client.data("edit", edits=[{"symbol": "mine", "code": "fn mine(n:usize)->usize = answer()+%n+%0"}])
        self.assertFalse(edit["saved"])
        self.assertIn(wrong, json.dumps(edit))
        relock(self.outside)
        self.assertIn("secret_name", client.text("outline", find="secret_name"))
        self.assertTrue(client.data("edit", edits=[{"symbol": "mine", "code": "fn mine(n:usize)->usize = answer()+%n+%0"}])["saved"])

    def test_changes_in_locked_packages(self):
        client = self.packages()
        self.git("init", "-q", str(self.outside))
        self.git("add", str(self.outside))
        self.git("commit", "-qm", "one")
        self.assertIn("0 Slop files changed, no regressions", client.text("changes", suite="tests.tsv"))
        self.write({"util/bits.slop": FILES["util/bits.slop"].replace("ensures out==42", "ensures out>=42")}, self.outside)
        self.assertIn("util: expected SHA-256", client.text("changes"))
        relock(self.outside)
        text = client.text("changes", suite="tests.tsv")
        self.assertIn("! ../pkg/calc.slop:4 answer was proved and is now not proved", text)
        self.assertIn("! ../util/bits.slop:3 number has another clause: ensures out>=42.", text)

    # Only the project

    def test_nothing_outside_the_root(self):
        self.write({"secret.slop": "pub fn secret()->usize = 42\n", "far/deep.slop": "pub fn deep()->usize = 43\n", "tests.tsv": TESTS}, self.outside)
        (self.work / "link.slop").symlink_to("../secret.slop")
        (self.work / "far").symlink_to(self.outside / "far")
        (self.work / "tests.link").symlink_to("../tests.tsv")
        self.write({"uses.slop": "use link.{secret}\nfn main()->Unit = print_num(secret())\n", "far.tsv": "far\t../secret.slop\t\t\t\t0\n"})
        client = self.start()
        for path in ("../secret.slop", str(self.outside / "secret.slop"), "link.slop", "far/deep.slop", "lib/../../secret.slop", "far/../secret.slop"):
            for name, arguments in (("outline", {"path": path}), ("focus", {"symbols": ["secret"], "file": path}), ("refs", {"symbol": "secret", "file": path}), ("holes", {"file": path}),
                                    ("rename", {"symbol": "secret", "new_name": "x", "file": path}), ("receipt", {"file": path}), ("changes", {"entry": [path]}),
                                    ("edit", {"edits": [{"file": path, "code": "fn x()->usize = 1"}]}), ("edit", {"edits": [{"file": path, "old_text": "42", "new_text": "1"}]})):
                with self.subTest(path=path, name=name):
                    self.assertEqual(client.problem(name, **arguments), f"{path} is outside the root")
        for name in ("focus", "refs", "rename"):
            for symbol in ("secret", "deep"):
                arguments = {"symbols": [symbol]} if name == "focus" else {"symbol": symbol, **({"new_name": "x"} if name == "rename" else {})}
                self.assertIn(f"nothing in this project or the standard library declares {symbol}", client.problem(name, **arguments))
        for text in (client.text("outline"), client.text("focus", symbols=["main"], file="uses.slop"), client.problem("receipt", file="uses.slop"),
                     client.text("edit", edits=[{"file": "new.slop", "code": "use far.deep.{deep}\nfn main()->Unit = print_num(deep())\n"}])):
            self.assertNotRegex(text, r"\b4[23]\b|fn secret|fn deep")
        for suite, message in (("tests.link", "tests.link is outside the root"), ("../tests.tsv", "../tests.tsv is outside the root"), ("far.tsv", "far.tsv:1: ../secret.slop is outside the root")):
            self.assertEqual(client.problem("receipt", file="main.slop", suite=suite), message)
        self.assertEqual(client.problem("outline", path="a\0b"), "path can't contain a zero byte")
        self.assertIn("isn't in this project", client.problem("rename", symbol="Option", new_name="Maybe"))
        self.assertIn("there is no file std/../secret.slop", client.problem("outline", path="std/../secret.slop"))

    def test_a_folder_of_a_repository(self):
        """The root counts, even if it's only a part of a repository."""
        self.git("init", "-q", str(self.outside))
        self.write({"up.slop": "use project.lib.math.{double}\nfn main()->Unit = print_num(double(3))\n"}, self.outside)
        client = self.start("--root", str(self.work), command=None)
        self.assertNotIn("up.slop", client.text("refs", symbol="double"))
        self.assertIn("in 3 places", client.text("rename", symbol="double", new_name="twice"))

    def test_the_project_cant_choose_what_runs(self):
        for name in ("json.py", "names.py", "cover.py", "sitecustomize.py", "z3.py"):
            self.write({name: f"open({str(self.outside / 'ran')!r}, 'w').close()\n"})
        client = self.start(command=[str(ROOT / "slop"), "mcp"], PYTHON=sys.executable, PYTHONPATH=".")
        client.text("focus", symbols=["double"], callers=True)
        client.text("receipt", file="main.slop")
        client.text("rename", symbol="double", new_name="twice")
        self.assertEqual(client.close(), 0)
        # Python itself reads PYTHONPATH before the server starts, but not after the launcher.
        self.assertFalse((self.outside / "ran").exists())

    # Trouble

    def test_noise_stays_out_of_the_answers(self):
        loud = self.outside / "loud"
        loud.write_text(f'#!/bin/sh\necho "warning: noise" >&2\nprintf \'{{"jsonrpc":"2.0"}}\\n\' >&2\nexec {COMPILER} "$@"\n')
        loud.chmod(0o755)
        client = self.start("--std-root", str(COMPILER.parents[1] / "std"), SLOPC=str(loud))
        self.assertIn("fn double", client.text("outline"))
        # A compiler that fails is no news about the code, and nobody remembers what it said.
        text = loud.read_text()
        loud.write_text("#!/bin/sh\nkill -9 $$\n")
        self.write({"lib/math.slop": MATH + "// More.\n"})
        self.assertIn("lib/math.slop may declare it, but it can't be read: the compiler exited with -9", client.problem("focus", symbols=["double"]))
        loud.write_text(text)
        self.assertIn("fn double", client.text("focus", symbols=["double"]))
        self.assertIn("type mismatch", client.text("edit", edits=[{"symbol": "pick", "old_text": "0", "new_text": "true"}]))
        client.tool("receipt", file="main.slop")
        self.assertEqual(client.ask("ping"), {})
        self.assertEqual(client.close(), 0)

    def test_long_messages(self):
        client = self.start()
        head, tail = b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":"', b'"}}'
        for text in (b"a", b"\\n"):
            body = (text * (16 << 20))[:(16 << 20) - len(head) - len(tail)]
            client.write(head + body[:len(body) // 2 * 2].ljust(len(body), b"a") + tail)
            self.assertEqual(client.read(), {"jsonrpc": "2.0", "id": 1, "result": {}})
        client.write(head + b"a" * len(body) + b"a" + tail)
        self.assertEqual(client.read()["error"]["message"], "a message can have at most 16777216 bytes")
        if os.path.exists("/proc/self/status"):
            peak = next(int(line.split()[1]) for line in Path(f"/proc/{client.process.pid}/status").read_text().splitlines() if line.startswith("VmHWM"))
            self.assertLess(peak, 400_000)
        # A long line in an answer is cut, not left out.
        self.write({"long.slop": 'fn long()->Unit = print_line("' + "abcdefghi " * 4000 + '")\n'})
        text = client.text("focus", symbols=["long"])
        self.assertIn("abcdefghi abcdefghi", text)
        self.assertLess(len(text), 31_000)

    def test_a_socket(self):
        """A client can use one socket for both directions, and close it without reading."""
        ours, theirs = socket.socketpair()
        with theirs, tempfile.TemporaryFile() as log:
            process = subprocess.Popen([sys.executable, str(ROOT / "tools/mcp_server.py")], cwd=self.work, stdin=theirs, stdout=theirs, stderr=log, env={**os.environ, "SLOPC": str(COMPILER)})
            with ours:
                ours.sendall(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n' * 50)
                time.sleep(1)
            self.assertEqual(process.wait(20), 0)
            log.seek(0)
            self.assertEqual(log.read(), b"")

    def test_a_header_in_the_project(self):
        self.write({"runtime.h": "#error mine\n", "integers.h": "#error mine\n"})
        self.assertIn("No test reaches", self.start().text("focus", symbols=["pick"], suite="tests.tsv"))

    def test_a_log_that_nobody_reads(self):
        read, write = os.pipe()
        os.set_blocking(write, False)
        while True:
            try:
                os.write(write, b"x" * 512)
            except BlockingIOError:
                break
        os.set_blocking(write, True)
        gone, lost = os.pipe()
        os.close(gone)
        for name, log in (("full", open(write, "wb")), ("gone", open(lost, "wb")), ("disk", open("/dev/full", "wb") if os.path.exists("/dev/full") else tempfile.TemporaryFile())):
            with self.subTest(log=name):
                client = self.start(log=log)
                for _ in range(2):
                    self.assertIn("fn double", client.text("outline"))
                self.assertEqual(client.close(), 0)
        os.close(read)
        client = self.start(command=["sh", "-c", 'exec "$@" 2>&-', "sh", sys.executable, str(ROOT / "tools/mcp_server.py")])
        self.assertIn("fn double", client.text("outline"))
        self.assertEqual(client.close(), 0)

    def running(self, client):
        """Start a call that never ends, and wait for its program."""
        self.write({"forever.slop": FOREVER, "forever.tsv": "forever\tforever.slop\t\t\t\t0\n"})
        client.send("tools/call", {"name": "slop_receipt", "arguments": {"file": "forever.slop", "suite": "forever.tsv", "skip": ["proof", "inputs"]}}, "slow")
        time.sleep(1)
        # A long call doesn't hold up anything else.
        self.assertEqual(client.ask("ping"), {})
        self.assertIsNone(client.process.poll())

    def test_cancel(self):
        client = self.start()
        self.running(client)
        client.send("tools/call", {"name": "slop_outline", "arguments": {}}, "next")
        client.send("tools/call", {"name": "slop_outline", "arguments": {}}, "never")
        client.send("tools/call", {"name": "slop_outline", "arguments": {}}, "never")
        self.assertEqual(client.read()["error"]["message"], "another call with this id isn't done yet")
        for id in ("never", "slow"):
            client.send("notifications/cancelled", {"requestId": id})
        self.assertEqual(client.read(20)["id"], "next")
        self.assertIn("fn double", client.text("outline"))
        self.assertEqual(client.close(), 0)

    def test_an_edit_that_misuses_the_library(self):
        client = self.start("--std-root", str(ROOT / "std"))
        text = "use std.parse.{try_parse_num}\nfn main()->Unit = match try_parse_num[Bool](\"1\") { Ok(n) => (), Err(e) => () }\n"
        # The mistake is in the library, which isn't a part of the project.
        self.assertRegex(client.text("edit", edits=[{"file": "new.slop", "code": text}]), r"(?s)\nstd/parse\.slop:\d+:\d+: type mismatch.*\n +\d+ \| ")
        [row] = client.data("edit", edits=[{"file": "new.slop", "code": text}])["problems"]
        self.assertEqual((row["file"], row["program"], row["on_disk"]), ("std/parse.slop", "new.slop", False))

    def test_an_edit_below_a_folder_with_the_same_file(self):
        self.write({"sub/lib/math.slop": "pub fn double(x y:usize)->usize = x+y\n", "sub/main.slop": "use lib.math.{double}\nfn main()->Unit = print_num(double(1,2))\n"})
        client = self.start()
        self.assertIn("It compiles in sub/main.slop.", client.text("edit", edits=[{"file": "sub/main.slop", "old_text": "1,2", "new_text": "3,4"}]))

    def test_a_call_at_the_very_end(self):
        """If the server ends just as the worker takes a call, nobody would stop what that call starts."""
        done = subprocess.run([sys.executable, "-c", LATE, ROOT / "tools"], cwd=self.work, env=dict(os.environ, SLOPC=str(COMPILER)), capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "ended\n", ""))

    def test_the_end(self):
        temporary = self.outside / "temporary"
        temporary.mkdir()
        # Whoever closes the input still gets every answer.
        client = self.start()
        for id in range(3):
            client.send("tools/call", {"name": "slop_focus", "arguments": {"symbols": ["main"]}}, id)
        client.process.stdin.close()
        self.assertEqual([client.read()["id"] for _ in range(3)], [0, 1, 2])
        self.assertIsNone(client.read())
        self.assertEqual(client.process.wait(20), 0)
        # A client that doesn't read its answers can't hold up the end.
        client = self.start()
        for id in range(60):
            client.send("tools/list", id=id)
        time.sleep(1)
        client.process.send_signal(signal.SIGTERM)
        self.assertEqual(client.process.wait(20), 143)
        # Neither can a signal right after a client that's gone. The copies of the project still go away.
        client = self.start(TMPDIR=str(temporary))
        self.running(client)
        client.process.stdout.close()
        client.process.stdin.close()
        time.sleep(.3)
        client.process.send_signal(signal.SIGTERM)
        client.process.wait(20)
        self.assertEqual(list(temporary.iterdir()), [])
        # Nor does a signal while the server waits for the last answers. It could make Python 3.11 think that a thread was done.
        client = self.start(TMPDIR=str(temporary))
        self.running(client)
        client.process.stdin.close()
        time.sleep(.5)
        client.process.send_signal(signal.SIGTERM)
        self.assertEqual(client.process.wait(20), 143)
        self.assertEqual(list(temporary.iterdir()), [])
        # A signal or a client that's gone stops the running commands, and they clean up.
        client = self.start(TMPDIR=str(temporary))
        self.running(client)
        client.process.send_signal(signal.SIGTERM)
        self.assertEqual(client.process.wait(20), 143)
        self.assertEqual(list(temporary.iterdir()), [])
        client = self.start(TMPDIR=str(temporary))
        self.running(client)
        client.process.stdout.close()
        client.process.stdin.close()
        client.process.wait(20)
        self.assertEqual(list(temporary.iterdir()), [])

    def test_stopping_the_c_compiler(self):
        slow = self.outside / "cc"
        slow.write_text(f"#!/bin/sh\necho $$ >> '{self.outside / 'started'}'\nexec sleep 60\n")
        slow.chmod(0o755)
        temporary = self.outside / "temporary"
        temporary.mkdir()
        client = self.start(CC=str(slow), TMPDIR=str(temporary))
        for stop in ("cancel", "signal"):
            (self.outside / "started").unlink(missing_ok=True)
            client.send("tools/call", {"name": "slop_focus", "arguments": {"symbols": ["pick"], "suite": "tests.tsv"}}, stop)
            end = time.monotonic() + 30
            while not (self.outside / "started").exists() and time.monotonic() < end:
                time.sleep(.05)
            time.sleep(.2)
            started = time.monotonic()
            if stop == "cancel":
                client.send("notifications/cancelled", {"requestId": stop})
                self.assertIn("fn double", client.text("outline"))
            else:
                client.process.send_signal(signal.SIGTERM)
                self.assertEqual(client.process.wait(20), 143)
            self.assertLess(time.monotonic() - started, 15)
            for number in map(int, (self.outside / "started").read_text().split()):
                with self.assertRaises(ProcessLookupError):
                    os.kill(number, 0)
        self.assertEqual(list(temporary.iterdir()), [])

    def test_changes_affected(self):
        self.write({"other.slop": "fn main()->Unit = print_num(9)\n",
                    "tests.tsv": TESTS + "nine\tother.slop\t\t9\\n\t\t0\n"})
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "initial")
        # Modify lib/math.slop, which main.slop imports but other.slop does not.
        self.write({"lib/math.slop": MATH.replace("x+x", "2*x")})
        client = self.start()
        data = client.data("changes", affected=True, suite="tests.tsv")
        self.assertEqual(data["files"], ["lib/math.slop"])
        self.assertIs(data["tested"], False)
        self.assertEqual([row["name"] for row in data["affected_tests"]], ["four"])
        self.assertEqual(data["affected_tests"][0]["changed"], ["lib/math.slop"])
        self.assertEqual([row["file"] for row in data["stale_checks"]], ["main.slop"])
        self.assertEqual(data["stale_checks"][0]["changed"], ["lib/math.slop"])
        text = client.text("changes", affected=True, suite="tests.tsv")
        self.assertIn("Stale checks", text)
        self.assertIn("Affected tests", text)
        self.assertIn("four", text)
        self.assertNotIn("nine", text)
        # Mutually exclusive with strict.
        self.assertEqual(client.problem("changes", affected=True, strict=True), "affected and strict cannot be used together")
        self.assertEqual(client.close(), 0)

    def test_edit_fmt(self):
        client = self.start()
        client.text("focus", symbols=["double"])
        # Whitespace-only messy edit that formats back to disk is detected as unchanged.
        same_messy = "pub fn double( x:usize )->usize\n  requires x<100\n  ensures out==x+x\n= x + x"
        self.assertEqual(client.text("edit", edits=[{"file": "lib/math.slop", "code": same_messy}], fmt=True), "The files already say exactly that.")
        # Real messy edit is formatted canonically before verification and atomic save.
        messy = "pub fn double( x:usize )->usize\n  requires x < 100\n  ensures out == x+x\n= 2 * x"
        result = client.data("edit", edits=[{"file": "lib/math.slop", "code": messy}], fmt=True)
        self.assertTrue(result["saved"])
        self.assertTrue(result["formatted"])
        on_disk = (self.work / "lib/math.slop").read_bytes()
        expected = subprocess.check_output([ROOT / "build/slop-fmt"], input=on_disk)
        self.assertEqual(on_disk, expected)
        self.assertIn("pub fn double(x:usize)->usize", on_disk.decode())
        self.assertIn("= 2*x", on_disk.decode())
        # Text output mentions formatting when saved.
        text = client.text("edit", edits=[{"file": "lib/math.slop", "old_text": "= 2*x", "new_text": "= x + x"}], fmt=True)
        self.assertIn("Formatted and compiles", text)
        self.assertIn("= x+x", (self.work / "lib/math.slop").read_text())
        # Dry run with fmt=True does not write to disk, but saving the draft writes formatted bytes.
        before = self.snapshot()
        draft_res = client.data("edit", edits=[{"file": "lib/math.slop", "old_text": "= x+x", "new_text": "= 2 * x"}], dry_run=True, fmt=True)
        self.assertFalse(draft_res["saved"])
        self.assertTrue(draft_res["formatted"])
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(client.data("edit", draft=draft_res["draft"])["saved"])
        self.assertIn("= 2*x", (self.work / "lib/math.slop").read_text())
        # Atomic rollback when compiler check fails with fmt=True.
        before = self.snapshot()
        bad_type = client.data("edit", edits=[{"file": "lib/math.slop", "old_text": "= 2*x", "new_text": "= true"}], fmt=True)
        self.assertFalse(bad_type["saved"])
        self.assertEqual(self.snapshot(), before)
        # Atomic rollback when formatting fails (syntax error in multi-file edit touches neither file!).
        before = self.snapshot()
        bad_fmt = client.tool("edit", edits=[
            {"file": "main.slop", "old_text": "No => 0", "new_text": "No => 1"},
            {"file": "lib/math.slop", "old_text": "= 2*x", "new_text": "= (x+x"},
        ], fmt=True, format="json")
        self.assertTrue(bad_fmt["isError"])
        self.assertEqual(bad_fmt["structuredContent"]["error"], "format_failed")
        self.assertTrue(bad_fmt["structuredContent"].get("draft"))
        self.assertEqual(self.snapshot(), before)
        # Fixing the draft and re-running with fmt=True saves both files cleanly.
        fix_draft = bad_fmt["structuredContent"]["draft"]
        fixed = client.data("edit", draft=fix_draft, edits=[{"file": "lib/math.slop", "old_text": "= (x+x", "new_text": "= x + x"}], fmt=True)
        self.assertTrue(fixed["saved"])
        self.assertIn("No => 1", (self.work / "main.slop").read_text())
        self.assertIn("= x+x", (self.work / "lib/math.slop").read_text())
        # Atomic rollback when formatter binary itself fails/is missing.
        before = self.snapshot()
        script = f"import sys; sys.path.insert(0, {str(ROOT / 'tools')!r}); import fmt, mcp_server; fmt.FORMATTER = '/nonexistent/slop-fmt'; sys.exit(mcp_server.main())"
        broken_client = self.start(command=[sys.executable, "-c", script])
        err = broken_client.tool("edit", edits=[{"file": "lib/math.slop", "old_text": "= x+x", "new_text": "= 2*x"}], fmt=True, format="json")
        self.assertTrue(err["isError"])
        self.assertEqual(err["structuredContent"]["error"], "format_failed")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(broken_client.close(), 0)
        self.assertEqual(client.close(), 0)

    def test_starting(self):
        for options, message in ((("--root", "nowhere"), "--root needs a folder, and nowhere is not one"), (("--root", ""), "--root needs a folder, and an empty path is not one"),
                                 (("--std-root", "lib"), "cannot find Slop's standard library")):
            done = subprocess.run([ROOT / "slop", "mcp", *options], cwd=self.work, capture_output=True, text=True, input="", env={**os.environ, "SLOPC": str(COMPILER), "PYTHON": sys.executable})
            self.assertEqual((done.returncode, done.stdout), (2, ""))
            self.assertIn(message, done.stderr)


if __name__ == "__main__":
    unittest.main()
