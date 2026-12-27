"""Shared arms list every accepted variant and check one body."""

import io
import json
import resource
import subprocess
import unittest

from bootstrap.program_test import ROOT
from bootstrap.sources import previous_source
from bootstrap.test_compiler import SCANNER
from bootstrap.test_host import CC, SLOPC
from bootstrap.test_ownership import ALLOC, FREE, OwnershipChecks
from bootstrap.test_recheck import frame
from tools.diagnostics import Diagnostic, native
from tools.focus import declarations


class MatchAlternativesTests(unittest.TestCase):
    compiler = (SLOPC,)
    setUp = OwnershipChecks.setUp
    compile = OwnershipChecks.compile
    check = OwnershipChecks.check

    def error(self, source, code, span):
        with self.assertRaises(Diagnostic) as caught:
            native(SLOPC, source)
        issue = caught.exception.fields
        self.assertEqual(issue["code"], code, issue)
        self.assertEqual((issue["start"], issue["end"]),
                         (source.rindex(span), source.rindex(span) + len(span)), issue)
        return issue

    def test_only_grouped_patterns_gain_an_alternatives_node(self):
        pattern = b"Third | First // label\r\n | Second"
        source = b"fn f(x:T)->usize = match x { " + pattern + b" => 7, Other => 8, Value(n) => n }"
        fn, = declarations(SLOPC, source)
        subject, group, single, payload = fn.children[-1].children
        self.assertEqual(subject.text(source), "x")
        labels, body = group.children
        self.assertEqual((group.kind, labels.kind, body.text(source)), ("arm", "alternatives", "7"))
        self.assertEqual(labels.text(source).encode(), pattern)
        self.assertEqual([(n.kind, n.text(source)) for n in labels.children],
                         [("NAME", name) for name in ("Third", "First", "Second")])
        self.assertEqual([n.kind for n in single.children], ["NAME", "number"])
        self.assertEqual([n.kind for n in payload.children], ["NAME", "NAME", "variable"])

    def test_empty_parentheses_change_nothing(self):
        def tree(source):
            return [row.split()[0:1]+row.split()[3:] for row in native(SLOPC, source, "--tree").splitlines()]

        source = b"""type T = A | B | C | Value(usize)
fn f(x:T)->usize = match x { A() | B => 1, C() => 2, Value(n) => n }
fn g(x:Result[Unit,T])->usize = match x { Ok() => 3, Err(e) => match e { C ( ) | B | A() => 4, Value(n) => n } }
fn main()->Unit = {
 let mut n=f(A())
 match C() { C() => { n=n+10 }, A | B() => (), Value(v) => { n=v } }
 match A { B() => (), C() => (), A() => print_num(n+g(Ok())*100), Value(v) => () }
}
"""
        plain = source.replace(b"( )", b"").replace(b"() |", b" |").replace(b"() =>", b" =>").replace(b"A() }", b"A }")
        self.assertNotIn(b"() =>", plain)
        self.assertEqual(tree(source), tree(plain))
        self.assertEqual(native(SLOPC, source), native(SLOPC, plain))
        self.check(source.decode(), b"311\n")
        # Inside the parentheses a line can end anywhere, as in a call.
        spread = source.replace(b"()", b"(\n // none\n )").replace(b"Value(n)", b"Value(\n n\n )").replace(b"f(\n // none\n )", b"f()")
        self.assertEqual(native(SLOPC, spread), native(SLOPC, plain))

    def test_one_subject_and_one_body_for_nonconsecutive_labels(self):
        source = """
type Choice = First | Value(usize) | Second | Third
fn read(x:Choice)->Choice = { print_line("read")
 x }
fn show(x:Choice)->Unit = match read(x) {
 Third | First | Second => print_line("shared"),
 Value(n) => print_num(n)
}
fn main()->Unit = {
 show(First)
 show(Second)
 show(Third)
 show(Value(7))
}
"""
        self.check(source, b"read\nshared\n" * 3 + b"read\n7\n")
        code = native(SLOPC, source.encode())
        self.assertRegex(code, rb"(?:case \d+:\s*){3}\{")
        self.assertEqual(code.count(b'"shared"'), 1)

    def test_nested_matches_and_generic_instances(self):
        self.check("""
type Reply[T] = Present(T) | Missing | Empty
fn fallback[T](x y:Reply[T],other:T)->T = match x {
 Missing | Empty => match y { Present(v) => v, Empty | Missing => other },
 Present(v) => v
}
fn main()->Unit = {
 print_num(fallback[usize](Empty,Present(42),0))
 print_line(fallback[Bytes](Missing,Empty,"none"))
 print_num(fallback[usize](Present(9),Missing,0))
}
""", b"42\nnone\n9\n")

    def test_owners_move_once_and_later_access_is_rejected(self):
        source = """
type Mode = A | B | C
fn choose(x:Mode)->ByteVec = {
 let mut data=byte_vec()
 vec_push(mut data,97)
 match x { A | B => move(data), C => byte_vec() }
}
fn main()->Unit = {
 let one=choose(A)
 let two=choose(B)
 let three=choose(C)
 print_line(vec_bytes(one))
 print_line(vec_bytes(two))
 print_num(vec_len(three))
}
"""
        self.check(source, b"a\na\n0\n", ALLOC * 3 + FREE * 3)
        bad = source.replace("match x", "return match x").replace(
            "C => byte_vec() }", "C => byte_vec() }\n print_num(vec_len(data))\n byte_vec()")
        self.error(bad.encode(), "use_after_move", b"data")

    def test_invalid_labels_and_bindings(self):
        header = b"type T = A | B | C | Value(usize)\ntype Other = Foreign\nfn main()->usize = match A { "
        for arms, site, message in (
            (b"A|B|A => 1", b"A", "duplicate"),
            (b"A => 1, B|A => 2", b"A", "duplicate"),
            (b"A|B => 1, C|B => 2", b"B", "duplicate"),
            (b"A|B => 1, B => 2", b"B => 2", "duplicate"),
            (b"A|Foreign => 1", b"Foreign", "does not belong"),
            (b"Unknown|B => 1", b"Unknown", "does not belong"),
            (b"A|_ => 1", b"_", "does not belong"),
            (b"A|Value => 1", b"Value", "without payloads"),
            (b"Value|A => 1", b"Value", "without payloads"),
        ):
            with self.subTest(arms=arms):
                issue = self.error(header + arms + b" }", "compile", site)
                self.assertIn(message, issue["message"])
        for pattern, site in ((b"Value(n)|A", b"|"), (b"A|Value(n)", b"("),
                              (b"A()(n)", b"("), (b"A|B(n)", b"("), (b"A(,)", b","),
                              (b"A|", b"=>"), (b"|A", b"|"), (b"A||B", b"||")):
            with self.subTest(pattern=pattern):
                self.error(header + pattern + b" => 1 }", "syntax", site)
        self.error(header + b"A|B => false }", "type_mismatch", b"false")

    def test_a_payload_name_never_looks_like_a_case(self):
        def refuse(marked):
            source = marked.replace("@", "").encode()
            with self.assertRaises(Diagnostic) as caught:
                native(SLOPC, source)
            issue = caught.exception.fields
            self.assertEqual((issue["code"], issue["start"]), ("payload_name", marked.index("@")), issue)
            return source[issue["start"]:issue["end"]].decode(), issue["message"]

        code = ("type Color = Red | Blue | Mixed(u8)\ntype Box = Just(Color) | Empty\ntype Reply = Ok(Color) | Later\n"
                "fn main()->usize = match Just(Blue) { Just(@NAME) => 1, Empty => 0 }")
        self.assertIn(b"v_red", native(SLOPC, code.replace("@NAME", "red").encode()))
        self.assertIn(b"v__red", native(SLOPC, code.replace("@NAME", "_red").encode()))
        for name, owner, arm in (("Red", "Color", "Red"), ("Mixed", "Color", "Mixed(y)"), ("Empty", "Box", "Empty"),
                                 ("Just", "Box", "Just(y)"), ("Later", "Reply", "Later"), ("Ok", "Reply", "Ok(y)"),
                                 ("Err", "Result", "Err(y)")):
            with self.subTest(name=name):
                self.assertEqual(refuse(code.replace("NAME", name)), (name, f"Just({name}) would accept any payload. {name} is a case of "
                                 f"{owner}. To test what is inside, write Just(x) => match x {{ {arm} => ... }}. "
                                 "Otherwise choose another name"))
        # A misspelled case has no type to name.
        for name in ("Rde", "R"):
            self.assertEqual(refuse(code.replace("NAME", name)), (name, f"Just({name}) would accept any payload. A payload name "
                             "cannot start with a capital letter. To test what is inside, write Just(x) => match x { ... }"))
        # The payload can have any type, and nothing has to call the function.
        lower = "type Color = red | blue\ntype Option[T] = None | Some(T)\n"
        for source in (lower + "fn main()->usize = match Some(blue) { Some(@red) => 1, None => 0 }",
                       lower + "fn main()->usize = {\n let n=match Some(1) { None => 0, Some(@red) => red }\n n\n}",
                       lower + "fn unused[T](x:Option[T])->usize = match x { Some(@red) => 1, None => 0 }\nfn main()->Unit = ()",
                       "fn f(x:Result[u8,u8])->u8 = match x { Ok(@Err) => 1, Err(e) => e }\nfn main()->Unit = ()"):
            with self.subTest(source=source):
                refuse(source)

    def test_many_payload_names_take_linear_time(self):
        def cost(count):
            source = "type Option[T] = None | Some(T)\n" + "".join(
                f"fn f{i}(t:Option[usize])->usize = match t {{ Some(x) => x, None => {i} }}\n" for i in range(count)) + "fn main()->Unit = ()"
            before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
            native(SLOPC, source.encode())
            return resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - before

        # Four times as many functions took 14 times as long while each name was compared with every declaration.
        self.assertLess(cost(40000), 9*cost(10000))

    def test_missing_variant_in_declaration_order_and_no_label_limit(self):
        match = b"match A { C | A => 1 }"
        source = b"type T = A | B | C | D\nfn main()->usize = " + match
        self.assertEqual(self.error(source, "missing_case", match)["missing"], "B")
        names = b"|".join(b"V%d" % i for i in range(600))
        match = b"match V0 { " + names + b" => 1 }"
        source = b"type T = " + names + b"\nfn main()->usize = " + match
        self.assertEqual(native(SLOPC, source).count(b"case "), 600)
        extended = source.replace(b"\nfn", b"|New\nfn")
        self.assertEqual(self.error(extended, "missing_case", match)["missing"], "New")

    def test_legacy_host_agrees_on_compiler_mode_matches(self):
        subprocess.run([*CC, "-x", "c", "-", "-lm", "-o", self.exe],
                       input=native(SLOPC, previous_source(), "--compiler"),
                       cwd=ROOT, check=True, timeout=60)
        source = SCANNER.encode() + b"""
type Choice = A | B | C
fn pick(x:Choice)->usize = match x { B|A => 1, C => 2 }
fn compile(mut self:Compiler)->Unit = ()
"""
        self.assertEqual(native(self.exe, source, "--compiler"), native(SLOPC, source, "--compiler"))
        # The first stage uses the archived C host. Never replay a body
        # from there without also restoring the equality helpers it needs.
        sample = source + b"fn same(a b:Choice)->Bool = a==b\n"
        expected = native(SLOPC, sample, "--compiler")
        self.assertIn(b"bool eq_Choice(", expected)
        for compiler in (self.exe, SLOPC):
            stream = io.BytesIO(subprocess.check_output(
                [compiler, "--compiler", "--session"], input=frame(sample) * 2, timeout=10))
            for _ in range(2):
                header = json.loads(stream.readline())
                self.assertEqual(stream.read(header["bytes"]), expected)
            self.assertFalse(stream.read())
        for bad in (source.replace(b"B|A", b"B|B"), source.replace(b", C => 2", b"")):
            with self.subTest(bad=bad), self.assertRaises(Diagnostic) as live:
                native(SLOPC, bad, "--compiler")
            with self.assertRaises(Diagnostic) as legacy:
                native(self.exe, bad, "--compiler")
            # The archived host reports only the first missing label. The
            # live compiler also lists all omissions and quotes this line.
            extra = ({"missing_cases": ["C"], "source_line": "fn pick(x:Choice)->usize = match x { B|A => 1 }"}
                     if b"B|B" not in bad else {})
            self.assertEqual(live.exception.fields, {**legacy.exception.fields, **extra})


if __name__ == "__main__":
    unittest.main()
