"""The abbreviated spelling experiment changes only contract keywords."""

import unittest

from lab.tokens import short


class Spelling(unittest.TestCase):
    def test_whole_keywords_in_code(self):
        self.assertEqual(short("requires(requires_x) ensures out == preensures + ensures2"),
                         "req(requires_x) ens out == preensures + ensures2")

    def test_comments_and_quoted_strings(self):
        for newline in ("\n", "\r", "\r\n"):
            comment = '// requires and "ensures'
            literal = r'"// requires \"ensures\" \\"'
            with self.subTest(newline=newline):
                self.assertEqual(short(f"{comment}{newline}requires x == {literal} ensures y"),
                                 f"{comment}{newline}req x == {literal} ens y")

    def test_unclosed_string_does_not_hide_the_next_line(self):
        self.assertEqual(short('"requires\nensures'), '"requires\nens')
