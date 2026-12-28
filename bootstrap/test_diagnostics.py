"""Check the native compiler's JSON diagnostics against its plain stderr."""

from itertools import permutations
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from bootstrap.program_test import ROOT
from bootstrap.sources import compiler_source


SLOPC = ROOT / "build/slopc"
PREFIX = "// 🐉\r\n".encode()


def compile_source(source, *flags):
    return subprocess.run([SLOPC, *flags], input=source, capture_output=True, timeout=10)


def accepts(source):
    """Compile a program with contracts, which only a file can have."""
    with tempfile.NamedTemporaryFile(suffix=".slop") as file:
        file.write(source)
        file.flush()
        return not compile_source(b"", "--file", file.name, "--no-verify").returncode


class DiagnosticTests(unittest.TestCase):
    def check_error(self, source, span, message, *flags, category="compile", code=None, **details):
        start = source.rindex(span)
        end = start + len(span)
        plain = compile_source(source, *flags)
        self.assertEqual(plain.returncode, 1, plain.stderr)
        place = ""
        if category in ("syntax", "lexical", "limit"):
            # A parse error on standard input has no file to name, so the message says where it is.
            line = source.count(b"\n", 0, start) + 1
            column = start - source.rfind(b"\n", 0, start)
            place = f"line {line}, column {column}: "
        told = ""
        if category == "compile" and "expected" in details:
            who = (f"argument {details['argument']} of {details['callee']}, " if "argument" in details else
                   f"self for {details['callee']}, " if "receiver" in details else "")
            told = (f" (missing {', '.join(details['missing_cases'])})" if "missing" in details else
                    f" ({who}expected {details['expected']}, got {details['actual']})")
        if "signature" in details:
            told += "\n  " + details["signature"]
        if category == "compile" and ("expected" in details or "signature" in details):
            details["source_line"] = source[:start].split(b"\n")[-1].decode() + source[start:].splitlines()[0].decode()
            told += "\n  " + details["source_line"]
        self.assertEqual(plain.stderr, f"{category} {start} {end} {place}{message}{told}\n".encode())
        # The tree driver may already have streamed records before a parse error.
        if "--tree" not in flags:
            self.assertEqual(plain.stdout, b"")

        for options in permutations((*flags, "--json")):
            with self.subTest(options=options):
                result = compile_source(source, *options)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, plain.stdout)
                self.assertEqual(len(result.stderr.splitlines()), 1)
                self.assertEqual(json.loads(result.stderr), {
                    "category": category, "code": code or category, "message": message,
                    "start": start, "end": end, **details,
                })

    def test_missing_entry_is_distinct_from_wrong_result(self):
        missing = b"fn helper()->usize = 1"
        wrong = b"fn main()->Bool = true"
        self.check_error(missing, missing, "missing fn main")
        self.check_error(wrong, wrong, "expected main returning Unit or usize")

    def test_type_mismatch_uses_byte_offsets(self):
        source = PREFIX + 'fn main()->usize = "茶"\r\n'.encode()
        self.check_error(source, '"茶"'.encode(), "type mismatch",
                         code="type_mismatch", expected="usize", actual="Bytes")

    def test_all_missing_cases_in_declaration_order(self):
        match = b"match Ok { Done => 1, Ok => 0 }"
        source = (b"type Reply = Ok | Pending(usize) | Done | Error\r\n"
                  b"fn main()->usize = " + match + b"\r\n")
        self.check_error(source, match, "non-exhaustive match", code="missing_case",
                         expected="Pending", missing="Pending", missing_cases=["Pending", "Error"])

    def test_argument_number_counts_only_written_arguments(self):
        for args, number in [(b'self,true,"x"', 2), (b'true,"x"', 1)]:
            with self.subTest(args=args):
                source = (b"fn main()->Unit = ()\n"
                          b"fn test(self:Bytes)->Bool = starts_with(" + args + b")")
                self.check_error(source, b"true", "type mismatch", code="argument_type",
                                 expected="usize", actual="Bool", callee="starts_with",
                                 argument=number, signature="starts_with(self:Bytes,usize,Bytes)->Bool")

    def test_user_signature_at_a_bad_call(self):
        declaration = "fn plus(x y:usize)->usize"
        head = (declaration + " = x+y\nfn main()->usize = ").encode()
        self.check_error(head + b"plus(1)", b"plus(1)", "wrong number of arguments",
                         code="compile", callee="plus", signature=declaration)
        self.check_error(head + b"plus(1,false)", b"false", "type mismatch",
                         code="argument_type", expected="usize", actual="Bool", argument=2,
                         callee="plus", signature=declaration)

    def test_signatures_cover_generic_calls_callbacks_conversions_and_multiline_headers(self):
        for source, signature in (
                ("fn f[T](v:T,x:Bool)->T = v\nfn main()->usize = f(1)", "fn f[T](v:T,x:Bool)->T"),
                ("type Step = fn(u8)->u8 !{}\nfn f(g:Step)->u8 = g(1,2)\nfn main()->Unit=()", "type Step = fn(u8)->u8 !{}"),
                ("fn main()->Unit = print_num(false)", "print_num(integer)->Unit"),
                ("fn main()->usize = usize(false)", "usize(integer)->usize"),
                ("fn f(x:usize, // \x1b[2J\n y:Bool)->usize = x\nfn main()->usize = f(1,4)", "fn f(x:usize, y:Bool)->usize")):
            with self.subTest(source=source):
                error = compile_source(source.encode(), "--json")
                self.assertEqual(json.loads(error.stderr)["signature"], signature)
                plain = compile_source(source.encode())
                self.assertIn(signature.encode(), plain.stderr)
                self.assertNotIn(b"\x1b", plain.stderr)

    def test_keep_terminal_controls_and_very_long_lines_out_of_quotes(self):
        for tail in (b" // \x1b[2J", b" // " + b"x" * 5000):
            source = b"fn main()->usize = true" + tail
            self.assertNotIn("source_line", json.loads(compile_source(source, "--json").stderr))
            self.assertNotIn(tail, compile_source(source).stderr)

    def test_receiver_mode_mismatch(self):
        source = compiler_source().encode() + b"\nfn bad(in self:Parser)->Unit = "
        self.check_error(source + b"advance()", b"advance()", "receiver type mismatch", "--compiler",
                         code="receiver_type", expected="mut Parser", actual="in Parser",
                         callee="advance", receiver="self", signature="fn advance(mut self:Parser)->Unit")
        self.check_error(source + b"advance(self)", b"self", "type mismatch", "--compiler",
                         code="argument_type", expected="mut Parser", actual="in Parser",
                         callee="advance", argument=1, signature="fn advance(mut self:Parser)->Unit")

    def test_invalid_source(self):
        self.check_error(PREFIX + b"// \xe2\x82!", b"\xe2\x82", "invalid UTF-8",
                         "--compiler", category="lexical")
        self.check_error(PREFIX + "fn main()->usize = é".encode(), "é".encode(),
                         "unexpected character é", category="lexical")
        self.check_error(PREFIX + b'fn main()->Unit = print_line("x"\r\n', b"", "expected ) here, found the end of the file",
                         "--tree", category="syntax", expected=")")
        self.check_error(b"fn main()->usize = missing", b"missing", "unknown local")

    def test_operators_that_read_like_two_conditions(self):
        def bits(op, operand, joined=""):
            return (f"{op} works on bits and binds tighter than a comparison, so this compares {operand}. "
                    f"Write {joined}({operand}) to keep this meaning")

        both, either = "&& to join two conditions or ", "|| to join two conditions or "
        rules = ("{} binds tighter than ==>, so the second ==> depends on both sides of it. "
                 "Put each rule in parentheses or in a clause of its own")
        head = "fn main()->usize "
        for clause, span, message in (
            ("ensures out>=1 & out<=31", "1 & out", bits("&", "1 & out", both)),
            ("requires 0==0 | 1==1 ensures out==0", "0 | 1", bits("|", "0 | 1", either)),
            ("ensures (0<=out) && 0<=out^1<=7", "out^1", bits("^", "out^1")),
            ("ensures out&1<=1<=2", "out&1", bits("&", "out&1", both)),
            ("ensures (out&1<=1<=2)", "out&1", bits("&", "out&1", both)),
            ("ensures 0<=1<=(out)|2", "(out)|2", bits("|", "(out)|2", either)),
            ("ensures (0<= // (\n out|2<=3)", "out|2", bits("|", "out|2", either)),
            ("ensures out==1 ==> 1==1 && out==2 ==> 2==2", None, rules.format("&&")),
            ("ensures out==1 ==> 1==1 || out==2 ==> 2==2", None, rules.format("||")),
        ):
            with self.subTest(clause=clause):
                self.check_error(f"{head}{clause} = 0".encode(), (span or clause.partition(" ")[2]).encode(), message, code="grouping")
        # A body has no chains, but a & there means the same mistake.
        self.check_error(b"fn main()->usize = if 1<=2 & 3<=4 then 1 else 0", b"2 & 3", bits("&", "2 & 3", both), code="grouping")
        for clause in ("ensures 0<=(out&1)<=1", "ensures 0<= // note\n ( out|2 )<=3", "ensures (out&1)<=(1)<=((2|1))", "ensures out&1==0",
                       "ensures out==0 && 1<=2+3<=9", "ensures 0<=out*2<=9", "ensures out==1 ==> out==2 ==> out==3",
                       "ensures out==1 && out==2 ==> out==3", "ensures (out==1 ==> 1==1) && (out==2 ==> 2==2)",
                       "ensures out==1 ==> (1==1 && out==2) ==> 2==2", "ensures out==1 ==> (1==1 && out==2 ==> 2==2)"):
            with self.subTest(clause=clause):
                self.assertTrue(accepts(f"{head}{clause} = 0".encode()))

    def test_a_pipeline_takes_no_bare_condition(self):
        source = b"fn no(b:Bool)->Bool = !b\nfn main()->usize = if @ then 1 else 0"
        note = "parentheses around a comparison, && or || before |>"
        for condition in (b"1==2 |> no", b"true && false |> no", b"true || false |> no", b"1+1<2 |> no"):
            with self.subTest(condition=condition):
                self.check_error(source.replace(b"@", condition), b"|>", f"expected {note} here, found |>", category="syntax", expected=note)
        for condition in (b"(1==2) |> no", b"1==1 && (true |> no)", b"true |> no |> no", b"(1==2 && true) |> no"):
            with self.subTest(condition=condition):
                self.assertTrue(accepts(source.replace(b"@", condition)))

    def test_syntax_errors_say_what_was_expected_and_found(self):
        # The marks surround the token that the message points to. JSON keeps the bare expected token.
        for marked, expected, message in (
                ("fn f()->Unit «{» }", "=", "expected = here, found {. Put = before the body, as in fn f()->Unit = {"),
                ("fn f(n:usize) «=» n", "->", "expected -> here, found =. Every function names its result type, such as ->Unit"),
                ("fn f(n usize«)»->Unit = ()", ":", "expected : here, found ). The type follows a colon, as in n:usize"),
                ("fn f(n:«mut» usize)->Unit = ()", "identifier", "expected a name here, found the reserved keyword mut. "
                 "mut stands before the name of a parameter, as in mut xs:Vec[u8]"),
                ("fn «match»()->Unit = ()", "identifier", "expected a name here, found the reserved keyword match"),
                ("fn f()->Unit requires true «!»{io} = ()", "=", "expected = here, found !. "
                 "Effects such as !{io} go right after the result type"),
                ("fn f()->Unit = { while a «{» } }", "decreases", "expected decreases here, found {. "
                 "A while loop needs a measure that gets smaller, as in while i<n decreases n-i {"),
                ("fn f()->Unit = { while a decreases n «invariant» b { } }", "{", "expected { here, found the keyword invariant. "
                 "Write invariant before decreases, as in while c invariant p decreases m {"),
                ("fn f()->Unit = { for i in 0..9 «decreases» 9-i { } }", "{", "expected { here, found the keyword decreases. "
                 "A for loop takes no decreases"),
                ("fn f()->Unit = { for x in xs «{» } }", "..", "expected .. here, found {. "
                 "A for loop counts, as in for i in 0..xs.len {"),
                ("fn f()->usize = if a «=» 1 then 2 else 3", "then", "expected then here, found =. Compare with =="),
                ("fn f()->Unit = { while a «=» 1 { } }", "decreases", "expected decreases here, found =. Compare with =="),
                ("fn f()->Unit = {\n if a then b\n «c»\n}", "else", "expected else here, found c. "
                 "An if with then gives a value, so it needs else. Write if c { ... } for a statement"),
                ("fn f()->Unit = { n+«=»1 }", "expression", "expected an expression here, found =. "
                 "Write n=n+1 instead of n+=1"),
                ("fn f()->Unit = { n+«+» }", "expression", "expected an expression here, found +. "
                 "Write n=n+1 instead of n++"),
                ("fn f()->Unit = {\n return\n«}»", "expression", "expected an expression here, found }. "
                 "return needs a value, such as return ()"),
                ("fn f()->usize = match x { A => «return» 1, B => 2 }", "expression", "expected an expression here, found the "
                 "keyword return. This is a statement, so put it in braces, as in { return ... }"),
                ("fn f()->Unit = g(«&»x)", "expression", "expected an expression here, found &. "
                 "Pass x itself, or mut x to an argument that the function changes"),
                ("fn f()->Unit = g(a,«)»", "expression", "expected an expression here, found ). Leave out the comma after the last item"),
                ("type P = {x:usize,«}»", "identifier", "expected a name here, found }. Leave out the comma after the last item"),
                ("type P = {x:usize «y»:usize}", "}", "expected , or } here, found y"),
                ("fn f()->usize = match x { A => 1 «B» => 2 }", "}", "expected , or } here, found B"),
                ("fn f()->Unit = { a «b» }", "newline or }", "expected a new line or } here, found b"),
                ('fn f()->Unit = { a «"b c"» }', "newline or }", "expected a new line or } here, found a string"),
                ("fn f()->Unit = { a\n«»", "}", "expected } here, found the end of the file"),
                ("fn f()->Unit = {\n if a {\n b\n}\n«fn» g()->Unit = ()", "expression", "expected an expression here, found the "
                 "keyword fn. A block above may need its closing }"),
                ("fn f()->Unit = ()\n«}»", "fn or type", "expected fn or type here, found }. "
                 "A } above may have closed the function too early"),
                ("«»", "declaration", "expected use, type or fn here, found the end of the file"),
                ("fn f()->Unit = { g() «=» 1 }", "writable place", "only a variable can stand before ="),
                ("fn f()->usize = if a { 1 } else «2»", "block or if", "expected { or if here, found 2. "
                 "Write else { ... }, or if c then a else b for a value"),
                ("fn f()->usize = x |> g «+» 1", "parentheses around a pipeline before another operator",
                 "put parentheses around the pipeline before +"),
                ("fn f()->Unit = g(a «" + "b" * 60 + "»)", ")", "expected ) here, found " + "b" * 40 + "... "
                 "Put a comma between two items")):
            with self.subTest(marked=marked):
                before, rest = (PREFIX.decode() + marked).split("«")
                token, after = rest.split("»")
                self.check_place((before + token + after).encode(), len(before.encode()), token.encode(), message, "syntax",
                                 expected=expected)

    # Each row marks the token that the message points to and gives the sentence about the habit.
    HINTS = (
        ("fn f()->Unit = { for i in 0..«=»n { } }", "A range leaves out its end, so write 0..n+1 to include n"),
        ("fn f()->usize = xs[1..«]».len", "A range in brackets needs both ends, as in xs[1..xs.len]"),
        ("fn f()->Bytes = s[«..»1]", "A range in brackets needs both ends, as in xs[1..xs.len]"),
        ("fn f()->Bytes = s[0«:»1]", "Write a range as xs[lo..hi]"),
        ("fn f()->Unit = {\n let r=0«..»n\n}", "A range stands in a for loop or in brackets"),
        ("fn f()->Bool = a==«=»b", "Compare with == or !="),
        ("fn f()->Bool = a!=«=»b", "Compare with == or !="),
        ("fn f()->Unit = {\n n*«=»2\n}", "Write n=n*2 instead of n*=2"),
        ("fn f()->Unit = {\n n<<«=»1\n}", "Write n=n<<2 instead of n<<=2"),
        ("fn f()->Unit = {\n n--«}»", "Write n=n-1 instead of n--"),
        ("fn f()->Unit = { if «let» Some(x)=o { } }",
         "Use match and name every case, as in match o { Some(x) => f(x), None => () }"),
        ("fn f()->Unit = { while «let» Some(x)=o { } }",
         "Use match and name every case, as in match o { Some(x) => f(x), None => () }"),
        ("fn f()->Unit = {\n if a then «return» 1\n}", "Leave out then, as in if c { return ... }"),
        ("fn f()->Unit = {\n if a «return» 1\n}", "Write if c { return ... }"),
        ("fn f()->Unit = {\n if a>1«:» b()\n}", "Write if c { ... }, or if c then a else b for a value"),
        ("fn f()->Unit = {\n if a «and» b { }\n}", "Write && for and"),
        ("fn f()->Unit = {\n if not «a» { }\n}", "Write !x for not x"),
        ("fn f()->Unit = { while a «or» b decreases n { } }", "Write || for or"),
        ("fn f()->Bool = not «x»", "Write !x for not x"),
        ("fn f()->Bool = x «and» y", "Write && for and"),
        ("fn f()->usize = 0«x41»", "Write a number in decimal digits, such as 65 or 1000, and its type as in let n:u32=1"),
        ("fn f()->usize = {\n 1«_000»\n}", "Write a number in decimal digits, such as 65 or 1000, and its type as in let n:u32=1"),
        ("fn f()->f64 = {\n 1.5«f»\n}", "Write a number in decimal digits, such as 65 or 1000, and its type as in let n:u32=1"),
        ("fn f()->u32 = x «as» u32", "Convert with the name of the type, as in u32(x)"),
        ("fn f()->Unit = g(x «as» u32)", "Convert with the name of the type, as in u32(x)"),
        ("fn f()->u8 = s[i «as» usize]", "Convert with the name of the type, as in u32(x)"),
        ("fn f()->u8 = if c then x «as» u8 else 0", "Convert with the name of the type, as in u32(x)"),
        ("fn f()->u8 = match s { A => x «as» u8, B => 0 }", "Convert with the name of the type, as in u32(x)"),
        ("fn f()->Unit = g(0«x41»)", "Write a number in decimal digits, such as 65 or 1000, and its type as in let n:u32=1"),
        ("fn f()->Unit = g(P«{»x:1})", "Build a record with its values in order, as in P(1,2)"),
        ("fn f()->Unit = g(a «and» b)", "Write && for and"),
        ("fn f()->Unit = {\n loop «{» }\n}", "Write while true decreases m {"),
        ("fn f()->P = {\n P«{»x:1}\n}", "Build a record with its values in order, as in P(1,2)"),
        ("fn f()->usize = a «if» c else b", "Write if c then a else b"),
        ("fn f()->usize = c ? «1» : 2", "Write if c then a else b"),
        ("fn f()->Unit = {\n if a { }\n elif «b» { }\n}", "Write else if after the closing }"),
        ('fn f()->Unit = {\n println«!»("a")\n}', "Write print_line(s)"),
        ("fn f()->Unit = {\n let x=\n «let» y=2\n}", "The line above is not finished"),
        ("fn f()->Unit = {\n let x=n+\n «let» y=2\n}", "The line above is not finished"),
        ("fn f()->Unit = {\n let x=n+\n«}»", "The line above is not finished"),
        ("fn f()->Unit = {\n g(a\n «let» y=2\n}", "The line above may need its closing )"),
        ("fn f()->Unit\n requires (a && b\n«=» ()", "The line above may need its closing )"),
        ("fn f()->Unit = {\n if g(a)«)» { }\n}", "This ) has no open ("),
        ("fn f()->Unit = {\n g(a)«)»\n}", "This ) has no open ("),
        ("fn f()->Unit = {\n if g(a «{» }\n}", ""),
        ("fn f()->Unit =\n «let» x=1\n x", "Put a body of several lines in braces"),
        ("fn f()->Unit = {\n «fn» g()->Unit = ()\n}",
         "Declare each function at the top level. An argument can be a lambda, as in |x| x+1"),
        ("fn f()->Unit = {\n let g=«fn»(x:usize)->usize = x\n}",
         "Declare each function at the top level. An argument can be a lambda, as in |x| x+1"),
        ("fn f()->Unit = {\n if a {\n}\n«type» P = {x:u8}", "A block above may need its closing }"),
        ("fn f()->usize = {\n let c=a\n  «+»b\n}", "To continue a line, end it with +"),
        ("fn f()->Bool = {\n a\n «&&» b\n}", "To continue a line, end it with &&"),
        ("fn f()->Bool = a\n «&&» b", "To continue a line, end it with &&"),
        ("fn f()->usize = {\n let xs=«[»1,2]\n}", "Start with let mut xs=Vec[u32]() and push each element"),
        ("fn f()->S = S«:»:A", "Write a case without its type, as in Circle(3)"),
        ("fn f()->usize = match s { S«.»A => 1 }", "Write a case without its type, as in Circle(3)"),
        ("fn f()->usize = match s { A «->» 1 }", "Write => after the pattern"),
        ("fn f()->usize = match s { A(x) «if» x>1 => 1 }", "An arm has no condition. Write the if inside the arm"),
        ("fn f()->usize = match s { A(x) «|» B => 1 }", "Only cases without a value can share an arm"),
        ("fn f()->usize = match s { A | B«(»x) => 1 }", "Only cases without a value can share an arm"),
        ("fn f()->usize = match s { Err(A«(»x)) => 1 }",
         "Patterns do not nest. Bind the value, as in Err(e), and match e inside the arm"),
        ("fn f()->Unit = match s { A => n«=»1 }", "Put an assignment in braces, as in { n=1 }"),
        ("fn f()->usize = match n { «0» => 1 }", "A match takes a union, Option or Result. Use if for numbers, Bool and Bytes"),
        ("fn f()->usize = match n { A => 1, «true» => 1 }", "A match takes a union, Option or Result. Use if for numbers, Bool and Bytes"),
        ('fn f()->usize = match n { «"a"» => 1 }', "A match takes a union, Option or Result. Use if for numbers, Bool and Bytes"),
        ("type S = Ok(«)» | Bad(u8)", "Leave out () after a case without a value"),
        ("type P «{»x:u8}", "Put = before the {, as in type P = {x:usize}"),
        ("type P«<»T> = {x:T}", "Type parameters stand in brackets, as in Vec[u32] or fn f[T](x:T)->T"),
        ("fn f«<»T>(x:T)->T = x", "Type parameters stand in brackets, as in Vec[u32] or fn f[T](x:T)->T"),
        ("fn f(in xs:Vec«<»u8>)->Unit = ()", "Type parameters stand in brackets, as in Vec[u32] or fn f[T](x:T)->T"),
        ("fn f(in xs:Vec«(»u8))->Unit = ()", "Type arguments stand in brackets, as in Vec[u32]"),
        ("fn f(a:u8 «b»:u8)->Unit = ()", "Put a comma between two items"),
        ("fn f()->Unit = g(1 «2»)", "Put a comma between two items"),
        ("fn f(a«,»b:u8)->Unit = ()", "Put spaces between parameters of one type, as in a b:usize"),
        ("fn f(a:u8«=»1)->Unit = ()", "A parameter has no default value"),
        ("fn f()->Unit = g(a«:»1)", "Pass arguments by position, as in f(1,2), and compare with =="),
        ("fn f(g:«fn»(u8)->u8)->Unit = ()", "Declare the type of a function first, as in type F = fn(usize)->usize !{}"),
        ("type F = fn(u8)->u8\n«fn» f()->Unit = ()", "A function type names its effects, as in type F = fn(usize)->usize !{}"),
        ("fn f(xs:«[»u8])->Unit = ()", "Write in xs:[u8] to read elements or mut xs:[u8] to write them"),
        ("fn f(n:usize, a b:«[»u32])->Unit = ()", "Write in a b:[u32] to read elements or mut a b:[u32] to write them"),
        ("fn f()->Unit = g(«in» data)", "Write data here. Only the parameter needs in"),
        ("fn f()->Unit = g(1,«in» xs)", "Write xs here. Only the parameter needs in"),
        ("fn f()->Unit = g(«in» data[1..n],y)", "Write data[1..n] here. Only the parameter needs in"),
        ("fn f()->Unit = g(«in»)", "Leave out in at the call. It belongs on the parameter"),
        ("fn f(«&»xs:u8)->Unit = ()", "Slop has no reference types. Write in xs:[T] to read and mut xs:Vec[T] to change"),
        ("fn f()->«[»u8] = a", "A result owns its elements, as in ->Vec[T]"),
        ("fn f()->«(»u8,u8) = a", "Slop has no tuples, so use a record"),
        ("fn f()->Unit = {\n let «(»a,b)=g()\n}", "Slop has no tuples, so use a record"),
        ("fn f()->Unit = { for «(»i,x) in xs { } }", "Slop has no tuples, so use a record"),
        ("fn f()->u8 = match s { A => p.«0» }", "Slop has no tuples, so use a record"),
        ("fn f()->Unit = g(mut h«(»))", "Bind a new value before you lend it, as in let mut v=f() and then g(mut v)"),
        ("fn f()->Unit = {\n let a«,»b=1\n}", "Bind one name on each line"),
        ("fn f()->Unit = {\n let a:u8\n «a»=1\n}", "Give each name its value at once, as in let n=0"),
        ("fn f()->Unit = g(|x«:»u8| x)", "A lambda leaves out types, as in |x| x+1"),
        ("fn f()->Unit = g(|a«,»b| a)", "Put spaces between the names, as in |a b| a+b"),
        ("fn f(n:u8)->u8 ensures n>0 «=>» out==n = n", "In a contract, write ==> for implies"),
        ("fn f(n:u8)->u8 requires n>0«,» n<9 = n", "Join conditions with &&, or repeat the word"),
        ("fn f(n:u8)->u8 requires n>0 «and» n<9 = n", "Write && for and"),
        ("fn f(n:u8)->u8 «=>» n", "Put = before the body, as in fn f()->Unit = {"),
        ("fn f(n:u8)->u8 «where» n>0 = n", "Write requires for a condition on the arguments"),
        ("fn f(n:u8)->u8 = n «where» n>0", "Contract clauses stand before the = of a function"),
        ("fn f(n:u8)->u8 = n\n «requires» n>0", "Contract clauses stand before the = of a function"),
        ("fn f()->Unit !«io» = ()", "Write effects in braces, as in !{io}"),
        ("fn g()->Unit = { for i in 0..9 { } }\nfn f()->Unit !«io» = ()", "Write effects in braces, as in !{io}"),
        ("fn f()->Unit = {\n for i in 0..9\n  «g»()\n}", "Put the body of a loop in braces"),
        ("fn f()->Unit = {\n while a decreases n «decreases» m { }\n}", "A while loop takes one decreases"),
        ("«const» N = 4", "Write a constant as a function, as in fn limit()->usize = 64"),
        ("fn f()->Unit = {\n}\n«let» n = 4", "Write a constant as a function, as in fn limit()->usize = 64"),
        ("fn f()->Unit = {\n }\n «let» n = 4\n}", "A } above may have closed the function too early"),
        ("«struct» P { x:u8 }", "Write a record as type P = {x:usize,y:usize}"),
        ("«enum» E { A }", "Write a union as type E = A | B(usize)"),
        ("«impl» P { }", "Slop has no methods. Write fn f(p:P)->usize"),
        ("«def» f():", "Write fn"),
        ("«import» std.option", "Write use std.option.{Option}"),
        ("use std.option\n«fn» f()->Unit = ()", "Name what you import, as in use std.option.{Option}"),
        ("use std«:»:option::Option", "Name what you import, as in use std.option.{Option}"),
        ("pub «use» std.option.{Option}", "Leave out pub, because an import counts only in its own file"),
        ("«/»* hi */\nfn f()->Unit = ()", "A comment starts with //"),
        ("«-»- hi\nfn f()->Unit = ()", "A comment starts with //"),
        ("fn f()->Unit = {\n a /«*» hi */\n}", "A comment starts with //"),
        ("fn f()->Unit = ()\n«hello»", "Only use, type and fn stand outside a function"),
        # Nothing points to one cause here, so the message has no advice.
        ("fn f()->Unit = {\n g()\n  «.»len\n}", ""),
        ("type P = {x:u8«=»1}", ""),
        ("fn f()->u8 = match x { A => 1\n «B» => 2 }", ""),
    )

    def test_hints_about_habits_from_other_languages(self):
        for marked, hint in self.HINTS:
            with self.subTest(marked=marked):
                before, rest = marked.split("«")
                token, after = rest.split("»")
                start = len(before.encode())
                issue = json.loads(compile_source((before + token + after).encode(), "--json").stderr)
                self.assertEqual((issue["category"], issue["start"], issue["end"]), ("syntax", start, start + len(token)))
                self.assertRegex(issue["message"], r"^expected .* here, found ")
                self.assertTrue(issue["message"].endswith(". " + hint) if hint else ". " not in issue["message"], issue["message"])

    def test_checks_answer_habits_too(self):
        value = "a value comes from then and else, not from braces. Write if c then 1 else 2"
        methods = "only a Vec has methods, and they are push, pop, swap_remove, set, clear and view. Write f(x) to call a function"
        bag = "type Bag = {items:Vec[u8],name:Bytes}\n"
        option = "use std.option.{Option}\n"
        with tempfile.TemporaryDirectory() as work:
            path = Path(work).resolve() / "main.slop"
            for marked, message in (
                    ("fn f(c:Bool)->u8 = {\n let x = if c «{ 1 }» else { 2 }\n x\n}", value),
                    ("fn f(c:Bool)->u8 = {\n if c «{ return 1 }» else { return 2 }\n}", value),
                    ("fn f(in xs:[u32])->usize = «xs.»len()", "write xs.len without parentheses"),
                    ("fn f(in xs:Vec[u32])->usize = xs.«len»()", "write xs.len without parentheses"),
                    ("fn f(s:Bytes)->Bool = «s.»is_empty()", "write s.len==0"),
                    (bag + "fn f(in b:Bag)->usize = b.items.«len»()", "write b.items.len without parentheses"),
                    (bag + "fn f(in b:Bag)->usize = «b.name».len()", "write b.name.len without parentheses"),
                    ("fn f(in g:Vec[Vec[u8]])->usize = g[0].«len»()", "write g[0].len without parentheses"),
                    ("fn f(x:i64)->i64 = «x.»abs()", methods),
                    ("type P = {x:u8}\nfn f(p:P)->usize = «p.»len()", methods),
                    ("fn f(mut xs:Vec[u8])->Unit = xs.«sort»()", methods),
                    # These methods exist, so the receiver is the mistake.
                    ("fn f(in xs:[u32])->Unit = «xs.»clear()", "a read-only slice cannot change"),
                    ("fn f(s:Bytes)->Unit = «s.»push(1)", "expected a named Vec owner"),
                    (bag + "fn f(b:Bytes,in g:Bag)->u8 = «g.name»[0]",
                     "name these bytes before you index them, as in let s=p.name and then s[0]"),
                    (option + "fn f(o:Option[u8])->u8 = match o { Some(x) => x, «_» => 0 }", "a match has no _ case. Name every case"),
                    ("fn f(n:u8)->«Option»[u8] = g(n)", "unknown type Option. Add use std.option.{Option} at the top of the file"),
                    ("fn f(n:u8)->u8 = match n { «Some»(x) => x, None => 0 }",
                     "unknown constructor Some. Add use std.option.{Option} at the top of the file"),
                    ("fn f(n:u8)->u8 = «unwrap_or»(n,0)",
                     "unknown function unwrap_or. Add use std.option.{unwrap_or} at the top of the file"),
                    ("fn f(n:u8)->«Thing» = n", "unknown type Thing"), ("fn f(n:u8)->u8 = «thing»(n)", "unknown function thing"),
                    ("fn f(r:Result[u8,u8])->u8 = match r { Ok(n) => n, «Thing»(n) => n }", "unknown constructor")):
                with self.subTest(marked=marked):
                    before, rest = marked.split("«")
                    token, after = rest.split("»")
                    path.write_text(before + token + after + "\nfn main()->Unit = ()\n")
                    issue = json.loads(compile_source(b"", "--json", "--file", path, "--std-root", ROOT / "std").stderr)
                    self.assertEqual((issue["category"], issue["message"]), ("compile", message))
                    self.assertEqual(issue["start"], len(before))
                    self.assertEqual(issue["end"], len(before + token))

    def test_every_import_in_a_hint_works(self):
        source = compiler_source()
        rule = source[source.index("fn library_home("):source.index("fn unknown(")]
        rows = [(names, home) for names, home in re.findall(r'(?:listed\("|name==")([^"]+)"[^"]*then "(\w+)"', rule)]
        self.assertGreater(len(rows), 6)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work).resolve() / "main.slop"
            for names, home in rows:
                for name in names.split():
                    name = "Option" if name in ("Some", "None") else name
                    with self.subTest(name=name):
                        path.write_text(f"use std.{home}.{{{name}}}\nfn main()->Unit = ()\n")
                        result = compile_source(b"", "--no-verify", "--file", path, "--std-root", ROOT / "std")
                        self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_every_declaration_in_a_hint_compiles(self):
        texts = re.findall(r'"((?:[^"\\]|\\.)*)"', (ROOT / "compiler/host_diagnostic.slop").read_text())
        found = {part for text in texts for part in re.findall(r"\b((?:type \w+|fn \w+\(\)->\w+) = .*[^{])$", text)}
        self.assertGreater(len(found), 4)
        for declaration in found:
            with self.subTest(declaration=declaration):
                result = compile_source(f"{declaration}\nfn main()->Unit = ()\n".encode())
                self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_lexical_errors_say_what_is_wrong(self):
        for marked, message in (
                ("fn f()->Unit = { a«;» }", "unexpected character ;. A line break ends a statement"),
                ("fn f()->u8 = «'»a'", "unexpected character '. Write a byte as a number, such as 65 for A"),
                ("«#» hi", "unexpected character #. A comment starts with //"), ("«`»``slop", "unexpected character `. Leave out Markdown"),
                ("fn f()->u8 = «@»", "unexpected character @"), ("fn f()->u8 = «\x01»", "unexpected byte 1"),
                ('fn f()->Bytes = «"a»\n', "this string has no closing quote on its line"),
                ('fn f()->Bytes = «"\\q"»', 'unknown escape in this string. Use \\n, \\r, \\t, \\" or \\\\')):
            with self.subTest(marked=marked):
                before, rest = marked.split("«")
                token, after = rest.split("»")
                self.check_place((before + token + after).encode(), len(before.encode()), token.encode(), message, "lexical")

    def check_place(self, source, start, token, message, category, **details):
        """Compare the text and JSON forms at a place that can also be empty or repeated."""
        end = start + len(token)
        line = source.count(b"\n", 0, start) + 1
        column = start - source.rfind(b"\n", 0, start)
        self.assertEqual(compile_source(source).stderr.decode(),
                         f"{category} {start} {end} line {line}, column {column}: {message}\n")
        self.assertEqual(json.loads(compile_source(source, "--json").stderr),
                         {"category": category, "code": category, "message": message, "start": start, "end": end, **details})
        with tempfile.TemporaryDirectory() as work:
            path = Path(work).resolve() / "main.slop"
            path.write_bytes(source)
            self.assertEqual(compile_source(b"", "--file", path).stderr.decode(),
                             f"{path}:{line}:{column}: {category} {start} {end} {message}\n")

    def test_tree_depth_limit(self):
        # With 510 terms the file node exceeds the 512-level limit.
        fn = b"fn main()->usize = " + b"+".join([b"1"] * 510)
        self.check_error(PREFIX + fn + b"\r\n", fn, "tree depth", category="limit")

    def test_success_preserves_output_in_either_flag_order(self):
        program = PREFIX + b"fn main()->usize = 42\r\n"
        for flags, source in [((), program), (("--tree",), b"fn main()->usize = false"),
                              (("--compiler",), compiler_source().encode())]:
            plain = compile_source(source, *flags)
            self.assertEqual(plain.returncode, 0, plain.stderr)
            self.assertTrue(plain.stdout)
            self.assertEqual(plain.stderr, b"")
            for options in permutations((*flags, "--json")):
                with self.subTest(options=options):
                    result = compile_source(source, *options)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, b"")
                    self.assertEqual(result.stdout, plain.stdout)

    def test_invalid_flags_are_usage_errors(self):
        for flags in [("--json", "--json"), ("--json", "--unknown"),
                      ("--tree", "--json", "--tree"), ("--compiler", "--compiler", "--json"),
                      ("--json", "--compiler", "--tree"), ("--tree", "--compiler", "--json")]:
            with self.subTest(flags=flags):
                result = compile_source(b"", *flags)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr.startswith(b"usage: slopc "), result.stderr)


if __name__ == "__main__":
    unittest.main()
