"""Observe pattern interning and error storage directly at the C boundary."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
PROBE = br"""
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "runtime.h"
#include "byte_search.h"
#undef NDEBUG
#include <assert.h>

#define TEXT(s) ((Bytes){(const uint8_t *)(s), sizeof(s) - 1})

static void check_error(Bytes error) {
    assert(error.len && !sl_contains(error, 0));
    assert(!sl_contains(error, '\r') && !sl_contains(error, '\n'));
}

static void check_rejections(bool available) {
    size_t count = slop_patterns.len;
    size_t lengths[2 * SLOP_PATTERN_MODES];
    for (size_t j = 0; j < 2 * SLOP_PATTERN_MODES; ++j)
        lengths[j] = slop_patterns.keys[j] ? sl_map_len(slop_patterns.keys[j]) : 0;
    for (size_t i = 0; i < 128; ++i) {
        slop_scratch_enter();
        char text[32];
        int n = snprintf(text, sizeof text, "invalid%zu(", i);
        Bytes bad = slop_copy_bytes((const uint8_t *)text, (size_t)n);
        Bytes nul = sl_regex_error(TEXT("x\0y"), false);
        check_error(sl_regex_error(bad, i % 2));
        Bytes detail = sl_pcre_error(bad, i % 2);
        Bytes raw = sl_pcre_bytes_error(bad, i % 2);
        check_error(detail);
        check_error(raw);
        if (available) {
            assert(sl_starts_with(detail, 0, TEXT("PCRE2 at byte ")));
            assert(sl_starts_with(raw, 0, TEXT("PCRE2 at byte ")));
        } else {
            assert(equal(detail, TEXT("PCRE2 unavailable")));
            assert(equal(raw, detail));
        }
        assert(equal(nul, TEXT("NUL in regular expression")));
        slop_scratch_leave();
    }
    assert(slop_patterns.len == count);
    for (size_t j = 0; j < 2 * SLOP_PATTERN_MODES; ++j) {
        WordMap keys = slop_patterns.keys[j];
        if (lengths[j]) assert(keys && sl_map_len(keys) == lengths[j]);
        else assert(!keys);
    }
}

static void *check_offsets(void *context) {
    const Pattern *pair = context;
    Pattern utf = pair[0], byte = pair[1];
    // Even a valid UTF-8 sequence can be searched from its second byte.
    Bytes subject = TEXT("\xc3\xa9!");
    for (size_t i = 0; i < 100; ++i) {
        assert(sl_regex_end(utf, subject, 0) == 2 && sl_regex_start(utf, subject, 1) == 2);
        assert(sl_regex_end(byte, subject, 0) == 1 && sl_regex_start(byte, subject, 1) == 1);
    }
    return NULL;
}

static void check_bytes(void) {
    Pattern exact = sl_pcre_bytes_compile(TEXT("ab"), false);
    Pattern fold = sl_pcre_bytes_compile(TEXT("ab"), true);
    assert(exact == slop_patterns.items[4] && fold == slop_patterns.items[5]);
    assert(exact != slop_patterns.items[2] && fold != slop_patterns.items[3]);
    assert(!sl_regex_test(exact, TEXT("AB")) && sl_regex_test(fold, TEXT("AB")));

    Pattern byte = sl_pcre_bytes_compile(TEXT("(?s)(.)"), false);
    Pattern pair[] = {sl_pcre_compile(TEXT("(?s)(.)"), false), byte};
#ifdef SLOP_PCRE_NATIVE
    pthread_t worker;
    assert(!pthread_create(&worker, NULL, check_offsets, pair));
#endif
    check_offsets(pair);
#ifdef SLOP_PCRE_NATIVE
    assert(!pthread_join(worker, NULL));
#endif

    // Include NUL, newlines, lone continuation bytes, invalid UTF-8, and
    // more data than fits in the short-subject capture cache.
    uint8_t all[513];
    for (size_t i = 0; i < sizeof all; ++i) all[i] = (uint8_t)i;
    Bytes binary = {all, sizeof all};
    for (size_t i = 0; i < binary.len; ++i) {
        assert(sl_regex_capture_start(byte, binary, i, 1) == i);
        assert(sl_regex_capture_end(byte, binary, i, 1) == i + 1);
    }
    assert(!sl_regex_found(byte, binary, binary.len));
    Bytes literal = TEXT("\xff\0\x80");
    assert(!sl_pcre_bytes_error(literal, false).len);
    assert(sl_regex_start(sl_pcre_bytes_compile(literal, false), TEXT("A\xff\0\x80"), 0) == 1);
    check_error(sl_pcre_error(literal, false));

    Pattern classes = sl_pcre_bytes_compile(TEXT("[\\w\\d\\s[:alpha:]]"), true);
    assert(sl_regex_test(classes, TEXT("Q")) && sl_regex_test(classes, TEXT("7")));
    assert(!sl_regex_test(classes, (Bytes){all + 128, 128}));
    assert(!sl_regex_test(sl_pcre_bytes_compile(TEXT("\xc4"), true), TEXT("\xe4")));
    assert(!sl_regex_test(sl_pcre_bytes_compile(TEXT("\xc3\x84"), true), TEXT("\xc3\xa4")));
    assert(sl_regex_test(sl_pcre_compile(TEXT("\xc3\x84"), true), TEXT("\xc3\xa4")));

    size_t count = slop_patterns.len;
    check_error(sl_pcre_bytes_error(TEXT("(*UTF)."), false));
    check_error(sl_pcre_bytes_error(TEXT("(*UTF8)."), true));
    check_error(sl_pcre_bytes_error(TEXT("(*UCP)\\w"), false));
    check_error(sl_pcre_bytes_error(TEXT("(*CRLF)(*UTF)."), false));
    assert(slop_patterns.len == count);
    assert(!sl_pcre_error(TEXT("(*UTF)."), false).len);
}

