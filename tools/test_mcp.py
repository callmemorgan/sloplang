import hashlib
import json
import os
from pathlib import Path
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

    def close(self):
        with self.process:
            self.process.stdin.close()
            code = self.process.wait(60)
        self.log.close()
        return code


class McpTests(unittest.TestCase):
    maxDiff = None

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
        self.assertEqual((hello["protocolVersion"], hello["capabilities"], hello["serverInfo"]["name"]), ("2025-03-26", {"tools": {"listChanged": False}}, "slop"))
        client.send("notifications/initialized")
        self.assertEqual(client.ask("ping"), {})
        self.assertEqual(client.ask("initialize", {"protocolVersion": "1999-01-01"})["protocolVersion"], "2025-11-25")
        tools = {tool["name"]: tool for tool in client.ask("tools/list")["tools"]}
        self.assertEqual(sorted(tools), ["slop_changes", "slop_focus", "slop_holes", "slop_outline", "slop_preview_edit", "slop_receipt", "slop_refs", "slop_rename"])
        for tool in tools.values():
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertLessEqual(set(tool["inputSchema"].get("required", ())), set(tool["inputSchema"]["properties"]))
        self.assertEqual([name for name, tool in tools.items() if tool["annotations"]["readOnlyHint"]], ["slop_outline", "slop_refs", "slop_holes", "slop_preview_edit"])
        self.assertEqual(client.close(), 0)

    def test_what_an_agent_pays_before_its_first_call(self):
        client = self.start()
        told = client.ask("initialize", {})["instructions"]
        tools = [{key: tool[key] for key in ("name", "description", "inputSchema")} for tool in client.ask("tools/list")["tools"]]
        # Every session of every agent reads this, even if it never calls a tool.
        self.assertLess(len(told) + len(json.dumps(tools, separators=(",", ":"))), 4_000)
        shown = json.dumps(tools)
        for word in ("additionalProperties", "minItems", "maxItems", "minimum", "rare", "format", "strict", "entry"):
            self.assertNotIn(f'"{word}"', shown)
        # What isn't listed works anyway, and a wrong call says so.
        self.assertEqual(client.data("outline", path="main.slop")["files"][0]["file"], "main.slop")
        self.assertIn("It takes base, head, suite, strict, entry, format", client.problem("changes", nope=1))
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
                                         ("preview_edit", {"edits": [{"file": "a\0b.slop", "content": ""}]}, "edits[0].file can't contain a zero byte"),
                                         ("outline", {"format": "xml"}, "format has to be one of text, json"), ("outline", {"root": "/"}, "the call has no root. It takes path, effects, format"),
                                         ("receipt", {"file": "main.slop", "skip": ["types"]}, "skip[0] has to be one of proof, tests, inputs"),
                                         ("preview_edit", {"edits": [{"file": "main.slop", "mode": 1}]}, "edits[0] has no mode. It takes file, revision, content, old_text, new_text, symbol, body"),
                                         ("rename", {"symbol": "pick", "new_name": "x", "line": 3}, "a position needs file, line and column"),
                                         ("rename", {"symbol": "pick", "new_name": "x", "dry_run": False}, "pass the revision that the dry run gave you")):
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
            f"broken.slop (revision {revision('fn main( = 3' + chr(10))}): line 1: expected identifier", "  > 1 | fn main( = 3", f"lib/math.slop (revision {revision(MATH)})", "  2: pub fn double(x:usize)->usize",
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
            "What these use:", "main.slop", "  2: type Reply = Yes(usize) | No", "Also in lib/math.slop:", "  6: pub fn first[T](a b:T)->T", "Also in main.slop:", "  use lib.math.{double}", "",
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
        self.assertTrue(client.text("focus", symbols=["main"]).endswith("\n\nAlso uses pick, Reply, double, with signatures as shown before.\nAlso in main.slop: nothing new."))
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
        self.assertIn("Would rename function double to twice", client.text("rename", symbol="app.math.double", new_name="twice"))
        self.assertIn("fn tool", client.text("outline", path="deep/tool.slop"))
        self.assertIn("app/deep/tool.slop", client.text("outline", path="deep"))
        self.assertIn("fn tool", client.text("focus", symbols=["tool"], file="tool.slop"))
        self.assertEqual(client.problem("outline", path="math.slop"), "2 files end with math.slop:\n  app/math.slop\n  lib/math.slop")
        for name, message in (("app.math.treble", "nothing in app/math.slop declares treble"), ("other.math.double", "nothing with a path like that declares double. double is in app/math.slop and lib/math.slop"),
                              ("math.slop.pick", "nothing in app/math.slop or lib/math.slop declares pick. pick is in main.slop"), ("Reply.Perhaps", "Reply has no Perhaps. It has Yes, "),
                              ("find_byte", "find_byte is built into the language, so no file declares it"), ("Vec", "Vec is built into the language, so no file declares it"), ("match", "match is a keyword"),
                              ("nofile.pick", "nothing in this project or the standard library declares nofile. pick is in main.slop"), ("no.file.main", "nothing with a path like that declares main. main is in main.slop"),
                              ("no.file.find_byte", "find_byte is built into the language"), ("..", "nothing with a path like that declares ")):
            self.assertIn(message, client.problem("focus", symbols=[name]))
        for name, file, message in (("math.double", "main.slop", "nothing in main.slop declares double. double is in app/math.slop and lib/math.slop"), ("half", "main.slop", "nothing in main.slop declares half")):
            self.assertIn(message, client.problem("focus", symbols=[name], file=file))
        # A path and a file together mean the same as each alone.
        self.assertIn("app/math.slop:1:8: function double", client.text("refs", symbol="app.math.double", file="app/math.slop"))
        self.assertIn("app/math.slop:1:8: function double", client.text("refs", symbol="math.double", file="app/math.slop"))
        self.assertIn("Would rename function double to twice", client.text("rename", symbol="app.math.double", new_name="twice", file="app/math.slop"))
        # A function can have the name of a file, and a file can have a dot in its name.
        self.write({"run.slop": "pub fn split(x:usize)->usize = x\nfn broken( = 1\n", "tool2.slop": "fn run()->usize = 1\nfn main()->Unit = print_num(run())\n", "x.y.slop": "fn odd()->usize = 1\nfn main()->Unit = print_num(odd())\n"})
        self.assertIn("run.slop may declare it, but it can't be read: line 2: expected identifier", client.problem("focus", symbols=["run.split"]))
        self.assertIn("x.y.slop:1-1", client.text("focus", symbols=["x.y.slop:odd"]))
        self.assertEqual(client.problem("focus", symbols=["one", "app.math.two"]).splitlines(), ["nothing in this project or the standard library declares one", "nothing in app/math.slop declares two"])
        self.assertIn("Did you mean app/deep/tool.slop?", client.problem("preview_edit", edits=[{"file": "tool.slop", "revision": "0" * 16, "old_text": "a", "new_text": "b"}]))

    def test_what_is_nearby(self):
        """Code right next to a function is the likeliest to help with an edit."""
        names = ", ".join(["alpha", "beta", "gamma"] * 12)
        begin = f"use lib.math.{{double,\n  first}}\n// {names}\n"
        self.write({"far.slop": "use std.option.{Option}\n" + begin + "".join(f"fn f{index}(x:usize)->usize = x\n" for index in range(30)) + "fn main()->Unit = { let n=double(1) }\n"})
        client = self.start()

        def nearby(name, **more):
            return client.text("focus", symbols=[name], **more).partition("Also in far.slop:\n")[2].splitlines()

        def line(index):
            return f"  {index + 5}: fn f{index}(x:usize)->usize"
        # A function that needs no import still gets the last one, because a new one can go there.
        imports = ["  use lib.math.{double,", "    first}", "  and 1 more use line"]
        self.assertEqual(nearby("f15"), [*imports, *map(line, (*range(7, 15), 16, 17)), "  and 19 more, which slop_outline shows"])
        self.assertEqual(nearby("f16"), [line(18), "  and 10 as shown before", "  and 19 more, which slop_outline shows"])
        self.assertIn("\nAlso in far.slop: nothing new.", client.text("focus", symbols=["f16"]))
        self.assertEqual(nearby("f1", include_seen=True), [*imports, *map(line, (0, *range(2, 11))), "  and 19 more, which slop_outline shows"])
        self.assertEqual(nearby("f29", include_seen=True), [*imports, *map(line, range(19, 29)), "  and 19 more, which slop_outline shows"])
        found, = client.data("focus", symbols=["main"], file="far.slop")["symbols"]
        self.assertEqual((found["imports"], [row["name"] for row in found["nearby"]]), (["use lib.math.{double,\n  first}"], [f"f{index}" for index in range(20, 30)]))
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
        self.assertIn("\nAlso in a.slop: nothing new.", client.text("focus", symbols=["a"]))
        # Nobody can compare a line that was cut.
        self.write({"a.slop": f"use wide.{{{','.join(names)}}}\nfn b()->usize = name_3()\nfn c()->usize = name_4()\n"})
        self.assertIn("  use wide.{name_3 ...} is cut here", client.text("focus", symbols=["b"]))
        self.assertIn("  use wide.{name_4 ...} is cut here", text := client.text("focus", symbols=["c"]))
        self.assertNotIn("gone", text)
        self.assertIn("\nAlso in a.slop: nothing new.", client.text("focus", symbols=["b"]))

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
        now = revision((self.work / "uses.slop").read_text())
        self.assertIn("It compiles. Checked types, ownership and effects in uses.slop", client.text("preview_edit", edits=[{"file": "uses.slop", "revision": now, "old_text": "inner()+", "new_text": "inner()*"}]))
        self.assertIs(client.data("preview_edit", edits=[{"file": "shown/new.slop", "content": "pub fn more()->usize = 1\n"}])["compiles"], True)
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

    def test_files_that_cannot_be_read(self):
        self.write({"big.slop": "// " + "x" * (5 << 20) + "\n", "locked.slop": "fn locked()->usize = 1\n"})
        (self.work / "locked.slop").chmod(0)
        client = self.start()
        text = client.text("outline")
        self.assertIn("big.slop: files over 4 MiB are left out", text)
        self.assertIn("fn double", text)
        self.assertIn("big.slop: files over 4 MiB are left out", client.text("outline", path="big.slop"))
        self.assertIn("\n  big.slop may declare it, but it can't be read: files over 4 MiB are left out", client.problem("focus", symbols=["locked_up"]))
        text = client.text("preview_edit", edits=[{"file": "lib/math.slop", "revision": revision(MATH), "symbol": "double", "body": "x*2"}])
        self.assertTrue(text.startswith("It compiles, but not everything was checked."))
        self.assertIn("Not checked: big.slop: files over 4 MiB are left out", text)
        if os.getuid():
            self.assertIn("Not checked: locked.slop: Permission denied", text)
            self.assertIn("locked.slop: Permission denied", client.text("outline"))
            self.write({"open.slop": "fn locked()->usize = 2\n"})
            self.assertIn("locked.slop: not searched. Permission denied", client.text("focus", symbols=["locked"]))

    # Changing

    def test_new_bodies(self):
        text = "fn a(x:usize)->usize\n  ensures (out==x+1) // = here\n= ((x)+1) // old\nfn b()->usize = (\n  2\n) fn main()->Unit = print_num(a(b()))\n"
        self.write({"body.slop": text})
        client = self.start()
        for symbol, body, wanted in (("a", " = 1+x ", text.replace("((x)+1)", "1+x")), ("a", "1+x // new", text.replace("((x)+1)", "1+x // new\n")), ("b", "3 // three\n", text.replace("(\n  2\n)", "3 // three\n")),
                                     ("b", "{\n  // two\n  2\n}", text.replace("(\n  2\n)", "{\n  // two\n  2\n}"))):
            with self.subTest(body=body):
                result = client.data("preview_edit", edits=[{"file": "body.slop", "revision": revision(text), "symbol": symbol, "body": body}])
                self.assertEqual((result["compiles"], result["edited"][0]["revision_if_saved"]), (True, revision(wanted)))
        self.assertIs(client.data("preview_edit", edits=[{"file": "body.slop", "revision": revision(text), "symbol": "b", "body": "\u00a02"}])["compiles"], False)

    def test_generic_functions_that_nothing_uses(self):
        """The compiler doesn't check them, so an edit that can matter to one isn't fully checked."""
        self.write({"lib/pair.slop": "pub type Pair = {first:usize,second:usize}\npub fn first[T](a b:T)->T = a\npub fn helper()->usize = 1\nfn own(first:usize)->usize = first\n",
                    "lib/gen.slop": "use lib.pair.{Pair,helper}\npub fn g[T](x:T,p:Pair)->usize = p.first\npub fn h[T](x:T)->usize = helper()\npub fn k(first:usize)->usize = first\n",
                    "gen.slop": "use lib.pair.{Pair,helper}\nuse lib.gen.{k}\nfn main()->Unit = {\n  let first=Pair(1,2).first\n  print_num(k(first)+helper())\n}\n"})
        client = self.start()
        text = (self.work / "lib/pair.slop").read_text()
        for old, new, names in (("{first:usize", "{third:usize", None), ("second:usize", "other:usize", ["lib/gen.slop: g"]), ("T = a", "T = b", ["lib/pair.slop: first"]), ("->usize = 1", "->usize = 2", ["lib/gen.slop: h"])):
            result = client.data("preview_edit", edits=[{"file": "lib/pair.slop", "revision": revision(text), "old_text": old, "new_text": new}])
            self.assertEqual(result["compiles"], names is not None)
            if names:
                self.assertEqual([row["file"] + row["message"].replace("the compiler skips generic functions that nothing uses", "") for row in result["unchecked"]], names)

        # The same name can come from another file after an edit.
        self.write({"lib/other.slop": "pub fn helper()->Bool = true\n", "one.slop": "use lib.pair.{helper}\nfn only[T](x:T)->usize = helper()\nfn main()->Unit = ()\n"})
        result = client.data("preview_edit", edits=[{"file": "one.slop", "revision": revision((self.work / "one.slop").read_text()), "old_text": "lib.pair", "new_text": "lib.other"}])
        self.assertEqual(result["unchecked"], [{"file": "one.slop", "message": "the compiler skips generic functions that nothing uses: only"}])

    def test_programs_that_cannot_be_checked(self):
        """An edit can matter to a program that nobody can compile."""
        self.write({"lost.slop": "use gone.x.{x}\nuse lib.math.{double}\nfn main()->Unit = print_num(double(x()))\n", "above.slop": "use project.lib.math.{double}\nfn main()->Unit = print_num(double(1))\n"})
        client = self.start()
        edit = {"file": "lib/math.slop", "revision": revision(MATH), "old_text": "(x:usize)", "new_text": "(x:u32)"}
        rows = client.data("preview_edit", edits=[edit])["problems"]
        self.assertEqual([(row["file"], row["line"], row["message"], row["on_disk"]) for row in rows if row["file"] in ("lost.slop", "above.slop")],
                         [("above.slop", 1, "cannot find project.lib.math", True), ("lost.slop", 1, "cannot find gone.x", True)])
        (self.work / "lost.slop").unlink()
        (self.work / "above.slop").unlink()
        self.write({"big.slop": "// " + "x" * (5 << 20) + "\n"})
        edits = [{"file": "lib/math.slop", "revision": revision(MATH), "symbol": "double", "body": "x*2"}]
        result = client.data("preview_edit", edits=edits, prove=True)
        self.assertEqual((result["compiles"], result["regressions"], result["passed"], [row["file"] for row in result["unchecked"]]), (True, 0, False, ["big.slop"]))
        self.assertIn("Not checked\n! big.slop after the change: files over 4 MiB are left out", client.text("preview_edit", edits=edits, prove=True))

    def test_the_same_mistake_somewhere_else(self):
        same = "fn a()->usize = {\n  true\n}\nfn b()->usize = {\n  1\n}\nfn main()->Unit = print_num(a()+b())\n"
        broken = "use lib.g.{g}\nfn main()->Unit = print_num(g(1==1))\n"
        self.write({"same.slop": same, "lib/g.slop": "pub fn g[T:Copy](x:T)->usize = x+1\n", "one.slop": broken, "two.slop": broken.replace("1==1", "1")})
        client = self.start()
        content = same.replace("  1\n", "  2\n").replace("true", "1").replace("  2\n", "  true\n")
        answer = client.text("preview_edit", edits=[{"file": "same.slop", "revision": revision(same), "content": content}])
        self.assertIn("same.slop:5:3: type mismatch (expected usize, got Bool)\n", answer)
        answer = client.text("preview_edit", edits=[{"file": "two.slop", "revision": revision(broken.replace("1==1", "1")), "content": broken}, {"file": "one.slop", "revision": revision(broken), "content": broken + "// More.\n"}])
        self.assertTrue(answer.startswith("It doesn't compile. "))
        self.assertEqual(answer.count("lib/g.slop:1:32: type mismatch (expected usize, got Bool)"), 2)
        self.assertIn(", as used by two.slop\n", answer)

    def test_a_program_that_becomes_a_library(self):
        text = "fn helper(n:usize)->usize = n*2\nfn main()->Unit = print_num(helper(2))\n"
        self.write({"run.slop": text, "draft.slop": "use lib.math.{double}\nfn draft()->usize = double(1)+1\n"})
        client = self.start()
        edits = [{"file": "run.slop", "revision": revision(text), "old_text": "fn main()", "new_text": "pub fn start()"}, {"file": "app.slop", "content": "use run.{start}\nfn main()->Unit = start()\n"}]
        self.assertTrue(client.text("preview_edit", edits=edits).startswith("It compiles. Checked types, ownership and effects in app.slop"))
        # Nothing can import a file with only private functions, but an edit can break it.
        answer = client.text("preview_edit", edits=[{"file": "lib/math.slop", "revision": revision(MATH), "content": "pub fn double(x:usize)->Bool = true\n"}])
        self.assertIn("draft.slop:2:21: type mismatch", answer)

    def test_preview_edit(self):
        client = self.start()
        now = revision(MATH)
        text = client.text("preview_edit", edits=[{"file": "lib/math.slop", "revision": now, "symbol": "double", "body": "= x+x+1"}])
        self.assertEqual(text.splitlines(), [
            "It compiles. Checked types, ownership and effects in lib/math.slop, main.slop, with everything they import. Contracts, proofs and tests weren't checked. Nothing is saved."])
        text = client.text("preview_edit", edits=[{"file": "lib/math.slop", "revision": now, "symbol": "double", "body": "x+x+1"}], prove=True)
        self.assertIn("It compiles.", text)
        self.assertIn("Nothing is saved. Compared with the files on disk: 1 regression", text)
        self.assertIn("! lib/math.slop:2 double was proved and is now known to fail", text)
        result = client.data("preview_edit", edits=[{"file": "lib/math.slop", "revision": now, "old_text": "x+x\npub", "new_text": "true\npub"}])
        self.assertEqual((result["compiles"], result["saved"]), (False, False))
        self.assertEqual([(row["file"], row["line"], row["message"], row["on_disk"]) for row in result["problems"]], [("lib/math.slop", 5, "type mismatch (expected usize, got Bool)", False)])
        # A program that doesn't change can break too. Several edits belong together.
        edits = [{"file": "lib/math.slop", "revision": now, "old_text": "double(", "new_text": "twice("}]
        self.assertIn("main.slop:1:15: ", client.text("preview_edit", edits=edits))
        edits += [{"file": "main.slop", "revision": revision(MAIN), "old_text": "{double}", "new_text": "{twice}"}, {"file": "main.slop", "old_text": "double(2)", "new_text": "twice(2)"}]
        result = client.data("preview_edit", edits=edits)
        self.assertEqual((result["compiles"], result["problems"]), (True, []))
        self.assertEqual(client.data("preview_edit", edits=[{"file": "lib/new.slop", "content": "pub fn one()->usize = 1\n"}])["checked"], ["lib/new.slop"])
        # A syntax error comes with the lines around it, any other mistake only with its own.
        text = client.text("preview_edit", edits=[{"file": "main.slop", "revision": revision(MAIN), "content": "fn main()->Unit = {\n  let x=\n  print_num(1)\n  let\n}\n"}])
        self.assertIn("It doesn't compile.", text)
        self.assertIn("\nmain.slop:5:1: expected identifier\n    3 |   print_num(1)\n    4 |   let\n  > 5 | }", text)
        text = client.text("preview_edit", edits=[{"file": "lib/math.slop", "revision": now, "symbol": "double", "body": "true"}], prove=True)
        self.assertIn("It doesn't compile. The compiler stops at the first mistake in each program, so there can be more. Nothing is saved.\nlib/math.slop:5:3: type mismatch (expected usize, got Bool)\n    5 | = true", text)
        self.assertIs(client.data("preview_edit", edits=[{"file": "lib/math.slop", "revision": now, "symbol": "double", "body": "true"}], prove=True)["compiles"], False)
        # An edit that was saved in the meantime is worth checking too.
        result = client.data("preview_edit", edits=[{"file": "main.slop", "revision": revision(MAIN), "content": MAIN}])
        self.assertEqual((result["compiles"], result["checked"]), (True, ["main.slop"]))
        self.assertIn("These edits don't change anything. It compiles.", client.text("preview_edit", edits=[{"file": "main.slop", "revision": revision(MAIN), "content": MAIN}]))
        self.assertEqual({path: path.read_text() for path in self.work.rglob("*") if path.is_file()},
                         {self.work / "lib/math.slop": MATH, self.work / "main.slop": MAIN, self.work / "tests.tsv": TESTS})

    def test_mistakes_that_were_there_before(self):
        text = "fn main()->Unit = {\n  shout()\n  print_num(1)\n}\n"
        self.write({"old.slop": text})
        client = self.start()
        answer = client.text("preview_edit", edits=[{"file": "old.slop", "revision": revision(text), "old_text": "(1)", "new_text": "(2)"}])
        self.assertTrue(answer.startswith("It doesn't compile, but neither do the files on disk."))
        self.assertIn("The compiler stops at the first mistake", answer)
        self.assertIn("old.slop:2:3: unknown function shout (also on disk)\n    2 |   shout()", answer)
        # The place can move. Another mistake of the same kind is a new one.
        text = "fn one()->usize = true\nfn two()->usize = 2\nfn main()->Unit = print_num(one()+two())\n"
        self.write({"old.slop": text})
        answer = client.text("preview_edit", edits=[{"file": "old.slop", "revision": revision(text), "content": "// More.\n" + text}])
        self.assertIn("old.slop:2:19: type mismatch (expected usize, got Bool) (also on disk)", answer)
        answer = client.text("preview_edit", edits=[{"file": "old.slop", "revision": revision(text), "symbol": "one", "body": "1"}, {"file": "old.slop", "symbol": "two", "body": "true"}])
        self.assertTrue(answer.startswith("It doesn't compile. "))
        self.assertIn("old.slop:2:19: type mismatch (expected usize, got Bool)\n", answer)
        # A file that can't be read, and an import that isn't there.
        for text, told in (("fn a()->usize = 1\nfn b()->usize = (1\nfn main()->Unit = ()\n", "old.slop:3:1: expected ) (also on disk)"),
                           ("use gone.{b}\nfn a()->usize = 1\nfn main()->Unit = ()\n", "old.slop:1:5: cannot find gone (also on disk)\n    1 | use gone.{b}")):
            self.write({"old.slop": text})
            answer = client.text("preview_edit", edits=[{"file": "old.slop", "revision": revision(text), "old_text": "fn a()->usize = 1", "new_text": "fn a()->usize = 2"}])
            self.assertTrue(answer.startswith("It doesn't compile, but neither do the files on disk."), answer)
            self.assertIn(told, answer)
            self.assertNotIn("Not checked", answer)

    def test_edits_that_are_refused(self):
        self.write({"nested.slop": "fn main()->Unit = {{{()}}}\n"})
        client = self.start()
        now = revision(MATH)
        for edit, message in (({"file": "lib/math.slop", "content": ""}, f"lib/math.slop has revision {now}, but this edit is for a new file. Read it again before you change it"),
                              ({"file": "lib/math.slop", "revision": "0" * 16, "content": ""}, f"has revision {now}, but this edit is for {'0' * 16}"),
                              ({"file": "lib/math.slop", "revision": now}, "each edit needs either content, or old_text and new_text, or symbol and body"),
                              ({"file": "lib/math.slop", "revision": now, "old_text": "x"}, "each edit needs either"),
                              ({"file": "lib/math.slop", "revision": now, "content": "", "symbol": "double"}, "each edit needs either"),
                              ({"file": "lib/math.slop", "revision": now, "old_text": "usize", "new_text": ""}, "old_text appears 2 times in lib/math.slop, and it has to appear once"),
                              ({"file": "lib/math.slop", "revision": now, "old_text": "", "new_text": ""}, "old_text appears 0 times"),
                              ({"file": "nested.slop", "revision": revision("fn main()->Unit = {{{()}}}\n"), "old_text": "}}", "new_text": "}\n}"}, "old_text appears 2 times"),
                              ({"file": "main.slop/x.slop", "content": ""}, "main.slop/x.slop can't be a file, because main.slop isn't a folder"),
                              ({"file": "lib/math.slop", "revision": now, "symbol": "main", "body": "()"}, "there is no function main in lib/math.slop"),
                              ({"file": "gone.slop", "revision": now, "content": ""}, "there is no file gone.slop"), ({"file": "tests.tsv", "content": ""}, "tests.tsv is not a Slop file of this project"),
                              ({"file": ".git/x.slop", "content": ""}, "is not a Slop file of this project"), ({"file": "../x.slop", "content": ""}, "../x.slop is outside the root")):
            with self.subTest(edit=edit):
                self.assertIn(message, client.problem("preview_edit", edits=[edit]))

    def test_rename(self):
        client = self.start()
        text = client.text("rename", symbol="double", new_name="twice")
        self.assertIn("Would rename function double to twice in 3 places. Nothing is written yet.", text)
        self.assertEqual((self.work / "main.slop").read_text(), MAIN)
        key = client.data("rename", symbol="double", new_name="twice")["revision"]
        self.assertIn(key, text)
        self.write({"main.slop": MAIN + "// A note.\n"})
        self.assertIn("changed after that revision", client.problem("rename", symbol="double", new_name="twice", dry_run=False, revision=key))
        key = client.data("rename", symbol="double", new_name="twice")["revision"]
        self.assertIn("Renamed function double to twice in 3 places. The files are written.", client.text("rename", symbol="double", new_name="twice", dry_run=False, revision=key))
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

    # Only the project

    def test_nothing_outside_the_root(self):
        self.write({"secret.slop": "pub fn secret()->usize = 42\n", "far/deep.slop": "pub fn deep()->usize = 43\n", "tests.tsv": TESTS}, self.outside)
        (self.work / "link.slop").symlink_to("../secret.slop")
        (self.work / "far").symlink_to(self.outside / "far")
        (self.work / "tests.link").symlink_to("../tests.tsv")
        self.write({"uses.slop": "use link.{secret}\nfn main()->Unit = print_num(secret())\n", "far.tsv": "far\t../secret.slop\t\t\t\t0\n"})
        client = self.start()
        for path in ("../secret.slop", str(self.outside / "secret.slop"), "link.slop", "far/deep.slop", "lib/../../secret.slop", "far/../secret.slop"):
            now = revision("pub fn secret()->usize = 42\n")
            for name, arguments in (("outline", {"path": path}), ("focus", {"symbols": ["secret"], "file": path}), ("refs", {"symbol": "secret", "file": path}), ("holes", {"file": path}),
                                    ("rename", {"symbol": "secret", "new_name": "x", "file": path}), ("receipt", {"file": path}), ("changes", {"entry": [path]}),
                                    ("preview_edit", {"edits": [{"file": path, "revision": now, "content": ""}]})):
                with self.subTest(path=path, name=name):
                    self.assertEqual(client.problem(name, **arguments), f"{path} is outside the root")
        for name in ("focus", "refs", "rename"):
            for symbol in ("secret", "deep"):
                arguments = {"symbols": [symbol]} if name == "focus" else {"symbol": symbol, **({"new_name": "x"} if name == "rename" else {})}
                self.assertIn(f"nothing in this project or the standard library declares {symbol}", client.problem(name, **arguments))
        for text in (client.text("outline"), client.text("focus", symbols=["main"], file="uses.slop"), client.problem("receipt", file="uses.slop"),
                     client.text("preview_edit", edits=[{"file": "new.slop", "content": "use far.deep.{deep}\nfn main()->Unit = print_num(deep())\n"}])):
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
        self.assertIn("type mismatch", client.text("preview_edit", edits=[{"file": "main.slop", "revision": revision(MAIN), "symbol": "pick", "body": "true"}]))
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
        self.assertRegex(client.text("preview_edit", edits=[{"file": "new.slop", "content": text}]), r"(?s)\nstd/parse\.slop:\d+:\d+: type mismatch.*\n +\d+ \| ")
        [row] = client.data("preview_edit", edits=[{"file": "new.slop", "content": text}])["problems"]
        self.assertEqual((row["file"], row["program"], row["on_disk"]), ("std/parse.slop", "new.slop", False))

    def test_an_edit_below_a_folder_with_the_same_file(self):
        self.write({"sub/lib/math.slop": "pub fn double(x y:usize)->usize = x+y\n", "sub/main.slop": "use lib.math.{double}\nfn main()->Unit = print_num(double(1,2))\n"})
        client = self.start()
        content = (self.work / "sub/main.slop").read_text().replace("1,2", "3,4")
        self.assertIn("It compiles.", client.text("preview_edit", edits=[{"file": "sub/main.slop", "content": content, "revision": revision((self.work / "sub/main.slop").read_text())}]))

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

    def test_starting(self):
        for options, message in ((("--root", "nowhere"), "--root needs a folder, and nowhere is not one"), (("--root", ""), "--root needs a folder, and an empty path is not one"),
                                 (("--std-root", "lib"), "cannot find Slop's standard library")):
            done = subprocess.run([ROOT / "slop", "mcp", *options], cwd=self.work, capture_output=True, text=True, input="", env={**os.environ, "SLOPC": str(COMPILER), "PYTHON": sys.executable})
            self.assertEqual((done.returncode, done.stdout), (2, ""))
            self.assertIn(message, done.stderr)


if __name__ == "__main__":
    unittest.main()
