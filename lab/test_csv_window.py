"""Prove the step that scsv takes 64 bytes at a time, and check what its contract says."""

import random
import unittest

from lab import contracts, evaluate, focus_proof, test_verified as builds, verified

SOURCE = (builds.ROOT / "apps/csv/window.slop").read_text(encoding="utf-8")
MISTAKES = (
    ("mark_byte(s,at,delim)", "mark_byte(s,at,delim)<<1"),
    ("mark_any(s,at,\"\\r\\n\")", "mark_any(s,at,\"\\n\")"),
    ("quotes==0 && !open && !after", "quotes==0 && !open"),
    ("quotes==0 && !open && !after", "!open && !after"),
    ("between(quotes^bit(open))", "between(quotes)"),
    ("let cells=commas&~inside", "let cells=commas"),
    ("let lines=breaks&~inside", "let lines=breaks&inside"),
    ("let closing=quotes&~inside", "let closing=quotes&inside"),
    ("(cells | lines)<<1 | bit(start)", "(cells | lines)<<1"),
    ("(cells | lines)<<1 | bit(start)", "cells<<1 | bit(start)"),
    ("closing<<1 | bit(after)", "closing | bit(after)"),
    ("s.len-at<64", "s.len-at<=64"),
    ("next&~(cells | lines | quotes)", "next&~(cells | lines)"),
    ("quotes&inside&~(opens | next)", "quotes&inside&~opens"),
    ("| next&~(cells | lines | quotes))&text", "| next&~(cells | lines | quotes))"),
    ("= x ^ x<<n", "= x | x<<n"),
    ("  spread(quotes,e,32)\n", "  e\n"),
)


def slowly(text, at, delim, state):
    """Take one byte at a time. The state is "open", "after" a closing quote, at the "start" of a field or "" inside one."""
    marks = dict.fromkeys(("inside", "cells", "lines", "closing", "wrong"), 0)
    for k in range(64):
        bit, byte = 1 << k, text[at+k] if at+k < len(text) else None
        if byte == ord('"'):
            if state == "open":
                marks["closing"] |= bit
                state = "after"
            else:
                marks["wrong"] |= 0 if state else bit
                state = "open"
        elif byte is not None and state != "open":
            ends = "cells" if byte == delim else "lines" if byte in b"\r\n" else "wrong" if state == "after" else None
            if ends:
                marks[ends] |= bit
            state = "start" if ends in ("cells", "lines") else ""
        marks["inside"] |= bit if state == "open" else 0
    return marks


class CsvWindow(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def program(self, source):
        self.source.write_text(source, encoding="utf-8")
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="split")
        return contracts.Program(focus_proof.native([*command, "--proof-input"]))

    def test_the_step_is_proved(self):
        report = self.program(SOURCE).verify()
        self.assertGreater(report["obligations"], 80)

    def test_a_wrong_step_breaks_its_promise_on_an_example(self):
        for before, after in MISTAKES:
            with self.subTest(before=before, after=after):
                self.assertEqual(SOURCE.count(before), 1)
                program = self.program(SOURCE.replace(before, after))
                with self.assertRaises(contracts.Rejected) as caught:
                    program.verify()
                error = caught.exception.diagnostic
                if after == "s.len-at<=64":
                    self.assertEqual(error["code"], "shift_count", error)
                    continue
                self.assertEqual(error["code"], "postcondition", error)
                fn = next(fn for fn in program.functions.values() if fn.name == error["function"])
                self.assertTrue(evaluate.admits(program, fn, error["inputs"]))
                self.assertFalse(evaluate.permits(program, fn, error["inputs"], evaluate.call(program, fn, error["inputs"])))

    def test_the_contract_describes_a_reader_that_takes_one_byte_at_a_time(self):
        program = self.program(SOURCE)
        fn = next(fn for fn in program.functions.values() if fn.name == "split")
        draw = random.Random(1)
        for size in (0, 1, 63, 64, 65, 90, 90, 90, 90, 90):
            text = bytes(draw.choice(b'"",,\r\nab') for _ in range(size))
            for state in ("open", "after", "start", ""):
                at = draw.randint(0, max(0, size-draw.choice((1, 40, 70))))
                delim = draw.choice(b",,;")
                inputs = {"s": {"len": size, "default": 0, "items": [[i, byte] for i, byte in enumerate(text)]}, "at": at,
                          "quotes": sum(1 << k for k, byte in enumerate(text[at:at+64]) if byte == 34), "delim": delim,
                          **{name: state == name for name in ("open", "start", "after")}}
                with self.subTest(text=text, at=at, delim=delim, state=state):
                    right = slowly(text, at, delim, state)
                    self.assertEqual(evaluate.call(program, fn, inputs)["out"], right)
                    self.assertTrue(evaluate.permits(program, fn, inputs, {"out": right}))
                    # No other answer meets the contract.
                    for name in right:
                        # Always try the first bit and the whole word too, on two short texts and a long one.
                        for flip in (1 << draw.randrange(64), *((1, 2**64-1) if size in (0, 1, 65) else ())):
                            wrong = {**right, name: right[name] ^ flip}
                            self.assertFalse(evaluate.permits(program, fn, inputs, {"out": wrong}))


if __name__ == "__main__":
    unittest.main()
