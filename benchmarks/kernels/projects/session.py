"""Keep one `slop mcp` server open for one agent.

The server remembers what it has shown, so an agent keeps the same one for the
whole trial. It works on a copy of the agent's files. Every call first brings
that copy up to date, and a tool that writes files changes the agent's files too.
"""

import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
from time import monotonic

from . import lay_out


PATIENCE = 120  # Seconds for one answer.
# With a fixed date, the first commit has the same name in every run. `slop_changes` prints it.
DATES = dict.fromkeys(("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"), "2026-01-01T00:00:00Z")


class Session:
    def __init__(self, files, command, confined, environment):
        self.work = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.folder, self.files, self.last, self.rest = Path(self.work.name).resolve() / "project", files, 0, b""
        lay_out(files, "slop", self.folder)
        for step in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
            subprocess.run(["git", "-c", "user.name=desk", "-c", "user.email=desk@example.com", "-c", "commit.gpgsign=false", *step],
                           cwd=self.folder, env={**os.environ, **DATES}, check=True, capture_output=True)
        if confined:
            # The server has to outlive the thread that starts it, and bwrap's --die-with-parent ends it together with that thread.
            # It also stops when its input closes, so it can't stay behind.
            # The project always has the same path, because slop_rename's revision depends on it. Otherwise a replay couldn't rename anything.
            confined = [*(part for part in confined if part != "--die-with-parent"), "--bind", self.folder.parent, "/tmp/desk", "--chdir", "/tmp/desk/project"]
        self.server = subprocess.Popen([*confined, *command], cwd=self.folder, env=environment, bufsize=0,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.about = self.ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "desk", "version": "1"}})["result"]
        self.send({"method": "notifications/initialized"})

    def send(self, message):
        self.server.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")

    def ask(self, method, params):
        """Send one request and wait for its answer. The server answers in order."""
        self.last += 1
        self.send({"id": self.last, "method": method, "params": params})
        end = monotonic() + PATIENCE
        while b"\n" not in self.rest:
            if not select.select([self.server.stdout], [], [], max(0, end - monotonic()))[0]:
                raise TimeoutError
            part = os.read(self.server.stdout.fileno(), 65536)
            if not part:
                raise ConnectionError("slop mcp stopped")
            self.rest += part
        line, _, self.rest = self.rest.partition(b"\n")
        return json.loads(line)

    def call(self, files, tool, arguments):
        """Return the text of one answer, and the files afterwards."""
        for name in self.files.keys() - files.keys():
            (self.folder / name).unlink()
        for name, text in files.items():
            if self.files.get(name) != text:
                (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
                (self.folder / name).write_text(text)
        answer = self.ask("tools/call", {"name": tool, "arguments": arguments})
        self.files = {name: (self.folder / name).read_text() for name in files}
        if "error" in answer:
            return answer["error"]["message"] + "\n", self.files
        return "".join(part["text"] for part in answer["result"]["content"]).rstrip("\n") + "\n", self.files

    def close(self):
        self.server.stdin.close()
        try:
            self.server.wait(10)
        except subprocess.TimeoutExpired:
            self.server.kill()
            self.server.wait()
        self.server.stdout.close()
        self.work.cleanup()
