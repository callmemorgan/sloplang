"""Explicit call arguments share brackets with byte indices and slices."""

import unittest

from tools.diagnostics import Diagnostic
from tools.focus import DEFAULT_COMPILER, declaration_spans, declarations


class GenericParserTests(unittest.TestCase):
    def body(self, expr):
        data = f"fn f()->Unit = {expr}".encode()
        fn, = declarations(DEFAULT_COMPILER, data)

        def shape(node):
            if node.kind.isupper():
                return node.text(data)
            return (node.kind, *map(shape, node.children))

        return shape(fn.children[-1])

    def test_only_the_callee_changes(self):
        x, y = ("variable", "x"), ("variable", "y")
        self.assertEqual(self.body("id(x)"), ("call", "id", x))
        self.assertEqual(self.body("id[usize](x)"), ("call", ("type_apply", "id", "usize"), x))
        self.assertEqual(self.body("Pair[A,B](x,y)"),
                         ("call", ("type_apply", "Pair", "A", "B"), x, y))
        self.assertEqual(self.body("None[usize]()"), ("call", ("type_apply", "None", "usize")))
        self.assertEqual(self.body("set[T](mut x,y)"),
                         ("call", ("type_apply", "set", "T"), ("borrow_mut", "x"), y))
        read = ("type_apply", "read", ("type_apply", "Option", "Bytes"))
        self.assertEqual(self.body("read[Option[Bytes]](x)?.item"),
                         ("project", ("try", ("call", read, x)), "item"))

    def test_nested_indices_slices_and_range_bounds(self):
        i = ("variable", "i")
        bound = ("call", ("type_apply", "id", "usize"), i)
        self.assertEqual(self.body("a[b[i]]"), ("index", "a", ("index", "b", i)))
        self.assertEqual(self.body("a[id[usize](i)]"), ("index", "a", bound))
        self.assertEqual(self.body("a[id[usize](i)..n]"), ("slice", "a", bound, ("variable", "n")))
        self.assertEqual(self.body("{ for j in id[usize](i)..a[i] {} }"),
                         ("block", ("range_loop", "j", bound, ("index", "a", i))))
        self.assertEqual(self.body('a[offset("](")]'),
                         ("index", "a", ("call", "offset", ("string", '"]("'))))

    def test_layout_and_comments(self):
        call = self.body("id[usize](x)")
        self.assertEqual(self.body("id [ // ]\r\n usize ] (x)"), call)
        self.assertEqual(self.body("(id\n[usize] // comment\n(x))"), call)
        self.assertEqual(self.body("{ id[usize] // comment\n(x) }"),
                         ("block", ("index", "id", ("variable", "usize")), ("variable", "x")))
        with self.assertRaises(Diagnostic):
            self.body("id\n[usize](x)")

    def test_tree_and_declaration_byte_spans(self):
        source = "pub fn f[T](x:T)->T = id[ // π\r\n Option[T]] (x)"
        data = (source + "\nfn g()->Unit = ()").encode()
        fn, other = declarations(DEFAULT_COMPILER, data)
        compact, next_fn = declaration_spans(DEFAULT_COMPILER, data)
        self.assertEqual(fn.definition(data), source)
        self.assertEqual(compact.definition(data), source)
        self.assertEqual(next_fn.definition(data), other.definition(data))
        call = fn.children[-1]
        callee, arg = call.children
        name, param = callee.children
        self.assertEqual(call.text(data), "id[ // π\r\n Option[T]] (x)")
        self.assertEqual(callee.text(data), "id[ // π\r\n Option[T]]")
        self.assertEqual((name.text(data), param.text(data), arg.text(data)), ("id", "Option[T]", "x"))

    def test_malformed_type_arguments_and_lexical_errors(self):
        for expr, message in [("id[](x)", "identifier"), ("id[T,](x)", "identifier"),
                              ("id[0](x)", "identifier"), ("id[x+1](x)", "]"),
                              ("id[T](x", ")"), ("id[T", "]")]:
            with self.subTest(expr=expr), self.assertRaises(Diagnostic) as caught:
                self.body(expr)
            self.assertEqual(caught.exception.fields["expected"], message)
        for expr in ("id[Option[@]](x)", "a[id[T](@)]", "a[i@"):
            with self.subTest(expr=expr), self.assertRaises(Diagnostic) as caught:
                self.body(expr)
            error = caught.exception.fields
            self.assertEqual(error["category"], "lexical")
            self.assertEqual(f"fn f()->Unit = {expr}"[error["start"]:error["end"]], "@")

    def test_deep_nesting_is_bounded(self):
        with self.assertRaises(Diagnostic) as caught:
            self.body("f[" * 2000 + "T" + "]" * 2000 + "(x)")
        self.assertEqual(caught.exception.fields["category"], "limit")


if __name__ == "__main__":
    unittest.main()