int main(int argc, char **argv) {
    if (argc > 1) {
        bool pcre = !strcmp(argv[1], "pcre");
        bool bytes = !strcmp(argv[1], "bytes");
        Bytes src = pcre || bytes ? TEXT("\xc3\xa9(") : TEXT("[");
        if (argc > 2) {
            if (bytes) sl_pcre_bytes_compile(src, false);
            else if (pcre) sl_pcre_compile(src, false);
            else sl_regex_compile(src, false);
            return 1;
        }
        Bytes error = bytes ? sl_pcre_bytes_error(src, false) :
                      pcre ? sl_pcre_error(src, false) : sl_regex_error(src, false);
        check_error(error);
        sl_print_bytes(error);
        return 0;
    }
#ifdef SLOP_PCRE_NATIVE
    bool available = sl_pcre_available();
#else
    bool available = false;
#endif
    check_rejections(available);
    assert(!slop_patterns.items && !slop_patterns.cap && !slop_root_arena.blocks);

    slop_scratch_enter();
    Bytes src = slop_copy_bytes((const uint8_t *)"ab", 2);
    assert(!sl_regex_error(src, false).len);
    assert(!sl_regex_error(src, true).len);
    if (available) {
        assert(!sl_pcre_error(src, false).len);
        assert(!sl_pcre_error(src, true).len);
        assert(!sl_pcre_bytes_error(src, false).len);
        assert(!sl_pcre_bytes_error(src, true).len);
    } else {
        assert(equal(sl_pcre_bytes_error(src, false), TEXT("PCRE2 unavailable")));
    }
    slop_scratch_leave();
    assert(slop_patterns.len == (available ? 6u : 2u));
    check_rejections(available);  // Reuse the storage that held "ab".

    Pattern plain = sl_regex_compile(TEXT("ab"), false);
    Pattern folded = sl_regex_compile(TEXT("ab"), true);
    assert(plain == slop_patterns.items[0] && folded == slop_patterns.items[1]);
    assert(!sl_regex_test(plain, TEXT("AB")) && sl_regex_test(folded, TEXT("AB")));
    if (available) {
        assert(sl_pcre_compile(TEXT("ab"), false) == slop_patterns.items[2]);
        assert(sl_pcre_compile(TEXT("ab"), true) == slop_patterns.items[3]);
        assert(!sl_pcre_error(TEXT("x\0y"), false).len);
        assert(sl_regex_test(sl_pcre_compile(TEXT("x\0y"), false), TEXT("x\0y")));
    }
    assert(slop_patterns.len == (available ? 7u : 2u));
    if (available) check_bytes();
    assert(!sl_regex_error(TEXT(""), false).len);
    Bytes large = {(const uint8_t *)"", (size_t)INT_MAX + 1};
    assert(equal(sl_regex_error(large, false), TEXT("regular expression too large")));
    return 0;
}
"""


class PatternErrorTests(unittest.TestCase):
    def check_runtime(self, *flags):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        exe = work / "patterns"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap", *flags,
                        "-x", "c", "-", "-lm", "-o", exe], input=PROBE, check=True, timeout=60)
        checked = subprocess.run([exe], capture_output=True, timeout=10)
        self.assertEqual((checked.returncode, checked.stdout, checked.stderr), (0, b"", b""))
        for engine in ("posix", "pcre", "bytes"):
            report = subprocess.run([exe, engine], capture_output=True, timeout=5)
            self.assertEqual((report.returncode, report.stderr), (0, b""))
            self.assertTrue(report.stdout)
            self.assertNotIn(b"\n", report.stdout)
            prefix = b"bootstrap failure: "
            if engine != "posix":
                if "-DSLOP_NO_PCRE2" in flags:
                    self.assertEqual(report.stdout, b"PCRE2 unavailable")
                if report.stdout != b"PCRE2 unavailable":
                    self.assertTrue(report.stdout.startswith(b"PCRE2 at byte 3: "), report.stdout)
                    prefix = b""
            fatal = subprocess.run([exe, engine, "compile"], capture_output=True, timeout=5)
            self.assertEqual((fatal.returncode, fatal.stdout, fatal.stderr),
                             (2, b"", prefix + report.stdout + b"\n"))

    def test_successes_are_interned_and_failures_are_local(self):
        self.check_runtime()

    def test_byte_mode_also_works_without_jit(self):
        self.check_runtime("-DSLOP_NO_PCRE2_JIT")

    def test_unavailable_library_is_recoverable(self):
        self.check_runtime("-DSLOP_NO_PCRE2")
