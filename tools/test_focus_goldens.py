"""Pin the five Focus views independently of both implementations."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from tools.focus import Program, ROOT


SLOPC = compiler_path()


class FocusGoldens(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.entry = self.root / "main.slop"

    def check_views(self, name, *, context, callers, group, compact=None, compact_group=None):
        # Compare plain bytes. Each implementation has its own revision format.
        expected = (
            ((), context),
            (("--compact",), context if compact is None else compact),
            (("--callers",), callers),
            (("--with-callers",), group),
            (("--compact", "--with-callers"), group if compact_group is None else compact_group),
        )
        for flags, text in expected:
            with self.subTest(name=name, flags=flags, engine="native"):
                run = subprocess.run([SLOPC, "--focus", name, "--project", ROOT, "--file", self.entry, *flags],
                                     input=b"", capture_output=True, timeout=20)
                self.assertEqual((run.returncode, run.stderr), (0, b""))
                self.assertEqual(run.stdout, text.encode())

        program = Program.load(self.entry, compiler=SLOPC)
        direct = program.callers(name)
        names = (name, *direct)
        views = (
            program.context(name),
            program.context(name, compact=True),
            "".join(f"{caller}\n" for caller in direct),
            program.group_context(names),
            program.group_context(names, compact=True),
        )
        for (flags, text), view in zip(expected, views, strict=True):
            with self.subTest(name=name, flags=flags, engine="python"):
                self.assertEqual(view.encode(), text.encode())

    def test_imports_and_compaction_with_an_unfinished_match(self):
        model = ("pub // π\r\n"
                 "type Row = {key:usize,created_at:usize,updated_at:usize,record_count:usize,"
                 "source_line:usize,byte_offset:usize,checksum:usize}\r\n"
                 "pub type State = Empty | Ready | WaitingForInput | SkippedByFilter | Cancelled | "
                 "TimedOut | Interrupted | Unavailable\r\n"
                 "pub type Other = Ignored\r\n")
        (self.root / "model.slop").write_bytes(model.encode())
        self.entry.write_bytes(b"""use model.{Row,Other,State}
fn choose(r:Row)->State = if r.key==0 then Empty else Ready
fn relay(r:Row)->State = choose(r)
fn filled(r:Row)->Bool = match relay(r) { Empty => false, Ready => true }
""")
        # A CRLF inside a declaration survives. Focus separates declarations with LF.
        full = ("// model.slop\npub // π\r\n"
                "type Row = {key:usize,created_at:usize,updated_at:usize,record_count:usize,"
                "source_line:usize,byte_offset:usize,checksum:usize}\n"
                "pub type State = Empty | Ready | WaitingForInput | SkippedByFilter | Cancelled | "
                "TimedOut | Interrupted | Unavailable\n"
                "// main.slop\nuse model.{Row,State}\n")
        short = ("// model.slop\npub // π\r\n"
                 "type Row = {key:usize,...} // 6 fields omitted\n"
                 "pub type State = Empty | Ready | ... // 6 cases omitted\n"
                 "// main.slop\nuse model.{Row,State}\n")
        choose = "fn choose(r:Row)->State = if r.key==0 then Empty else Ready\n"
        relay = "fn relay(r:Row)->State = choose(r)\n"
        self.check_views("choose", context=full + choose, compact=short + choose, callers="relay\n",
                         group=full + choose + relay, compact_group=short + choose + relay)

        # The caller's match needs every case, even with --compact.
        signature = "fn choose(r:Row)->State\n"
        filled = "fn filled(r:Row)->Bool = match relay(r) { Empty => false, Ready => true }\n"
        empty = ("// model.slop\npub // π\r\n"
                 "type Row = {...} // 7 fields omitted\n"
                 "pub type State = ... // 8 cases omitted\n"
                 "// main.slop\nuse model.{Row,State}\n")
        self.check_views("relay", context=full + signature + relay, compact=empty + signature + relay,
                         callers="filled\n", group=full + signature + relay + filled)

    def test_piped_generic_and_shadowed_callback(self):
        self.entry.write_bytes(b"""type Step = fn(usize)->usize !{}
fn bump(n:usize)->usize !{} = n+1
fn keep[T](x:T)->T !{} = x
fn apply(x:usize,f:Step)->usize !{} = f(x)
fn via(n:usize)->usize = n |> keep[usize]() |> apply(bump)
fn shadow(n:usize,bump:Step)->usize = n |> apply(bump)
fn again(n:usize)->usize = bump(n)
""")
        bump = "fn bump(n:usize)->usize !{} = n+1\n"
        apply = "type Step = fn(usize)->usize !{}\nfn apply(x:usize,f:Step)->usize !{}\n"
        keep = "fn keep[T](x:T)->T !{}\n"
        via = "fn via(n:usize)->usize = n |> keep[usize]() |> apply(bump)\n"
        again = "fn again(n:usize)->usize = bump(n)\n"
        self.check_views("bump", context=bump, callers="via\nagain\n", group=apply + keep + bump + via + again)
        called = apply + "fn bump(n:usize)->usize !{}\n" + keep + via
        self.check_views("via", context=called, callers="", group=called)
        shadow = apply + "fn shadow(n:usize,bump:Step)->usize = n |> apply(bump)\n"
        self.check_views("shadow", context=shadow, callers="", group=shadow)

    def test_proof_helper_is_visible_without_a_runtime_caller(self):
        self.entry.write_bytes(b"""fn small(n:u8)->Bool ensures out==(n<200) = n<200
fn step(n:u8)->u8 requires small(n) ensures out==n+1 = n+1
fn run(n:u8)->u8 requires small(n) = step(n)
""")
        step = ("fn small(n:u8)->Bool ensures out==(n<200)\n"
                "fn step(n:u8)->u8 requires small(n) ensures out==n+1 = n+1\n")
        self.check_views("step", context=step, callers="run\n",
                         group=step + "fn run(n:u8)->u8 requires small(n) = step(n)\n")
        small = "fn small(n:u8)->Bool ensures out==(n<200) = n<200\n"
        self.check_views("small", context=small, callers="", group=small)


if __name__ == "__main__":
    unittest.main()
