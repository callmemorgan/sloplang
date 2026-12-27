"""Edit one function of the compiler, for tests of the proofs about it."""

from bootstrap.sources import compiler_source
from tools.focus import DEFAULT_COMPILER, declarations


class CompilerEdits:
    @classmethod
    def setUpClass(cls):
        cls.source = compiler_source().encode()
        cls.functions = {fn.children[0].text(cls.source): fn
                         for fn in declarations(DEFAULT_COMPILER, cls.source) if fn.kind == "function"}

    def mutate(self, name, old, new):
        fn = self.functions[name]
        text = fn.text(self.source).replace("\r\n", "\n")
        self.assertEqual(text.count(old), 1)
        return self.source[:fn.start] + text.replace(old, new).encode() + self.source[fn.end:]
