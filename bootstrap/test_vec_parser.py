import unittest

from tools.diagnostics import Diagnostic
from tools.focus import DEFAULT_COMPILER, declarations


class VectorParserTests(unittest.TestCase):
    def body(self, expr):
        data = f"fn f()->Unit = {expr}".encode()
        fn, = declarations(DEFAULT_COMPILER, data)

        def shape(node):
            if node.kind.isupper():
                return node.text(data)
            return (node.kind, *map(shape, node.children))

        return shape(fn.children[-1])

    def test_receiver_and_arguments(self):
        owner = ("borrow_mut", "ids")
        push = ("method", owner, "push", ("call", "NodeId", ("number", "42")))
        self.assertEqual(self.body("ids.push(NodeId(42))"), push)
        self.assertEqual(self.body("ids.set(i,val)"),
                         ("method", owner, "set", ("variable", "i"), ("variable", "val")))
        for name in ("pop", "clear", "unknown"):
            with self.subTest(name=name):
                self.assertEqual(self.body(f"ids.{name}()"), ("method", owner, name))
        view = ("method", ("variable", "ids"), "view")
        self.assertEqual(self.body("read[T](ids.view())"),
                         ("call", ("type_apply", "read", "T"), view))
        self.assertEqual(self.body("ids.pop()?.raw"),
                         ("project", ("try", ("method", owner, "pop")), "raw"))

    def test_a_writable_range_keeps_mut_on_the_place(self):
        row = ("borrow_mut", "table", "row")
        self.assertEqual(self.body("f(mut table.row,mut table.row[0..n+1])"),
                         ("call", "f", row, ("slice", row, ("number", "0"), ("add", ("variable", "n"), ("number", "1")))))

    def test_fields_and_line_breaks(self):
        self.assertEqual(self.body("ids.len"), ("length", "ids", "len"))
        self.assertEqual(self.body("ids.view.len"), ("project", ("field", "ids", "view"), "len"))
        self.assertEqual(self.body("{ ids.push // field\n(x) }"),
                         ("block", ("field", "ids", "push"), ("variable", "x")))
        self.assertEqual(self.body("(ids.push // method\n(x))"), self.body("ids.push(x)"))

    def test_compiler_table_projection_and_method(self):
        field = ("field", "obj", "ids")
        self.assertEqual(self.body("obj.ids.push(x)"), ("method", field, "push", ("variable", "x")))
        self.assertEqual(self.body("obj.ids[i].raw"),
                         ("project", ("slot_index", field, ("variable", "i")), "raw"))

    def test_name_and_call_byte_spans(self):
        call = "ids . set (i, // π\r\n NodeId(42))"
        data = f"// π\r\nfn f()->Unit = {call} // trailing".encode()
        fn, = declarations(DEFAULT_COMPILER, data)
        method = fn.children[-1]
        receiver, name, index, value = method.children
        self.assertEqual(method.text(data), call)
        self.assertEqual(receiver.children[0].text(data), "ids")
        self.assertEqual((name.kind, name.text(data)), ("NAME", "set"))
        self.assertEqual((index.text(data), value.text(data)), ("i", "NodeId(42)"))

    def test_invalid_arguments_and_receivers(self):
        for expr, expected in (("ids.push(x,)", "expression"), ("ids.set(i,x", ")"),
                               ("ids.()", "identifier"), ("{ ids.pop() = x }", "writable place")):
            with self.subTest(expr=expr), self.assertRaises(Diagnostic) as caught:
                self.body(expr)
            self.assertEqual(caught.exception.fields["expected"], expected)
        for expr in ("ids.view().clear()", "make().push(x)"):
            with self.subTest(expr=expr), self.assertRaises(Diagnostic):
                self.body(expr)


if __name__ == "__main__":
    unittest.main()
