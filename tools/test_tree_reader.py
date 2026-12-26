"""Check the three views of the same postorder tree."""

import unittest
from unittest.mock import patch

from bootstrap.sources import compiler_path
from tools import focus, names
from tools.fuzzing import syntax
from tools.tree_reader import read_tree


class TreeReaderTests(unittest.TestCase):
    def test_public_modifiers_and_pipe_order(self):
        data = ("// π\r\npub type A = opaque {x:usize}\npub type B = private {x:usize}\n"
                "pub type Op = static fn(usize)->usize !{}\npub fn f(a:usize)->usize = a |> step(1)\n").encode()
        compiler = compiler_path()
        a, b, op, fn = focus.declarations(compiler, data)
        self.assertEqual([a.kind, b.kind, op.kind], ["record", "record", "callback"])
        self.assertTrue(a.opaque)
        self.assertFalse(b.opaque)
        self.assertEqual(a.definition(data), "pub type A = opaque {x:usize}")
        self.assertEqual(a.text(data), "type A = opaque {x:usize}")
        call = fn.children[-1]
        self.assertEqual(call.kind, "call")
        self.assertEqual([item.text(data) for item in call.children], ["step", "a", "1"])

        program = names.Program(compiler, ".", "std")
        tree = program.tree(data, "test.slop")
        self.assertIs(program.tree(data, "test.slop"), tree)
        root, leaves, shape = tree
        self.assertEqual([node.kids[0].kind for node in root.kids],
                         ["opaque_record", "private_record", "static_callback", "function"])
        self.assertEqual(shape[-4:], [("pipe", 3), ("function", 4), ("public", 1), ("start", 4)])
        self.assertEqual([node.index for node in leaves], list(range(len(leaves))))
        self.assertEqual([node.text for node in leaves[-5:]], ["a", "usize", "usize", "a", "step"])
        pipe = root.kids[-1].kids[0].kids[-1]
        self.assertIs(pipe.kids[0].kids[0], leaves[-2])
        self.assertIs(pipe.kids[1], leaves[-1])

        parsed = syntax.parse(compiler, data)
        pipe = parsed.args[-1].args[0].args[-1]
        self.assertEqual((pipe.kind, pipe.text), ("pipe", "a |> step(1)"))
        self.assertEqual(tuple(arg.text for arg in pipe.args), ("a", "step", "1"))

    def test_unfamiliar_kinds_and_deep_chains(self):
        output = b"N 0 0 0 empty\n" + b"N 0 0 1 wrapper\n" * 5000 + b"N 0 0 1 start\n"
        node = read_tree(output, 0, names.Node).kids[0]
        for _ in range(5000):
            self.assertEqual(node.kind, "wrapper")
            node, = node.kids
        self.assertEqual((node.kind, node.kids), ("empty", []))

    def test_invalid_records_and_incomplete_trees(self):
        for row in (b"X 0 1 0 NAME", b"L -1 0 0 NAME", b"N 1 0 0 atom", b"N 0 2 0 atom",
                    b"N 0 1 -1 atom", b"N 0 1 1 atom"):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "malformed syntax tree"):
                read_tree(row, 1, names.Node)
        for output in (b"", b"L 0 1 0 NAME", b"N 0 0 0 start\nN 0 0 0 start"):
            with self.subTest(output=output), self.assertRaisesRegex(ValueError, "missing syntax tree"):
                read_tree(output, 1, names.Node)
            with patch.object(syntax, "native") as native:
                native.return_value.returncode = 0
                native.return_value.stdout = output
                with self.assertRaisesRegex(syntax.Unsupported, "unexpected syntax tree"):
                    syntax.parse("slopc", b"x")

    def test_focus_rejects_bad_rewrites(self):
        for kind, message in (("public", "malformed public declaration"), ("pipe", "missing pipe arguments")):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, message):
                read_tree(f"L 0 1 0 NAME\nN 0 1 1 {kind}\nN 0 1 1 start".encode(), 1, focus.focus_node)


if __name__ == "__main__":
    unittest.main()
