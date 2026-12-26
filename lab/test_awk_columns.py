"""Prove how sawk finds line ends and columns 64 bytes at a time, and check what the contracts say."""

import random
import unittest

from lab import contracts, evaluate, focus_proof, test_verified as builds, verified

SOURCE = (builds.ROOT / "apps/awk/columns.slop").read_text(encoding="utf-8")
MISTAKES = (
    ("line_end", "return pos+trailing_zeros(near)", "return pos+trailing_zeros(near)+1"),
    ("line_end", "return pos+64+trailing_zeros(far)", "return pos+trailing_zeros(far)"),
    ("line_end", "if s.len-pos<=64 {", "if s.len-pos<=65 {"),
    ("line_end", "mark_byte(s,pos+64,10)", "mark_byte(s,pos+63,10)"),
    ("line_end", "if s.len-pos<=128 then", "if s.len-pos<=129 then"),
    ("line_end", "find_byte(s,pos+128,10)", "find_byte(s,pos,13)"),
    # Skip a separator, or take one twice.
    ("ahead", "    m=m&(m-%1)\n", "    m=m&(m-%1)\n    m=m&(m-%1)\n"),
    ("ahead", "    m=m&(m-%1)\n", ""),
    ("ahead", "    start=next+1\n", "    start=next\n"),
    ("ahead", "    if m==0 { return Ahead(start,i,0) }\n", ""),
    # Go on from the wrong place, or with the wrong column.
    ("ahead", "return Ahead(start,i,0)", "return Ahead(pos,i,0)"),
    ("ahead", "return Ahead(start,i,0)", "return Ahead(start,i+1,0)"),
    ("ahead", "Ahead(start,n,m)", "Ahead(start,n,0)"),
    ("column_span", "n-a.number+1)", "n-a.number+2)"),
    ("column_span", "search_span(s,a.start,end,c,", "search_span(s,pos,end,c,"),
    ("column_span", "if end-pos>64 {", "if end-pos>65 {"),
    ("column_span", "Span(if a.number==n then a.start else end,end)", "Span(a.start,end)"),
    ("column_span", "Span(if a.number==n then a.start else end,end)", "Span(end,end)"),
    ("ahead", "mark_byte(s,pos,c)", "mark_byte(s,pos,c)>>1"),
    ("ahead", "  for i in 1..n\n    invariant pos<=start && start<=s.len", "  for i in 2..n\n    invariant pos<=start && start<=s.len"),
    # Report the wrong column, or run past the end of the record.
    ("column_span", "if a.start>end {", "if a.start>end && n>2 {"),
    ("column_span", "if stop<end then stop else end", "stop"),
    ("search_span", "    start=stop+1\n", "    start=stop\n"),
    ("search_span", "    if stop==end { return Span(end,end) }\n", ""),
    ("search_span", "Span(start,find_byte(line,start,c))", "Span(start,find_byte(s,start,c))"),
    ("search_span", "Span(start,find_byte(line,start,c))", "Span(start,end)"),
)


class AwkColumns(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def program(self, source, name):
        self.source.write_text(source, encoding="utf-8")
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject=name)
        return contracts.Program(focus_proof.native([*command, "--proof-input"]))

    def test_both_searches_are_proved(self):
        self.assertGreater(self.program(SOURCE, "line_end").verify()["obligations"], 10)
        self.assertGreater(self.program(SOURCE, "column_span").verify()["obligations"], 80)

    def test_a_wrong_search_is_refused(self):
        for name, before, after in MISTAKES:
            with self.subTest(function=name, before=before, after=after):
                self.assertEqual(SOURCE.count(before), 1)
                program = self.program(SOURCE.replace(before, after), name)
                with self.assertRaises(contracts.Rejected) as caught:
                    program.verify()
                self.assertEqual(caught.exception.diagnostic["function"], name)

    def test_the_contracts_describe_a_search_from_one_byte_to_the_next(self):
        ends, columns = self.program(SOURCE, "line_end"), self.program(SOURCE, "column_span")
        line_end = next(fn for fn in ends.functions.values() if fn.name == "line_end")
        column_span = next(fn for fn in columns.functions.values() if fn.name == "column_span")
        draw = random.Random(1)
        for size in (0, 1, 63, 64, 65, 90, 128, 129, 200, 200, 200):
            text = bytes(draw.choice(b",,ab\n" if size < 90 else b",abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyz\n")
                         for _ in range(size))
            pos = draw.randint(0, max(0, size-draw.choice((1, 60, 200))))
            s = {"len": size, "default": 0, "items": [*map(list, enumerate(text))]}
            end = min((k for k in range(pos, size) if text[k] == 10), default=size)
            self.only(ends, line_end, {"s": s, "pos": pos}, end,
                      [end-1, end+1, size, pos, text.rfind(b"\n", 0, pos)], text)
            line, start = text[pos:end], pos
            for n, cell in enumerate([*line.split(b","), None, None], 1):
                if n < 64:
                    span = {"start": end, "stop": end} if cell is None else {"start": start, "stop": start+len(cell)}
                    others = [{**span, key: span[key]+by} for key in span for by in (-1, 1)]
                    others.append({"start": pos, "stop": end})
                    self.only(columns, column_span, {"s": s, "pos": pos, "end": end, "c": 44, "n": n}, span, others, text)
                start += 0 if cell is None else len(cell)+1

        text = b","*110
        s = {"len": 110, "default": 44, "items": []}
        for n in (63, 64, 65, 66, 101, 110, 111, 112):  # Every column is empty, and the last one is 111.
            at = min(n-1, 110)
            others = [{"start": at-1, "stop": at-1}, {"start": at-1, "stop": at}, {"start": at, "stop": at+1}]
            self.only(columns, column_span, {"s": s, "pos": 0, "end": 110, "c": 44, "n": n}, {"start": at, "stop": at},
                      others, text)

    def only(self, program, fn, inputs, right, others, text):
        """The function gives the right answer and its contract allows no other one."""
        with self.subTest(function=fn.name, text=text, **{k: v for k, v in inputs.items() if k != "s"}):
            self.assertEqual(evaluate.call(program, fn, inputs)["out"], right)
            self.assertTrue(evaluate.permits(program, fn, inputs, {"out": right}))
            for other in others:
                if other != right and min(other.values() if isinstance(other, dict) else [other]) >= 0:
                    self.assertFalse(evaluate.permits(program, fn, inputs, {"out": other}), other)


if __name__ == "__main__":
    unittest.main()
